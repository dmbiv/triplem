"""Build the ranked target list: JSP problems that are Solved with no Lean proof recorded.

For each, find the Erdős problem it restates (explicit erdosproblems.com links first, then a fuzzy match on
shared bibliography keys and wording against formal-conjectures docstrings), pull the Erdős database status
and the formal-conjectures statement, and sort into tiers:

  A  confirmed Erdős match, solved, no known formal proof anywhere, and a formal-conjectures statement of the
     main question exists (statement fidelity is mostly settled; the factory references it verbatim)
  B  as A, but something needs a look (unconfirmed match, or formal-conjectures marks the question open)
  C  no formal-conjectures statement: the factory must draft one and Danny checks fidelity
  X  dropped: a formal proof already exists somewhere (the earliest commit wins, so a later proof loses)

Tiers of rows whose Erdős match is unconfirmed are provisional: only the screening job confirms a match.

Prize amounts are not used (the catalog does not record them). Feasibility comes from the researcher's
screening job (`run.py screen`), stored per target in data/progress/.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from initiatives.lean_factory import catalog, erdos, progress, sources

_STOP = {
    "the", "and", "for", "that", "with", "are", "this", "from", "there", "any", "all", "can", "not", "does",
    "each", "which", "such", "than", "then", "have", "has", "into", "its", "their", "them", "they", "these",
    "those", "when", "where", "what", "whether", "every", "some", "must", "also", "only", "more", "most", "other",
    "over", "under", "between", "about", "above", "below", "being", "been", "were", "was", "will", "would",
    "could", "should", "may", "might", "let", "suppose", "prove", "show", "true", "false", "problem", "question",
    "erdos", "erdős", "conjecture", "asked", "asks", "given", "least", "large", "small", "sufficiently", "integer",
    "integers", "number", "numbers", "set", "sets",
}


def tokens(text: str) -> list[str]:
    text = re.sub(r"\\[a-zA-Z]+", " ", text.lower())
    return [w for w in re.findall(r"[a-zà-ž]{3,}", text) if w not in _STOP]


@dataclass
class Match:
    erdos: int | None
    kind: str                     # explicit | confirmed | candidate | none
    score: float = 0.0
    candidates: list[tuple[int, float]] = field(default_factory=list)


class Matcher:
    """Scores a JSP record against every formal-conjectures Erdős file."""

    def __init__(self, fc: dict[int, erdos.FCProblem]):
        self.fc = fc
        n = max(len(fc), 1)
        key_df = Counter(k for p in fc.values() for k in p.bib_keys)
        self.key_idf = {k: math.log(n / df) for k, df in key_df.items()}
        self.docs = {num: Counter(tokens(p.text)) for num, p in fc.items()}
        word_df = Counter(w for c in self.docs.values() for w in c)
        self.word_idf = {w: math.log(n / df) for w, df in word_df.items()}
        self.vecs = {num: self._vec(c) for num, c in self.docs.items()}

    def _vec(self, counts: Counter) -> dict[str, float]:
        v = {w: c * self.word_idf.get(w, 0.0) for w, c in counts.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {w: x / norm for w, x in v.items()}

    def score(self, prob: catalog.Problem) -> list[tuple[int, float]]:
        keys = prob.bib_keys
        q = self._vec(Counter(tokens(prob.title + " " + prob.description)))
        out = []
        for num, p in self.fc.items():
            shared = keys & p.bib_keys
            denom = sum(self.key_idf.get(k, 0.0) for k in keys | p.bib_keys) or 1.0
            bib = sum(self.key_idf.get(k, 0.0) for k in shared) / denom
            vec = self.vecs[num]
            text = sum(x * vec.get(w, 0.0) for w, x in q.items())
            out.append((num, round(0.55 * bib + 0.45 * text, 4)))
        out.sort(key=lambda t: -t[1])
        return out[:5]

    def match(self, prob: catalog.Problem, confirmed: int | str | None = None) -> Match:
        """`confirmed` is the screening job's verdict (an Erdős number, or "none"); it overrides the guess."""
        links = prob.erdos_links
        cands = self.score(prob)
        if confirmed == "none":
            return Match(None, "confirmed", 1.0, cands)
        if isinstance(confirmed, int):
            return Match(confirmed, "confirmed", 1.0, cands)
        sources_field = prob.fields.get("Problem sources", "")
        primary = [n for n in links if f"erdosproblems.com/{n}" in sources_field]
        if len(primary) == 1 or len(links) == 1:
            return Match(primary[0] if primary else links[0], "explicit", 1.0, cands)
        if links:  # several links: take the best-scoring linked number
            linked = [c for c in cands if c[0] in links] or [(links[0], 0.0)]
            return Match(linked[0][0], "explicit", 1.0, cands)
        # Fuzzy guess. Measured 2026-12-10 on the 19 catalog records that link one Erdős number: top-1 right
        # 9 times. So this is only a lead for the screening job, which confirms or rejects it.
        if cands and cands[0][1] >= 0.15:
            return Match(cands[0][0], "candidate", cands[0][1], cands)
        return Match(None, "none", cands[0][1] if cands else 0.0, cands)


def classify(prob: catalog.Problem, m: Match, db: dict[int, dict[str, Any]],
             fc: dict[int, erdos.FCProblem]) -> dict[str, Any]:
    flags: list[str] = []
    row: dict[str, Any] = {
        "jsp": prob.jsp, "title": prob.title, "catalog_url": prob.url,
        "area": catalog.clean(prob.fields.get("Mathematical area", "")),
        "proposed": catalog.clean(prob.fields.get("Date proposed", "")),
        "solvers": prob.solvers, "publications": prob.publications[:8],
        "erdos": {"number": m.erdos, "match": m.kind, "score": m.score,
                  "candidates": [list(c) for c in m.candidates]},
    }
    fc_prob = fc.get(m.erdos) if m.erdos else None
    informal, formal, stmt = erdos.db_state(db.get(m.erdos)) if m.erdos else (None, None, None)
    if m.erdos:
        row["erdos"].update({"informal_status": informal, "formal_status": formal, "statement_in_fc": stmt,
                             "url": f"https://www.erdosproblems.com/{m.erdos}"})
        formal_url = ((db.get(m.erdos) or {}).get("formal_status") or {}).get("url")
        if formal == "Lean":
            flags.append("formal_proof_known" + (f": {formal_url}" if formal_url else ""))
        if informal and informal not in erdos.SOLVED_STATES:
            flags.append(f"erdos_db_status_{informal.replace(' ', '_')}")
    if fc_prob:
        mains = fc_prob.main_theorems()
        row["fc"] = {"module": fc_prob.module, "path": fc_prob.path,
                     "main_theorems": [{"name": t.name, "category": t.category, "sorry": t.has_sorry,
                                        "formal_proofs": t.formal_proofs} for t in mains]}
        if any(t.formal_proofs for t in mains):
            flags.append("fc_formal_proof_link")
        if mains and not all(t.research_solved for t in mains):
            flags.append("fc_main_not_marked_solved")
        if not mains:
            flags.append("fc_no_main_theorem")
    bounty = catalog.clean(prob.fields.get("Historical bounty", ""))
    if bounty:
        row["erdos_historical_bounty"] = bounty  # Erdős's own offer: a difficulty signal, not the prize amount
    if any(f.startswith(("formal_proof_known", "fc_formal_proof_link")) for f in flags):
        tier = "X"
    elif not fc_prob or "fc_no_main_theorem" in flags:
        tier = "C"
    elif m.kind in ("explicit", "confirmed") and not flags:
        tier = "A"
    else:
        tier = "B"
    row["confirmed"] = m.kind in ("explicit", "confirmed")
    if not row["confirmed"]:
        flags.append("erdos_match_unconfirmed")  # tier is provisional until screening confirms the match
    row["flags"], row["tier"] = flags, tier
    row["prelim_score"] = prelim_score(prob, row)
    return row


def prelim_score(prob: catalog.Problem, row: dict[str, Any]) -> float:
    """Rough ordering before screening (higher = try sooner). Transparent heuristics only:
    recent short solutions (forum posts, 2024+ preprints) tend to be elementary; a large Erdős bounty and
    old deep literature tend to mean hard analysis."""
    s = 0.0
    text = " ".join(prob.publications) + " " + prob.review_notes + " " + prob.fields.get("Attribution basis", "")
    if "forum/thread" in text:
        s += 2.0
    if re.search(r"arxiv\.org/abs/(2[4-6])\d{2}\.", text):
        s += 1.0
    if re.search(r"Ann\. of Math|Invent\. Math|J\. Amer\. Math\. Soc|Acta Math\.", text):
        s -= 1.5
    bounty = re.sub(r"[^\d]", "", row.get("erdos_historical_bounty", "") or "")
    if bounty:
        s -= min(3.0, math.log10(max(int(bounty), 1)) - 1.5)
    s -= 0.5 * max(0, len((row.get("fc") or {}).get("main_theorems", [])) - 1)
    return round(s, 2)


TIER_ORDER = {"A": 0, "B": 1, "C": 2, "X": 9}


def rank_key(row: dict[str, Any]) -> tuple:
    screen = (progress.load(row["jsp"]) or {}).get("screen") or {}
    rec = {"go": 0, "hold": 1, "drop": 3}.get(screen.get("recommendation", ""), 2)
    difficulty = screen.get("difficulty", 3)
    return (TIER_ORDER[row["tier"]], rec, difficulty, -row["prelim_score"], row["jsp"])


def build(*, refresh: bool = True) -> dict[str, Any]:
    paths = {name: sources.checkout(name, refresh=refresh) for name in sources.settings()["upstream"]}
    problems = catalog.load(paths["awards"])
    db = erdos.load_db(paths["erdosproblems"])
    fc = erdos.load_fc(paths["formal_conjectures"])
    matcher = Matcher(fc)
    rows = []
    for p in problems:
        if not p.solved_without_lean or p.mathdb_pilot:
            continue
        confirmed = ((progress.load(p.jsp) or {}).get("screen") or {}).get("erdos_confirmed")
        rows.append(classify(p, matcher.match(p, confirmed), db, fc))
    rows.sort(key=rank_key)
    counts = Counter(r["tier"] for r in rows)
    return {
        "generated": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "upstream": {name: {"url": sources.settings()["upstream"][name]["url"], "commit": sources.head(p)}
                     for name, p in paths.items()},
        "catalog_size": len(problems),
        "counts": {"solved_without_lean": len(rows), **{f"tier_{t}": counts.get(t, 0) for t in "ABCX"}},
        "targets": rows,
    }


def targets_path() -> Path:
    return sources.data_dir() / "targets.yaml"


def write(doc: dict[str, Any]) -> Path:
    """Write targets.yaml, unless only the `generated` timestamp would change (keeps the watcher's commits quiet)."""
    path = targets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    old = load() if path.exists() else {}
    if {k: v for k, v in old.items() if k != "generated"} == {k: v for k, v in doc.items() if k != "generated"}:
        return path
    header = ("# GENERATED by `python -m initiatives.lean_factory.run targets` - do not edit by hand.\n"
              "# Per-target state (screening, statement, approval, proof) lives in data/progress/<JSP>.yaml.\n")
    path.write_text(header + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8")
    return path


def load() -> dict[str, Any]:
    path = targets_path()
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {"targets": []}


def get(jsp: str) -> dict[str, Any] | None:
    return next((t for t in load().get("targets", []) if t["jsp"] == jsp), None)


def queue(doc: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Targets in working order, skipping dropped tiers and finished/abandoned ones."""
    done = {"claimed", "lost", "dropped", "published"}
    rows = [t for t in (doc or load()).get("targets", []) if t["tier"] != "X"]
    rows = [t for t in rows if (progress.load(t["jsp"]) or {}).get("state", "new") not in done]
    return sorted(rows, key=rank_key)
