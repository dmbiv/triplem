"""LLM-free watcher of the prize repository (runs on GitHub Actions; see .github/workflows/lean-watch.yml).

- Award or candidate notices naming our proofs repo (or a claimant marker) -> urgent ping (award rule).
- Someone else records a Lean proof for a target we are working on -> target marked lost, digest note.
- Open PRs on the prize repo that mention an active target -> digest note (a competitor may be ahead).
- New problems in the catalog -> digest note; the target list is rebuilt every run.
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import yaml

from core import notify
from initiatives.lean_factory import catalog, progress, sources, targets

ACTIVE = {"screened", "statement_review", "approved", "proving", "proved", "published"}


def state_path() -> Path:
    return sources.data_dir() / "watch_state.yaml"


def markers() -> list[str]:
    cfg = sources.settings()
    out = [m for m in (cfg.get("watch") or {}).get("claimant_markers") or [] if m]
    remote = cfg["proofs_repo"].get("remote")
    if remote:
        out.append(remote.rstrip("/").removesuffix(".git"))
    return out


def _search_prs(jsp: str) -> list[dict[str, Any]]:
    q = urllib.parse.quote(f'repo:TheJustinSunPrize/awards is:pr "{jsp}"')
    req = urllib.request.Request(f"https://api.github.com/search/issues?q={q}&per_page=20",
                                 headers={"User-Agent": "lean-watch", "Accept": "application/vnd.github+json"})
    if os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8")).get("items", [])


def run(*, search_prs: bool = True) -> dict[str, Any]:
    awards = sources.checkout("awards", refresh=True)
    probs = {p.jsp: p for p in catalog.load(awards)}
    registers = {name: (awards / name / "README.md").read_text(encoding="utf-8")
                 for name in ("awards", "candidates") if (awards / name / "README.md").exists()}
    prev = yaml.safe_load(state_path().read_text(encoding="utf-8")) if state_path().exists() else {}
    report: dict[str, Any] = {"catalog_size": len(probs), "events": []}

    # 1. award / candidate notices that name us
    for name, text in registers.items():
        for marker in markers():
            if marker in text:
                key = f"lean:register:{name}:{marker}"
                kind = "Award announced" if name == "awards" else "Candidate published (14-day public review)"
                status = notify.urgent("award_or_prize_notice", key, f"Justin Sun Prize: {kind}",
                                       f"The prize's {name} register now lists {marker}. Check "
                                       f"https://github.com/TheJustinSunPrize/awards/blob/main/{name}/README.md "
                                       "and your email for @hejustinsun.com messages.")
                report["events"].append({"register": name, "marker": marker, "notice": status})

    # 2. someone else recorded a Lean proof for a target we work on
    mine = markers()
    for doc in progress.all_docs():
        jsp, st = doc["jsp"], doc.get("state")
        p = probs.get(jsp)
        if not p or st not in ACTIVE or p.lean_proof == "No":
            continue
        record = " ".join(p.fields.values())
        if any(m in record for m in mine):
            continue
        if st != "published":
            progress.transition(doc, "lost", f"catalog now records a Lean proof ({p.lean_proof[:80]})")
            progress.save(doc)
        notify.fyi("lean_lost", f"lean:lost:{jsp}", f"{jsp}: another Lean proof is recorded",
                   f"The catalog now shows 'Lean proof: {p.lean_proof[:60]}' for {jsp}"
                   + (" (ours is published: compare commit dates before claiming)." if st == "published" else
                      "; target stopped."))
        report["events"].append({"jsp": jsp, "lost": True})

    # 3. competing PRs for active targets
    if search_prs:
        for doc in progress.all_docs():
            if doc.get("state") not in ACTIVE:
                continue
            try:
                items = _search_prs(doc["jsp"])
            except Exception as exc:  # noqa: BLE001 (rate limits etc.: try next run)
                report["events"].append({"jsp": doc["jsp"], "pr_search_error": str(exc)[:200]})
                break
            for it in items:
                url = it.get("html_url", "")
                if any(m in (it.get("body") or "") for m in mine):
                    continue
                notify.fyi("lean_competitor", f"lean:pr:{url}", f"{doc['jsp']}: PR on the prize repo",
                           f"{url} ({it.get('state')}): {it.get('title', '')[:120]}")

    # 4. catalog growth
    old = prev.get("catalog_size")
    if old and len(probs) > old:
        new = sorted(j for j in probs if j > (prev.get("last_jsp") or ""))  # numbering is consecutive
        notify.fyi("lean_new_problems", f"lean:new:{len(probs)}", f"{len(probs) - old} new Justin Sun problems",
                   "New: " + ", ".join(new[:20]))
        report["events"].append({"new_problems": new})

    doc = targets.build(refresh=True)
    targets.write(doc)
    report["targets"] = doc["counts"]
    state_path().write_text(yaml.safe_dump({"catalog_size": len(probs), "last_jsp": max(probs, default=""),
                                            "awards_commit": sources.head(awards)}, sort_keys=False),
                            encoding="utf-8")
    return report
