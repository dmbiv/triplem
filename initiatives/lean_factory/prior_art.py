"""LLM-free prior-art check: is a target already formalized in public, or contested on the prize repo?

Runs before any screening call, so no Opus usage is spent rediscovering that someone else got there first.
The earliest selected public commit wins a claim, so either kind of hit means a proof we finish now would
arrive late.

Two free sources (settings.yaml -> prior_art):
  corpus  public Lean proof collections, shallow-cloned into the cache. A proof file for the target's Erdős
          number is a hit. It blocks when the Erdős match is confirmed (explicit link or screening verdict);
          for a fuzzy, unconfirmed match it is recorded as a lead only.
  prs     GitHub search of the prize repo for pull requests that name the JSP id and whose title mentions
          Lean or formalization. Any such PR means someone holds an earlier public commit: blocks.

Results are cached per target in data/prior_art.yaml and re-checked after `max_age_days`.
Measured 2026-12-14: every target outside tier X had at least one of the two (see the README).
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from initiatives.lean_factory import sources

PRIZE_REPO = "TheJustinSunPrize/awards"


class Unavailable(RuntimeError):
    """The PR search could not run (rate limit, network). Callers must not screen on a guess."""


def cfg() -> dict[str, Any]:
    return sources.settings().get("prior_art") or {}


def path() -> Path:
    return sources.data_dir() / "prior_art.yaml"


def load() -> dict[str, Any]:
    p = path()
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}


def save(doc: dict[str, Any]) -> Path:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    header = ("# Written by `python -m initiatives.lean_factory.run prior-art` and by screening (LLM-free).\n"
              "# blocked: true means a public formal proof or a competing claim already exists for the target.\n")
    p.write_text(header + yaml.safe_dump(doc, sort_keys=True, allow_unicode=True, width=110), encoding="utf-8")
    return p


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


# ------------------------------------------------------------------------------------------- corpora


def corpus_checkouts(refresh: bool = True) -> list[tuple[dict[str, Any], Path]]:
    out = []
    for spec in cfg().get("corpora") or []:
        dest = sources.cache_dir() / "corpus" / spec["name"].replace("/", "__")
        if not (dest / ".git").exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            sources.git("clone", "--quiet", "--depth", "1", "--branch", spec.get("ref", "main"), spec["url"],
                        str(dest), timeout=900)
        elif refresh:
            sources.git("fetch", "--quiet", "--depth", "1", "origin", spec.get("ref", "main"), cwd=dest, timeout=900)
            sources.git("reset", "--quiet", "--hard", "FETCH_HEAD", cwd=dest)
        out.append((spec, dest))
    return out


def corpus_hits(n: int, checkouts: list[tuple[dict[str, Any], Path]]) -> list[str]:
    """Web URLs of proof files for Erdős problem n in the public corpora."""
    hits = []
    for spec, dest in checkouts:
        for pattern in spec.get("erdos_paths") or []:
            rel = pattern.format(n=n)
            if (dest / rel).exists():
                hits.append(f"{spec['url'].rstrip('/')}/blob/{spec.get('ref', 'main')}/{rel}")
                break
    return hits


# ---------------------------------------------------------------------------------------- PR search


def search_prs(jsp: str, *, retries: int = 2) -> list[dict[str, Any]]:
    """Pull requests on the prize repo whose text names `jsp` (GitHub search API; GITHUB_TOKEN if set)."""
    q = urllib.parse.quote(f'repo:{PRIZE_REPO} is:pr "{jsp}"')
    url = f"https://api.github.com/search/issues?q={q}&per_page=100"
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": "triplem-lean-prior-art",
                                                   "Accept": "application/vnd.github+json"})
        if os.environ.get("GITHUB_TOKEN"):
            req.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (fixed https URL)
                items = json.loads(resp.read().decode("utf-8")).get("items", [])
            return [{"number": it.get("number"), "state": it.get("state"), "title": (it.get("title") or "")[:140],
                     "created": (it.get("created_at") or "")[:10],
                     "merged": bool((it.get("pull_request") or {}).get("merged_at")),
                     "url": it.get("html_url")} for it in items]
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429) and attempt < retries:
                reset = exc.headers.get("Retry-After") or exc.headers.get("X-RateLimit-Reset")
                wait = 60.0
                if reset and reset.isdigit():
                    wait = float(reset) if int(reset) < 10**6 else max(1.0, int(reset) - time.time())
                time.sleep(min(wait + 1, 70))
                continue
            raise Unavailable(f"GitHub search for {jsp}: HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt < retries:
                time.sleep(5)
                continue
            raise Unavailable(f"GitHub search for {jsp}: {exc}") from exc
    raise Unavailable(f"GitHub search for {jsp}: retries exhausted")


def competing(prs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pattern = re.compile(cfg().get("pr_title_pattern") or r"(?i)\blean\b|formali[sz]")
    return [p for p in prs if pattern.search(p.get("title") or "")]


# ---------------------------------------------------------------------------------------------- check


def evaluate(row: dict[str, Any], checkouts: list[tuple[dict[str, Any], Path]],
             prs: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Pure decision from the facts (no network)."""
    erdos = row.get("erdos") or {}
    n, kind = erdos.get("number"), erdos.get("match")
    sure = kind in ("explicit", "confirmed")
    corpus = corpus_hits(n, checkouts) if isinstance(n, int) else []
    rivals = competing(prs or [])
    reasons = []
    if corpus and sure:
        reasons.append(f"public Lean proof of Erdős #{n}: {corpus[0]}")
    if rivals:
        oldest = min(p["created"] for p in rivals) if all(p.get("created") for p in rivals) else "?"
        reasons.append(f"{len(rivals)} PR(s) on the prize repo record a Lean formalization (oldest {oldest}), "
                       f"e.g. {rivals[0]['url']}")
    return {
        "checked": _iso(_now()),
        "erdos": n, "erdos_match": kind,
        "corpus": corpus, "corpus_counts": sure,
        "prs_total": None if prs is None else len(prs),
        "prs_competing": [{k: p[k] for k in ("number", "state", "merged", "created", "title")} for p in rivals[:8]],
        "prs_competing_count": len(rivals),
        "blocked": bool(reasons),
        "reasons": reasons,
    }


def check(row: dict[str, Any], *, use_cache: bool = True, checkouts=None, refresh_corpus: bool = False,
          cache: dict[str, Any] | None = None, persist: bool = True) -> dict[str, Any]:
    """Prior-art verdict for one target row of data/targets.yaml. Raises Unavailable if the PR search fails."""
    doc = cache if cache is not None else load()
    jsp = row["jsp"]
    hit = doc.get(jsp)
    max_age = timedelta(days=float(cfg().get("max_age_days", 7)))
    fresh = hit and _now() - datetime.fromisoformat(hit["checked"].replace("Z", "+00:00")) < max_age
    # A cached clean result is only trusted while fresh; a cached block stands (priority does not come back).
    same_problem = hit and hit.get("erdos") == (row.get("erdos") or {}).get("number")
    if use_cache and hit and (hit.get("blocked") or fresh) and same_problem:
        return hit
    checkouts = checkouts if checkouts is not None else corpus_checkouts(refresh=refresh_corpus)
    prs = search_prs(jsp) if cfg().get("pr_search", True) else None
    res = evaluate(row, checkouts, prs)
    doc[jsp] = res
    if persist:
        save(doc)
    return res


def check_all(rows: list[dict[str, Any]], *, use_cache: bool = True, pause_s: float | None = None,
              log=print) -> dict[str, Any]:
    """Bulk check (the GitHub search API allows 10 requests a minute without a token, 30 with one)."""
    checkouts = corpus_checkouts(refresh=True)
    doc = load()
    pause = pause_s if pause_s is not None else (2.2 if os.environ.get("GITHUB_TOKEN") else 6.5)
    for i, row in enumerate(rows):
        cached = doc.get(row["jsp"])
        res = check(row, use_cache=use_cache, checkouts=checkouts, cache=doc, persist=False)
        if res is not cached:
            if i % 10 == 9:
                save(doc)
            time.sleep(pause)
        log(f"{row['jsp']}: {'BLOCKED' if res['blocked'] else 'clear'}"
            + (f" ({res['reasons'][0][:110]})" if res["reasons"] else ""))
    save(doc)
    return doc


def summary(doc: dict[str, Any] | None = None) -> dict[str, int]:
    doc = doc if doc is not None else load()
    return {"checked": len(doc), "blocked": sum(1 for v in doc.values() if v.get("blocked")),
            "clear": sum(1 for v in doc.values() if not v.get("blocked"))}


def block_text(res: dict[str, Any] | None) -> str:
    """Prior-art facts for the screening prompt."""
    if not res:
        return "Not checked."
    lines = [f"Checked {res['checked']} (LLM-free)."]
    lines += [f"- Proof file in a public corpus for Erdős #{res['erdos']}"
              f"{'' if res.get('corpus_counts') else ' (the Erdős match is unconfirmed, so this is a lead)'}: {u}"
              for u in res.get("corpus") or []]
    if res.get("prs_total") is not None:
        lines.append(f"- Prize-repo PRs naming this id: {res['prs_total']}, of which recording a Lean "
                     f"formalization: {res.get('prs_competing_count', 0)}.")
    return "\n".join(lines)
