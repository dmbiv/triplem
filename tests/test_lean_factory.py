"""Lean factory: parsing, matching, state, the prover harness and the claim package. No network, no Lean:
a fake `lake` stands in (the real-Lean end-to-end run is documented in initiatives/lean_factory/README.md)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import success

from initiatives.lean_factory import (
    catalog,
    claim,
    erdos,
    jobs,
    lean,
    prior_art,
    progress,
    project,
    prover,
    sources,
    targets,
)

INDEX = """
| No. | Problem | Current status | Lean proof | Eligible to claim | Solver claim status | Lean claim status |
| --- | --- | --- | --- | --- | --- | --- |
| JSP-000045 | [How large can prime gaps be?](catalog-0001-0100.md#JSP-000045) | Solved | No | No | Unavailable | Unavailable |
| JSP-000046 | [An open one](catalog-0001-0100.md#JSP-000046) | Open | No | No | Unavailable | Unavailable |
| JSP-000047 | [Done already](catalog-0001-0100.md#JSP-000047) | Solved | Yes | Yes | Unclaimed | Unclaimed |
"""

RECORDS = """
<a id="JSP-000045"></a>

## JSP-000045 · How large can prime gaps be?

| Field | Content |
| --- | --- |
| Problem description | How large can gaps between consecutive primes be? |
| Current status | Solved<br>Proof contributors: A. Author [Ma16]. |
| Lean proof | No |
| Problem sources | [Erdős #4](https://www.erdosproblems.com/4), the same question. |
| Publication details | &#91;Ma16&#93; [Large gaps](https://doi.org/10.4007/annals.2016.183.3.3) — Ann. of Math. (2016).<br>&#91;Ra38&#93; Old paper (1938). |

### Review notes

| Field · Review | Note |
| --- | --- |
| Record correction | solved in 2014 |

<a id="JSP-000046"></a>

## JSP-000046 · An open one

| Field | Content |
| --- | --- |
| Problem description | Open. |
| Lean proof | No |
"""

FC_FILE = """module

/-!
# Erdős Problem 4

*Reference:* [erdosproblems.com/4](https://www.erdosproblems.com/4)
- [Ra38] Rankin.
-/

namespace Erdos4

/-- Is it true that gaps are large infinitely often? -/
@[category research solved, question, AMS 11]
theorem erdos_4 : (∀ C > 0, C = C) := by
  sorry

/-- Rankin's theorem. -/
@[category research solved, AMS 11,
  formal_proof using lean4 at "https://example.org/proof"]
theorem erdos_4.variants.rankin : ∃ C > (0 : ℕ), C = C := by
  sorry

end Erdos4
"""


def _write_awards(base: Path) -> Path:
    (base / "problems").mkdir(parents=True)
    (base / "problems" / "README.md").write_text(INDEX)
    (base / "problems" / "catalog-0001-0100.md").write_text(RECORDS)
    return base


def test_catalog_parses_index_and_records(tmp_path):
    probs = {p.jsp: p for p in catalog.load(_write_awards(tmp_path / "awards"))}
    p = probs["JSP-000045"]
    assert p.solved_without_lean and not probs["JSP-000047"].solved_without_lean
    assert p.erdos_links == [4]
    assert p.bib_keys == {"Ma16", "Ra38"}
    assert p.solvers.startswith("A. Author")
    assert "solved in 2014" in p.review_notes
    assert p.url.endswith("catalog-0001-0100.md#JSP-000045")


def test_fc_file_parse():
    fc = erdos.parse_fc_file(FC_FILE, 4, "FormalConjectures/ErdosProblems/4.lean")
    names = [t.name for t in fc.theorems]
    assert names == ["Erdos4.erdos_4", "Erdos4.erdos_4.variants.rankin"]
    main = fc.main_theorems()
    assert [t.name for t in main] == ["Erdos4.erdos_4"] and main[0].research_solved and main[0].has_sorry
    assert erdos.qualify(fc, ["erdos_4", "Erdos4.erdos_4", "nope"]) == ["Erdos4.erdos_4", "Erdos4.erdos_4", "nope"]
    assert fc.theorems[1].formal_proofs == ["https://example.org/proof"]
    assert fc.module == "FormalConjectures.ErdosProblems.«4»" and "Ra38" in fc.bib_keys


@pytest.fixture
def awards(tmp_path):
    return {p.jsp: p for p in catalog.load(_write_awards(tmp_path / "awards"))}


def test_classify_tiers(awards):
    fc = {4: erdos.parse_fc_file(FC_FILE, 4, "x.lean")}
    m = targets.Matcher(fc)
    db = {4: {"informal_status": {"state": "proved"}, "formal_status": {"state": "unformalized"},
              "formalized": {"state": "yes"}}}
    row = targets.classify(awards["JSP-000045"], m.match(awards["JSP-000045"]), db, fc)
    assert row["erdos"]["match"] == "explicit" and row["tier"] == "A" and row["confirmed"]
    db[4]["formal_status"] = {"state": "Lean", "url": "https://example.org/x"}
    assert targets.classify(awards["JSP-000045"], m.match(awards["JSP-000045"]), db, fc)["tier"] == "X"
    # no formal-conjectures file -> C; a screening verdict overrides the match
    assert targets.classify(awards["JSP-000045"], m.match(awards["JSP-000045"]), {}, {})["tier"] == "C"
    assert m.match(awards["JSP-000045"], confirmed="none").erdos is None


def test_progress_transitions():
    doc = progress.get("JSP-000001")
    progress.transition(doc, "screened", "ok")
    progress.save(doc)
    again = progress.load("JSP-000001")
    assert again["state"] == "screened" and again["history"][0]["from"] == "new"
    with pytest.raises(ValueError):
        progress.transition(again, "bogus")


def test_lean_axiom_parsing_and_scan():
    out = "'P.solution' depends on axioms: [propext, Classical.choice, Quot.sound]\n"
    assert lean.parse_axioms(out, "P.solution") == ["propext", "Classical.choice", "Quot.sound"]
    assert lean.parse_axioms("'P.solution' does not depend on any axioms\n", "P.solution") == []
    assert lean.parse_axioms("nothing", "P.solution") is None
    src = "theorem t : True := by\n  native_decide -- comment sorry\n/- admit -/\naxiom bad : False\n"
    assert set(lean.scan(src)) == {"native_decide", "axiom_decl"}


def test_fc_statement_uses_type_of():
    text = project.fc_statement("JSP-000045", "FormalConjectures.ErdosProblems.«4»", ["Erdos4.erdos_4"], "abc", "T")
    assert "import FormalConjectures.ErdosProblems.«4»" in text
    assert "def statement : Prop :=\n    (type_of% @Erdos4.erdos_4)" in text
    assert "namespace Proofs.JSP000045" in text


# ------------------------------------------------------------------------------ prover harness (fake lake)

FAKE_LAKE = r'''#!{python}
import re, sys, pathlib
args = sys.argv[1:]
root = pathlib.Path.cwd()
def proof_text():
    return "".join(p.read_text() for p in root.glob("Proofs/*/Proof.lean"))
if args[:1] == ["build"]:
    sys.exit(1 if "BROKEN" in proof_text() else 0)
if args[:2] == ["env", "lean"]:
    f = root / args[2]
    text = f.read_text()
    m = re.search(r"#print axioms (\S+)", text)
    if m:
        decl = m.group(1)
        ax = "propext, sorryAx" if "sorry" in proof_text() else "propext"
        print(f"{decl} : statement")
        print(f"'{decl}' depends on axioms: [{ax}]")
    sys.exit(0)
sys.exit(0)
'''


@pytest.fixture
def proofs(tmp_path, monkeypatch, fake_claude):
    lake = tmp_path / "lake"
    lake.write_text(FAKE_LAKE.replace("{python}", sys.executable))
    lake.chmod(0o755)
    monkeypatch.setenv("TRIPLEM_LAKE", str(lake))
    root = project.init_repo(tmp_path / "proofs")
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "add", "-A"],
                   cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit",
                    "-qm", "template"], cwd=root, check=True)
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@t")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@t")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "commit.gpgsign")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "false")
    return root


def _approved_target(jsp="JSP-999999") -> str:
    sha = project.write_work_statement(jsp, "namespace Proofs.JSP999999\ndef statement : Prop := True\nend Proofs.JSP999999\n")
    doc = progress.get(jsp)
    doc["screen"] = {"recommendation": "go", "difficulty": 1}
    doc["statement"] = {"kind": "drafted", "sha256": sha, "review": {"verdict": "faithful", "plain_english": "True."}}
    progress.transition(doc, "statement_review")
    progress.save(doc)
    with pytest.raises(ValueError):
        jobs.approve(jsp, "0" * 64, "test")
    jobs.approve(jsp, sha, "test")
    return sha


def test_prover_round_reverts_tampering_and_passes(proofs, fake_claude, monkeypatch):
    sha = _approved_target()
    real_run = prover.claude_runner.run

    def agent(prompt, **kw):
        d = proofs / "Proofs" / "JSP999999"
        (d / "Proof.lean").write_text("import Proofs.JSP999999.Statement\ntheorem solution : statement := trivial\n")
        (d / "NOTES.md").write_text("done\n")
        with open(d / "Statement.lean", "a") as fh:
            fh.write("-- tampered\n")
        (proofs / "README.md").write_text("stray\n")
        return real_run(prompt, **kw)

    monkeypatch.setattr(prover.claude_runner, "run", agent)
    fake_claude.queue([(success("STATUS: COMPLETE", cost=0.3), 0)])
    rec = prover.round_once("JSP-999999", 1, proofs)
    assert rec["collect"]["statement_restored"] and rec["collect"]["reverted"] == ["README.md"]
    assert rec["passed"] and rec["axioms"] == ["propext"]
    assert project.sha256(proofs / "Proofs/JSP999999/Statement.lean") == sha
    assert (project.work_dir("JSP-999999") / "NOTES.md").read_text() == "done\n"
    assert progress.get("JSP-999999")["state"] == "proved"
    # the run is metered under lean_factory with the lean_prover role from hub/config.yaml
    argv = fake_claude.calls[0]["argv"]
    assert argv[argv.index("--model") + 1] == "claude-opus-5-5" and argv[argv.index("--effort") + 1] == "max"
    assert "Bash(lake env lean:*)" in argv[argv.index("--allowed-tools") + 1]


def test_prover_round_with_sorry_does_not_pass(proofs, fake_claude):
    _approved_target()
    fake_claude.queue([(success("STATUS: INCOMPLETE", cost=0.3), 0)])
    rec = prover.round_once("JSP-999999", 1, proofs)  # the stub Proof.lean still has `sorry`
    assert not rec["passed"] and rec["sorries"] == 1 and rec["audit"] == "proof_gap"
    assert progress.get("JSP-999999")["state"] == "proving"


def test_publish_commits_only_lean_files_and_builds_claim(proofs, fake_claude, monkeypatch):
    _approved_target()
    d = project.materialize("JSP-999999", proofs, None)
    (d / "Proof.lean").write_text("import Proofs.JSP999999.Statement\ntheorem solution : statement := trivial\n")
    (d / "NOTES.md").write_text("private notes\n")
    doc = progress.get("JSP-999999")
    progress.transition(doc, "proved")
    progress.save(doc)
    from initiatives.lean_factory import timestamp

    monkeypatch.setattr(timestamp, "_verify_and_claim", lambda jsp, root: claim.build(jsp))
    out = timestamp.publish("JSP-999999", proofs)
    assert out["state"] == "proved"  # no remote configured: committed locally, not published
    assert "NOT anchored" in out["proof"]["note"]
    files = subprocess.run(["git", "show", "--name-only", "--format=", "HEAD"], cwd=proofs, capture_output=True,
                           text=True).stdout.split()
    assert sorted(files) == ["Proofs.lean", "Proofs/JSP999999/Proof.lean", "Proofs/JSP999999/Statement.lean"]
    folder = Path(sources.data_dir()).parents[2] / out["claim"]["folder"]
    submit = (folder / "SUBMIT.md").read_text()
    assert submit.startswith("# SUBMIT") and "NOT READY" in submit
    body = (folder / "PR_BODY.md").read_text()
    assert "REPLACE_WITH_YOUR_NAME" in body and "- [x] I changed" not in body
    assert "claude-opus-5-5" in body  # AI disclosure comes from hub/config.yaml at runtime


def test_targets_write_skips_timestamp_only_change():
    doc = {"generated": "a", "counts": {"x": 1}, "targets": []}
    p = targets.write(doc)
    first = p.read_text()
    targets.write({**doc, "generated": "b"})
    assert p.read_text() == first
    assert yaml.safe_load(first)["generated"] == "a"


# ----------------------------------------------------------------------- screening, prepare, watcher


def _structured(obj, cost=0.2):
    payload = success("ok", cost=cost)
    payload["structured_output"] = obj
    return payload


@pytest.fixture
def upstream(tmp_path, monkeypatch, awards):
    fc_dir = tmp_path / "fc"
    (fc_dir / "FormalConjectures" / "ErdosProblems").mkdir(parents=True)
    (fc_dir / "FormalConjectures" / "ErdosProblems" / "4.lean").write_text(FC_FILE)
    awards_dir = tmp_path / "awards"
    dirs = {"formal_conjectures": fc_dir, "awards": awards_dir, "erdosproblems": tmp_path / "erdos"}
    monkeypatch.setattr(sources, "checkout", lambda name, refresh=True: dirs[name])
    monkeypatch.setattr(sources, "head", lambda path: "f" * 40)
    fc = {4: erdos.parse_fc_file(FC_FILE, 4, "FormalConjectures/ErdosProblems/4.lean")}
    db = {4: {"informal_status": {"state": "proved"}, "formal_status": {"state": "unformalized"}}}
    monkeypatch.setattr(jobs, "_upstream_data", lambda: (fc_dir, db, fc))
    # prior art: no corpus, no PRs (tests that need hits patch these again)
    monkeypatch.setattr(prior_art, "corpus_checkouts", lambda refresh=True: [])
    monkeypatch.setattr(prior_art, "search_prs", lambda jsp, retries=2: [])
    row = targets.classify(awards["JSP-000045"], targets.Matcher(fc).match(awards["JSP-000045"]), db, fc)
    targets.write({"targets": [row]})
    return dirs


SCREEN_GO = {"erdos_confirmed": 4, "erdos_evidence": "same references", "solved": True,
             "solution_source": "Ma16 Thm 1", "formal_proof_found": None, "fc_theorems": ["erdos_4"],
             "statement_fit": "exact", "difficulty": 2, "est_lean_lines": 300, "mathlib_gaps": [],
             "recommendation": "go", "reason": "short", "proof_sketch": "Step 1. ..."}


def test_screen_records_verdict_and_sketch(upstream, fake_claude):
    fake_claude.queue([(_structured(SCREEN_GO), 0)])
    doc = jobs.screen("JSP-000045")
    assert doc["state"] == "screened" and doc["screen"]["erdos_confirmed"] == 4
    assert "proof_sketch" not in doc["screen"]
    assert (project.work_dir("JSP-000045") / "SKETCH.md").read_text().strip().endswith("Step 1. ...")
    call = fake_claude.calls[0]
    argv = call["argv"]
    assert argv[argv.index("--model") + 1] == "claude-opus-5-5" and argv[argv.index("--effort") + 1] == "high"
    assert "Erdős #4" in call["stdin"] and "theorem erdos_4" in call["stdin"]
    assert "--json-schema" in argv
    assert "Prize-repo PRs naming this id: 0" in call["stdin"]
    # a known formal proof means someone already holds priority: dropped
    fake_claude.queue([(_structured({**SCREEN_GO, "formal_proof_found": "https://x/y"}), 0)])
    assert jobs.screen("JSP-000045")["state"] == "dropped"


def test_prepare_fc_statement_review_and_packet(upstream, fake_claude, proofs):
    fake_claude.queue([(_structured(SCREEN_GO), 0)])
    jobs.screen("JSP-000045")
    assert jobs.prepare_queue(5) == ["JSP-000045"]
    review = {"verdict": "faithful", "issues": [], "plain_english": "For every C > 0 ...",
              "questions_for_human": ["Is C real?"]}
    fake_claude.queue([(_structured(review, cost=1.0), 0)])
    doc = jobs.prepare("JSP-000045", proofs)
    assert doc["state"] == "statement_review" and doc["statement"]["kind"] == "formal_conjectures"
    stmt = (project.work_dir("JSP-000045") / "Statement.lean").read_text()
    assert "(type_of% @Erdos4.erdos_4)" in stmt
    packet = (project.work_dir("JSP-000045") / "FIDELITY.md").read_text()
    assert doc["statement"]["sha256"] in packet and "Is C real?" in packet
    argv = fake_claude.calls[-1]["argv"]
    assert argv[argv.index("--effort") + 1] == "max"  # verifier role
    # Danny rejects: the verbatim statement no longer counts as a fit, so the next prepare drafts one
    jobs.reject("JSP-000045", "misses part (ii)")
    assert progress.get("JSP-000045")["screen"]["statement_fit"] == "partial"
    assert jobs.prepare_queue(5) == ["JSP-000045"]  # back in the queue for a redraft
    doc = progress.get("JSP-000045")
    doc["statement"]["drafts"] = jobs.MAX_DRAFTS
    progress.save(doc)
    assert jobs.prepare_queue(5) == []  # out of attempts: left for Danny


def test_watch_marks_target_lost_when_someone_else_records_a_proof(upstream, monkeypatch):
    from initiatives.lean_factory import watch

    doc = progress.get("JSP-000045")
    progress.transition(doc, "proving")
    progress.save(doc)
    readme = upstream["awards"] / "problems" / "README.md"
    readme.write_text(readme.read_text().replace(
        "| JSP-000045 | [How large can prime gaps be?](catalog-0001-0100.md#JSP-000045) | Solved | No |",
        "| JSP-000045 | [How large can prime gaps be?](catalog-0001-0100.md#JSP-000045) | Solved | Yes |"))
    monkeypatch.setattr(targets, "build", lambda refresh=True: {"counts": {}, "targets": []})
    report = watch.run(search_prs=False)
    assert progress.get("JSP-000045")["state"] == "lost"
    assert {"jsp": "JSP-000045", "lost": True} in report["events"]


# ------------------------------------------------------------------------------- prior art (LLM-free)


def _corpus(tmp_path, numbers):
    d = tmp_path / "corpus"
    (d / "src/latest/ErdosProblems").mkdir(parents=True)
    for n in numbers:
        (d / f"src/latest/ErdosProblems/Erdos{n}.lean").write_text("theorem t : True := trivial\n")
    spec = {"name": "x/proofs", "url": "https://github.com/x/proofs", "ref": "main",
            "erdos_paths": ["src/latest/ErdosProblems/Erdos{n}.lean"]}
    return [(spec, d)]


def _pr(n, title, created="2026-09-20"):
    return {"number": n, "state": "closed", "title": title, "created": created, "merged": False,
            "url": f"https://github.com/TheJustinSunPrize/awards/pull/{n}"}


def test_prior_art_rules(tmp_path):
    co = _corpus(tmp_path, [4])
    sure = {"jsp": "JSP-000045", "erdos": {"number": 4, "match": "explicit"}}
    fuzzy = {"jsp": "JSP-000045", "erdos": {"number": 4, "match": "candidate"}}
    res = prior_art.evaluate(sure, co, [])
    assert res["blocked"] and res["corpus"] == ["https://github.com/x/proofs/blob/main/src/latest/ErdosProblems/Erdos4.lean"]
    res = prior_art.evaluate(fuzzy, co, [])  # an unconfirmed match is only a lead
    assert not res["blocked"] and res["corpus"] and "lead" in prior_art.block_text(res)
    res = prior_art.evaluate(fuzzy, [], [_pr(1, "docs: update problem status")])  # not a formalization
    assert not res["blocked"] and res["prs_total"] == 1 and res["prs_competing_count"] == 0
    res = prior_art.evaluate(fuzzy, [], [_pr(2, "JSP-000045: register Lean formalization (plby/lean-proofs)"),
                                         _pr(3, "Formalise JSP-000045", created="2026-09-18")])
    assert res["blocked"] and res["prs_competing_count"] == 2 and "oldest 2026-09-18" in res["reasons"][0]


def test_screen_with_prior_art_spends_no_claude_call(upstream, fake_claude, monkeypatch):
    monkeypatch.setattr(prior_art, "search_prs", lambda jsp, retries=2: [_pr(7, f"{jsp}: Lean formalization")])
    doc = jobs.screen("JSP-000045")
    assert doc["state"] == "dropped" and doc["prior_art"]["blocked"]
    assert "no screening call" in doc["history"][-1]["note"]
    assert fake_claude.calls == []
    assert prior_art.load()["JSP-000045"]["blocked"]  # cached: a block is never re-checked


def test_screen_queue_skips_blocked_and_stops_when_search_is_down(upstream, monkeypatch):
    assert [t["jsp"] for t in jobs.screen_queue(3)] == ["JSP-000045"]
    prior_art.save({"JSP-000045": {**prior_art.load()["JSP-000045"], "blocked": True}})
    assert jobs.screen_queue(3) == []
    prior_art.save({})

    def down(jsp, retries=2):
        raise prior_art.Unavailable("HTTP 403")

    monkeypatch.setattr(prior_art, "search_prs", down)
    assert jobs.screen_queue(3) == []  # never screen blind
    with pytest.raises(prior_art.Unavailable):
        jobs.screen("JSP-000045")
