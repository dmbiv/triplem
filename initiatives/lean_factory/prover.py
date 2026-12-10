"""Proof search: rounds of a `claude -p` agent (role lean_prover) on one approved target, checked by Lean.

Each round:
  1. copy the work dir (locked Statement.lean, Proof.lean, helper files, NOTES.md, SKETCH.md) into the
     proofs checkout;
  2. run the agent there (tools: file edits and `lake env lean` / `lake build` only; no web, no git);
  3. undo anything outside the target dir and restore the statement if it was touched; copy the work back;
  4. LLM-free check: build the module, `#print axioms` the target, scan for trust escapes.
A pass (standard axioms only, nothing suspicious) is committed and pushed at once: the commit is the
priority anchor (timestamp.py). Budget, rate limits and the kill switch stop the loop (runner exit "Blocked").
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from core import claude_runner, runs
from initiatives.lean_factory import jobs, lean, progress, project, sources


def sorry_count(path: Path) -> int:
    return sum(len(re.findall(r"\bsorry\b|\badmit\b", _code(f.read_text(encoding="utf-8"))))
               for f in Path(path).glob("*.lean") if f.name != "Statement.lean")


def _code(text: str) -> str:
    text = re.sub(r"/-.*?-/", " ", text, flags=re.S)
    return re.sub(r"--[^\n]*", " ", text)


def check(jsp: str, root: Path) -> dict[str, Any]:
    """LLM-free verdict on the target as it stands in the proofs checkout."""
    timeout = sources.settings()["prover"]["build_timeout_s"]
    built = lean.build_module(root, project.proof_module(jsp), timeout)
    tdir = root / project.rel_dir(jsp)
    out: dict[str, Any] = {"compiles": built.ok, "errors": built.errors[:15], "sorries": sorry_count(tdir),
                           "suspicious": lean.scan_dir(tdir)}
    out["suspicious"] = {Path(k).name: v for k, v in out["suspicious"].items() if v != ["sorry"]}
    if built.ok:
        a = lean.audit(root, project.proof_module(jsp), project.target_decl(jsp), timeout)
        out.update(axioms=a.axioms, audit=a.status, statement=a.statement)
    out["passed"] = bool(built.ok and out.get("audit") == "standard_axioms_only" and not out["suspicious"]
                         and out["sorries"] == 0)
    return out


def _notes(jsp: str) -> str:
    p = project.work_dir(jsp) / "NOTES.md"
    return p.read_text(encoding="utf-8")[-12000:] if p.exists() else "(none yet: this is the first round)"


def _sketch(jsp: str) -> str:
    p = project.work_dir(jsp) / "SKETCH.md"
    if p.exists():
        return p.read_text(encoding="utf-8")
    return "(no sketch: work from the statement and the literature you know)"


def round_once(jsp: str, n: int, root: Path) -> dict[str, Any]:
    st = sources.settings()["prover"]
    doc = progress.get(jsp)
    approved = (doc.get("approval") or {}).get("sha256")
    if not approved:
        raise PermissionError(f"{jsp}: statement not approved")
    project.materialize(jsp, root, approved)
    rel = project.rel_dir(jsp)
    prompt = jobs.render(
        "prover", round=n, max_rounds=st["max_rounds_per_target"], proof_path=f"{rel}/Proof.lean",
        statement_path=f"{rel}/Statement.lean", target_dir=rel, notes_path=f"{rel}/NOTES.md",
        namespace=f"{project.library()}.{project.slug(jsp)}",
        statement=(project.work_dir(jsp) / "Statement.lean").read_text(encoding="utf-8").strip(),
        sketch=_sketch(jsp), notes=_notes(jsp))
    rec: dict[str, Any] = {"round": n, "at": progress.now()}
    with runs.run(jobs.INITIATIVE, f"prove:{jsp}") as r:
        rec["run_id"] = r.run_id
        try:
            # max_retries=0: a timed-out or failed agent session is a failed round, never silently rerun
            # (each round is a long premium session).
            res = claude_runner.run(prompt, role="lean_prover", initiative=jobs.INITIATIVE, run_id=r.run_id,
                                    cwd=str(root), tools=jobs.LEAN_TOOLS, allowed_tools=jobs.LEAN_ALLOWED,
                                    timeout_s=st["round_timeout_s"], max_retries=0)
            lines = (res.text or "").strip().splitlines()
            rec.update(cost_usd=res.cost_usd, agent_status=lines[-1][:300] if lines else "")
        except claude_runner.ClaudeError as exc:  # the agent may still have left progress on disk
            rec["error"] = str(exc)[:500]
        finally:
            rec["collect"] = project.collect(jsp, root, approved)
        result = check(jsp, root)
        rec.update({k: result[k] for k in ("compiles", "sorries", "passed", "audit", "axioms", "suspicious")
                    if k in result})
        verdict = "PASSED" if result["passed"] else "incomplete"
        r.summary = (f"{jsp} round {n}: {verdict}; compiles={result['compiles']} "
                     f"sorries={result['sorries']} audit={result.get('audit')}")
        if rec.get("error") and not result["passed"]:
            r.set("Failed", r.summary + f"; agent error: {rec['error'][:200]}")
    doc = progress.get(jsp)
    doc.setdefault("rounds", []).append(rec)
    if doc.get("state") == "approved":
        progress.transition(doc, "proving")
    if result["passed"]:
        doc["check"] = result
        progress.transition(doc, "proved", f"round {n}: standard axioms only")
    progress.save(doc)
    return rec


def prove(jsp: str, max_rounds: int | None = None, root: Path | None = None) -> dict[str, Any]:
    """Run rounds until the proof passes, a stall, or the target's total round limit (settings), at most
    `max_rounds` in this call. Publishes on success."""
    from initiatives.lean_factory import timestamp

    st = sources.settings()["prover"]
    root = root or project.proofs_root()
    doc = progress.get(jsp)
    if doc.get("state") not in ("approved", "proving"):
        raise ValueError(f"{jsp}: prove needs an approved statement (state {doc.get('state')})")
    history = doc.get("rounds") or []
    done = len(history)
    last = min(st["max_rounds_per_target"], done + (max_rounds or st["max_rounds_per_target"]))
    best = min((r.get("sorries", BIG) for r in history if r.get("compiles")), default=BIG)
    stall = 0
    for n in range(done + 1, last + 1):
        rec = round_once(jsp, n, root)
        if rec.get("passed"):
            return timestamp.publish(jsp, root)
        sorries = rec.get("sorries", BIG) if rec.get("compiles") else BIG
        stall = 0 if sorries < best else stall + 1
        best = min(best, sorries)
        if stall >= st["stall_rounds"]:
            return _give_up(jsp, f"prover stalled for {stall} rounds (best compiling state: {best} sorries)")
    if len(progress.get(jsp).get("rounds") or []) >= st["max_rounds_per_target"]:
        return _give_up(jsp, f"round limit ({st['max_rounds_per_target']}) reached")
    return progress.get(jsp)


BIG = 10**6


def _give_up(jsp: str, why: str) -> dict[str, Any]:
    doc = progress.get(jsp)
    progress.transition(doc, "dropped", why)
    progress.save(doc)
    return doc


def next_target() -> str | None:
    """The proof-search queue: approved/proving targets, easiest first (screen difficulty, then rank)."""
    docs = [d for d in progress.all_docs() if d.get("state") in ("proving", "approved")]
    docs.sort(key=lambda d: (d.get("state") != "proving", (d.get("screen") or {}).get("difficulty", 3), d["jsp"]))
    return docs[0]["jsp"] if docs else None


def loop(max_targets: int = 1, root: Path | None = None) -> list[str]:
    """For the always-on box: work the queue until it is empty or the runner blocks (budget/rate limit)."""
    worked = []
    for _ in range(max_targets):
        jsp = next_target()
        if not jsp:
            break
        try:
            prove(jsp, root=root)
        except claude_runner.Stopped:
            worked.append(jsp)
            break
        worked.append(jsp)
    return worked
