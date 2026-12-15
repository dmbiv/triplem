"""Claude jobs of the Lean factory: screening, statement preparation (+ adversarial fidelity review) and approval.

Every model call goes through core.claude_runner (Danny's plan, model/effort from hub/config.yaml, metered in
the ledger, budget-capped; initiative `lean_factory`). Proof search is in prover.py.

Pipeline per target:
  screen (researcher, web)            -> confirms the Erdős match, solved status, no prior formal proof,
                                         feasibility, and writes an informal proof sketch for "go" targets
  prepare (LLM-free or lean_statement) -> Statement.lean: formal-conjectures statement verbatim, or a draft
  review (verifier)                    -> adversarial fidelity review; writes FIDELITY.md for Danny
  approve (Danny, via Notion task)     -> locks the statement by sha256; proof search may start
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from core import claude_runner, runs
from initiatives.lean_factory import erdos, lean, prior_art, progress, project, sources, targets

INITIATIVE = "lean_factory"
PROMPTS = sources.PKG / "prompts"
LEAN_TOOLS = "Read,Edit,Write,Glob,Grep,Bash"
LEAN_ALLOWED = "Read,Edit,Write,Glob,Grep,Bash(lake env lean:*),Bash(lake build:*)"


def render(name: str, **values: Any) -> str:
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text


# ------------------------------------------------------------------------------------ context blocks


def target_block(row: dict[str, Any]) -> str:
    keep = {k: row.get(k) for k in ("jsp", "title", "catalog_url", "area", "proposed", "solvers", "publications")}
    keep["erdos_guess"] = {k: row["erdos"].get(k) for k in ("number", "match", "informal_status", "formal_status")}
    keep["flags"] = row.get("flags")
    return "```yaml\n" + yaml.safe_dump(keep, sort_keys=False, allow_unicode=True, width=110) + "```"


def candidates_block(row: dict[str, Any], fc_dir: Path, db: dict[int, dict[str, Any]],
                     fc: dict[int, erdos.FCProblem]) -> str:
    nums = []
    if row["erdos"].get("number"):
        nums.append(row["erdos"]["number"])
    nums += [c[0] for c in row["erdos"].get("candidates", [])[:3] if c[0] not in nums]
    out = []
    for n in nums:
        p = fc.get(n)
        informal, formal, _ = erdos.db_state(db.get(n))
        head = f"### Erdős #{n} (database: {informal or '?'}; formal proof: {formal or '?'})"
        if not p:
            out.append(head + "\nNo formal-conjectures file.")
            continue
        body = [head, f"File: {p.path}", "```lean"]
        for t in p.main_theorems():
            body.append(project.fc_theorem_source(fc_dir, p.path, t.name))
            body.append(f"-- category: {t.category}; formal_proof links: {t.formal_proofs or 'none'}\n")
        body.append("```")
        out.append("\n".join(body))
    return "\n\n".join(out) or "None found."


SCREEN_SCHEMA = {
    "type": "object",
    "required": ["erdos_confirmed", "erdos_evidence", "solved", "solution_source", "formal_proof_found",
                 "fc_theorems", "statement_fit", "difficulty", "est_lean_lines", "mathlib_gaps",
                 "recommendation", "reason", "proof_sketch"],
    "properties": {
        "erdos_confirmed": {"anyOf": [{"type": "integer"}, {"type": "string", "enum": ["none"]}]},
        "erdos_evidence": {"type": "string"},
        "solved": {"type": "boolean"},
        "solution_source": {"type": "string", "description": "paper/preprint, theorem, date, link"},
        "formal_proof_found": {"type": ["string", "null"], "description": "URL of an existing formal proof, or null"},
        "fc_theorems": {"type": "array", "items": {"type": "string"}},
        "statement_fit": {"type": "string", "enum": ["exact", "partial", "none", "no_fc"]},
        "statement_fit_notes": {"type": "string"},
        "difficulty": {"type": "integer", "minimum": 1, "maximum": 5},
        "est_lean_lines": {"type": "integer"},
        "mathlib_gaps": {"type": "array", "items": {"type": "string"}},
        "recommendation": {"type": "string", "enum": ["go", "hold", "drop"]},
        "reason": {"type": "string"},
        "proof_sketch": {"type": "string", "description": "complete informal proof if go, else empty"},
    },
}

REVIEW_SCHEMA = {
    "type": "object",
    "required": ["verdict", "issues", "plain_english", "questions_for_human"],
    "properties": {
        "verdict": {"type": "string", "enum": ["faithful", "unfaithful", "unsure"]},
        "issues": {"type": "array", "items": {"type": "string"}},
        "plain_english": {"type": "string"},
        "boundary_cases": {"type": "array", "items": {"type": "string"}},
        "questions_for_human": {"type": "array", "items": {"type": "string"}},
    },
}


def _upstream_data() -> tuple[Path, dict[int, dict[str, Any]], dict[int, erdos.FCProblem]]:
    fc_dir = sources.checkout("formal_conjectures", refresh=False)
    return (fc_dir, erdos.load_db(sources.checkout("erdosproblems", refresh=False)), erdos.load_fc(fc_dir))


# --------------------------------------------------------------------------------------------- screen


def screen_queue(n: int) -> list[dict[str, Any]]:
    """The next n unscreened targets that pass the LLM-free prior-art check. Targets with prior art are
    skipped (recorded in data/prior_art.yaml), so no screening call is spent on them. If the PR search is
    unavailable, the queue stops there rather than screen on a guess."""
    order = {"A": 0, "B": 1, "C": 2, "X": 3}
    rows = [t for t in targets.load().get("targets", []) if not (progress.load(t["jsp"]) or {}).get("screen")]
    rows = [t for t in rows if t["tier"] != "X" or not t.get("confirmed")]  # confirmed X: formal proof exists
    rows.sort(key=lambda t: (order[t["tier"]], -t["prelim_score"], t["jsp"]))
    out: list[dict[str, Any]] = []
    cache = prior_art.load()
    checkouts = None
    for row in rows:
        if len(out) >= n:
            break
        hit = cache.get(row["jsp"])
        if hit and hit.get("blocked"):
            continue
        if checkouts is None:
            checkouts = prior_art.corpus_checkouts(refresh=False)
        try:
            res = prior_art.check(row, checkouts=checkouts, cache=cache)
        except prior_art.Unavailable as exc:
            print(f"prior-art check unavailable, stopping the queue: {exc}")
            break
        if not res["blocked"]:
            out.append(row)
    return out


def screen(jsp: str) -> dict[str, Any]:
    row = targets.get(jsp)
    if not row:
        raise KeyError(f"{jsp} is not in data/targets.yaml (run `targets` first)")
    pa = prior_art.check(row)  # LLM-free; raises Unavailable rather than let a screen run blind
    if pa["blocked"]:
        doc = progress.get(jsp)
        doc["prior_art"] = pa
        why = "prior art (LLM-free, no screening call): " + "; ".join(pa["reasons"])
        progress.transition(doc, "dropped", why[:300])
        progress.save(doc)
        return doc
    fc_dir, db, fc = _upstream_data()
    prompt = render("screen", target=target_block(row), candidates=candidates_block(row, fc_dir, db, fc),
                    prior_art=prior_art.block_text(pa))
    sources.cache_dir().mkdir(parents=True, exist_ok=True)
    with runs.run(INITIATIVE, f"screen:{jsp}") as r:
        res = claude_runner.run(prompt, role="researcher", initiative=INITIATIVE, run_id=r.run_id,
                                cwd=str(sources.cache_dir()), tools="WebSearch,WebFetch,Read,Glob,Grep",
                                allowed_tools="WebSearch,WebFetch,Read,Glob,Grep", json_schema=SCREEN_SCHEMA,
                                timeout_s=3600)
        out = res.structured
        if not isinstance(out, dict):
            raise claude_runner.ClaudeError("screen returned no structured output", res)
        doc = progress.get(jsp)
        sketch = out.pop("proof_sketch", "") or ""
        doc["screen"] = {**out, "run_id": r.run_id, "at": progress.now()}
        if sketch.strip():
            d = project.work_dir(jsp)
            d.mkdir(parents=True, exist_ok=True)
            (d / "SKETCH.md").write_text(f"# {jsp}: informal proof sketch (researcher, {r.run_id})\n\n{sketch}\n",
                                         encoding="utf-8")
        drop = out["recommendation"] == "drop" or bool(out.get("formal_proof_found"))
        progress.transition(doc, "dropped" if drop else "screened", out.get("reason", "")[:300])
        progress.save(doc)
        r.summary = f"{jsp}: {out['recommendation']} (difficulty {out['difficulty']}, erdos {out['erdos_confirmed']})"
    return doc


# -------------------------------------------------------------------------------------------- prepare


def _check_statement(jsp: str, root: Path) -> lean.Result:
    project.materialize(jsp, root, approved_sha=None)
    return lean.build_module(root, project.statement_module(jsp),
                             timeout=sources.settings()["prover"]["build_timeout_s"])


MAX_DRAFTS = 3


def prepare_queue(n: int) -> list[str]:
    """Screened 'go' targets that need a statement (or a redraft), easiest first; at most MAX_DRAFTS drafts each."""
    docs = [d for d in progress.all_docs() if d.get("state") == "screened"
            and (d.get("screen") or {}).get("recommendation") == "go"
            and (d.get("statement") or {}).get("drafts", 0) < MAX_DRAFTS]
    docs.sort(key=lambda d: ((d.get("screen") or {}).get("difficulty", 3), d["jsp"]))
    return [d["jsp"] for d in docs[:n]]


def prepare(jsp: str, root: Path | None = None) -> dict[str, Any]:
    """Write Statement.lean (formal-conjectures verbatim, or drafted), compile it, run the fidelity review,
    and write FIDELITY.md for Danny. Moves the target to statement_review (or leaves it screened with issues)."""
    root = root or project.proofs_root()
    row = targets.get(jsp) or {}
    doc = progress.get(jsp)
    scr = doc.get("screen") or {}
    if doc.get("state") not in ("screened", "statement_review") or scr.get("recommendation") != "go":
        raise ValueError(f"{jsp}: prepare needs a screened 'go' target (state {doc.get('state')})")
    fc_rev = sources.settings()["proofs_repo"]["formal_conjectures_rev"]
    n = scr.get("erdos_confirmed")
    fc_theorems = scr.get("fc_theorems") or []
    if isinstance(n, int) and fc_theorems:
        fc_prob = erdos.load_fc(sources.checkout("formal_conjectures", refresh=False)).get(n)
        if fc_prob:
            fc_theorems = erdos.qualify(fc_prob, fc_theorems)
    stmt = doc.get("statement") or {}
    with runs.run(INITIATIVE, f"prepare:{jsp}") as r:
        if scr.get("statement_fit") == "exact" and fc_theorems and isinstance(n, int) and not stmt.get("rejected"):
            text = project.fc_statement(jsp, f"FormalConjectures.ErdosProblems.«{n}»", fc_theorems, fc_rev,
                                        row.get("title", jsp))
            sha = project.write_work_statement(jsp, text)
            kind = "formal_conjectures"
        else:
            sha = _draft(jsp, row, doc, root, r.run_id)
            kind = "drafted"
        built = _check_statement(jsp, root)
        if not built.ok:
            doc["statement"] = {"kind": kind, "sha256": sha, "compiles": False, "errors": built.errors[:20],
                                "drafts": stmt.get("drafts", 0) + 1}  # failed attempts count toward MAX_DRAFTS
            progress.save(doc)
            r.set("Failed", f"{jsp}: statement does not compile: {built.errors[:1]}")
            return doc
        review = _review(jsp, row, kind, fc_theorems, n, root, r.run_id)
        doc["statement"] = {"kind": kind, "sha256": sha, "compiles": True, "fc_rev": fc_rev if kind != "drafted"
                            else None, "fc_theorems": fc_theorems if kind != "drafted" else [],
                            "review": review, "drafts": stmt.get("drafts", 0) + (kind == "drafted")}
        if review["verdict"] == "unfaithful":
            doc["statement"]["rejected"] = "verifier"
            progress.save(doc)
            r.set("OK", f"{jsp}: verifier found the statement unfaithful; redraft next ({review['issues'][:1]})")
            return doc
        write_packet(jsp, row, doc)
        progress.transition(doc, "statement_review", f"{kind} statement, verifier: {review['verdict']}")
        progress.save(doc)
        r.summary = f"{jsp}: statement ready for Danny's fidelity check ({kind}, verifier {review['verdict']})"
    return doc


def _draft(jsp: str, row: dict[str, Any], doc: dict[str, Any], root: Path, run_id: str) -> str:
    rel = project.rel_dir(jsp)
    (root / rel).mkdir(parents=True, exist_ok=True)
    feedback = (doc.get("statement") or {}).get("review", {}).get("issues") or []
    if doc.get("rejection_note"):
        feedback.append("Human reviewer: " + doc["rejection_note"])
    screen_text = yaml.safe_dump({k: v for k, v in (doc.get("screen") or {}).items() if k != "run_id"},
                                 sort_keys=False, allow_unicode=True, width=110)
    if feedback:
        screen_text += "\nA previous draft was rejected for these reasons; fix them:\n- " + "\n- ".join(feedback)
    prompt = render("statement", toolchain=sources.settings()["proofs_repo"]["toolchain"],
                    target=target_block(row), screen=screen_text, statement_path=f"{rel}/Statement.lean",
                    gloss_path=f"{rel}/GLOSS.md", namespace=f"{project.library()}.{project.slug(jsp)}")
    claude_runner.run(prompt, role="lean_statement", initiative=INITIATIVE, run_id=run_id, cwd=str(root),
                      tools=LEAN_TOOLS, allowed_tools=LEAN_ALLOWED, timeout_s=3600)
    stray = project.out_of_scope(root, jsp)
    if stray:
        project.revert(root, stray)
    src = root / rel / "Statement.lean"
    if not src.exists():
        raise claude_runner.ClaudeError("lean_statement wrote no Statement.lean")
    if lean.scan(src.read_text(encoding="utf-8")):
        raise claude_runner.ClaudeError(f"drafted statement uses forbidden constructs: {lean.scan(src.read_text())}")
    gloss = root / rel / "GLOSS.md"
    wd = project.work_dir(jsp)
    wd.mkdir(parents=True, exist_ok=True)
    if gloss.exists():
        (wd / "GLOSS.md").write_text(gloss.read_text(encoding="utf-8"), encoding="utf-8")
        gloss.unlink()
    return project.write_work_statement(jsp, src.read_text(encoding="utf-8"))


def _review(jsp: str, row: dict[str, Any], kind: str, fc_theorems: list[str], n: Any, root: Path,
            run_id: str) -> dict[str, Any]:
    stmt_text = (project.work_dir(jsp) / "Statement.lean").read_text(encoding="utf-8")
    upstream = ""
    if kind == "formal_conjectures":
        fc_dir = sources.checkout("formal_conjectures", refresh=False)
        rel = f"FormalConjectures/ErdosProblems/{n}.lean"
        upstream = ("The statement is `type_of%` of these formal-conjectures theorems (source at the pinned commit; "
                    f"also readable at `.lake/packages/formal_conjectures/{rel}`):\n\n```lean\n"
                    + "\n\n".join(project.fc_theorem_source(fc_dir, rel, t) for t in fc_theorems) + "\n```")
    scratch = f"{project.rel_dir(jsp)}/review"
    prompt = render("fidelity", target=target_block(row), statement_path=f"{project.rel_dir(jsp)}/Statement.lean",
                    statement=stmt_text, upstream=upstream, scratch_dir=scratch)
    res = claude_runner.run(prompt, role="verifier", initiative=INITIATIVE, run_id=run_id, cwd=str(root),
                            tools=LEAN_TOOLS, allowed_tools=LEAN_ALLOWED, json_schema=REVIEW_SCHEMA, timeout_s=3600)
    stray = project.out_of_scope(root, jsp) + [p for p in project.changed_paths(root) if p.startswith(scratch)]
    if stray:
        project.revert(root, sorted(set(stray)))
    if not isinstance(res.structured, dict):
        raise claude_runner.ClaudeError("fidelity review returned no structured output", res)
    return {**res.structured, "run_id": run_id}


def write_packet(jsp: str, row: dict[str, Any], doc: dict[str, Any]) -> Path:
    """FIDELITY.md: everything Danny needs to judge whether the statement says what the problem says."""
    st, scr = doc["statement"], doc.get("screen") or {}
    rv = st.get("review") or {}
    wd = project.work_dir(jsp)
    lines = [
        f"# Fidelity check: {jsp}: {row.get('title', '')}",
        "",
        "Question for you: **does the Lean statement below say exactly what the original problem asks?** A proof",
        "of a wrong statement is worthless, and the prize maintainers check this independently.",
        "",
        f"- Catalog entry: {row.get('catalog_url', '')}",
        f"- Erdős problem: {scr.get('erdos_confirmed')} "
        + (f"(https://www.erdosproblems.com/{scr['erdos_confirmed']})" if isinstance(scr.get('erdos_confirmed'), int)
           else ""),
        f"- Solved by: {row.get('solvers') or 'see catalog'}; solution: {scr.get('solution_source', '')}",
        f"- Statement source: {st['kind']}" + (f" (theorems {', '.join(st.get('fc_theorems') or [])} at "
                                                f"`{st.get('fc_rev')}`)" if st["kind"] != "drafted" else ""),
        f"- Statement sha256: `{st['sha256']}`",
        "",
        "## The original problem",
        "",
        row.get("title", ""),
        "",
        "## The Lean statement",
        "",
        "```lean",
        (wd / "Statement.lean").read_text(encoding="utf-8").strip(),
        "```",
        "",
        f"## Plain-English reading (adversarial verifier, verdict: **{rv.get('verdict')}**)",
        "",
        rv.get("plain_english", ""),
        "",
    ]
    if rv.get("issues"):
        lines += ["## Issues the verifier raised", ""] + [f"- {i}" for i in rv["issues"]] + [""]
    if rv.get("boundary_cases"):
        lines += ["## Boundary cases checked", ""] + [f"- {b}" for b in rv["boundary_cases"]] + [""]
    if rv.get("questions_for_human"):
        lines += ["## Questions for you", ""] + [f"- {q}" for q in rv["questions_for_human"]] + [""]
    if (wd / "GLOSS.md").exists():
        lines += ["## Drafter's correspondence notes (GLOSS.md)", "", "See GLOSS.md in this folder.", ""]
    lines += ["## How to answer", "",
              "- It matches: tick the Notion task. The dispatcher then locks this exact statement (sha256 above) and",
              "  proof search starts.",
              "- It does not match: write what is wrong in the task's comments and set it to Blocked. The statement is",
              "  redrafted with your note."]
    path = wd / "FIDELITY.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# -------------------------------------------------------------------------------------- approve/reject


def approve(jsp: str, sha: str, via: str) -> dict[str, Any]:
    doc = progress.get(jsp)
    if doc.get("state") != "statement_review":
        raise ValueError(f"{jsp}: approve needs state statement_review (is {doc.get('state')})")
    current = project.sha256(project.work_dir(jsp) / "Statement.lean")
    if sha != current or sha != (doc.get("statement") or {}).get("sha256"):
        raise ValueError(f"{jsp}: sha {sha[:12]} is not the statement under review ({current[:12]}); re-review")
    doc["approval"] = {"sha256": sha, "via": via, "at": progress.now()}
    progress.transition(doc, "approved", f"statement approved via {via}")
    progress.save(doc)
    return doc


def reject(jsp: str, note: str) -> dict[str, Any]:
    doc = progress.get(jsp)
    doc["rejection_note"] = note
    st = doc.setdefault("statement", {})
    st["rejected"] = "human"
    st["drafts"] = 0  # Danny's note is new information: allow MAX_DRAFTS fresh attempts
    if (doc.get("screen") or {}).get("statement_fit") == "exact":
        doc["screen"]["statement_fit"] = "partial"  # the verbatim upstream statement did not fit: draft one
    progress.transition(doc, "screened", f"statement rejected: {note[:200]}")
    progress.save(doc)
    return doc


def summary() -> str:
    docs = progress.all_docs()
    by_state: dict[str, list[str]] = {}
    for d in docs:
        by_state.setdefault(d.get("state", "new"), []).append(d["jsp"])
    return json.dumps(by_state, indent=2)
