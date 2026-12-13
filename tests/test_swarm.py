from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import success

from core import swarm
from core.claude_runner import BudgetExceeded

DOC = """# Narrative

## Problem

Autoimmune diseases affect millions of Americans. [[C01]] Diet is a common question in clinic. [[C02]]

## Product

The pattern finder flagged a false strong signal in 6.0% of simulated null runs at 21 days. [[C03]]
"""


@dataclass
class Res:
    structured: dict[str, Any] | None
    run_id: str = "r-test"
    model: str = "claude-opus-5-5"
    effort: str = "max"
    text: str | None = None


class FakeRunner:
    """Answers verifier and reviewer calls from a policy function; records every call."""

    def __init__(self, policy=None, review=None):
        self.calls: list[dict[str, Any]] = []
        self.policy = policy or (lambda cid, slot: "supported")
        self.review_out = review or {"objections": [], "uncovered_claims": [], "verdict": "fine"}

    def __call__(self, prompt: str, **kw: Any) -> Res:
        self.calls.append({"prompt": prompt, **kw})
        if kw["json_schema"] is swarm.REVIEW_SCHEMA:
            return Res(self.review_out)
        ids = [line.split("]")[0][1:] for line in prompt.splitlines() if line.startswith("[C")]
        slot = sum(1 for c in self.calls if c["json_schema"] is swarm.VERDICT_SCHEMA and ids[0] in c["prompt"])
        verdicts = []
        for cid in ids:
            v = self.policy(cid, slot)
            if v is None:
                continue
            verdicts.append({"id": cid, "verdict": v, "quote": "quoted words" if v == "supported" else "",
                             "reason": f"{v} by fake"})
        return Res({"source_checked": "fake", "verdicts": verdicts})

    @property
    def verify_calls(self) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["json_schema"] is swarm.VERDICT_SCHEMA]


def claims() -> list[dict[str, Any]]:
    return [
        {"id": "C01", "kind": "cited", "section": "Problem",
         "text": "Autoimmune diseases affect millions of Americans.",
         "source": {"pmid": "123", "citation": "Doe J. Paper. J Med. 2025."}},
        {"id": "C02", "kind": "cited", "section": "Problem", "text": "Diet is a common question in clinic.",
         "source": {"pmid": "123", "citation": "Doe J. Paper. J Med. 2025."}},
        {"id": "C03", "kind": "product", "section": "Product",
         "text": "The pattern finder flagged a false strong signal in 6.0% of simulated null runs at 21 days.",
         "source": {"path": "evidence/sim.json"}},
    ]


@pytest.fixture
def ledger_path(hub) -> Path:
    d = hub.root / "pkg"
    d.mkdir()
    (d / "narrative.md").write_text(DOC)
    (hub.root / "evidence").mkdir()
    (hub.root / "evidence" / "sim.json").write_text("{}")
    path = d / "claims.yaml"
    write_ledger(path, claims())
    return path


def write_ledger(path: Path, items: list[dict[str, Any]], accepted: dict[str, str] | None = None) -> None:
    path.write_text(yaml.safe_dump({"initiative": "nih_cluster", "document": "narrative.md", "claims": items,
                                    "accepted_objections": accepted or {}}, sort_keys=False))


def test_check_passes_clean_ledger(ledger_path):
    errors, warnings = swarm.check(swarm.load(ledger_path))
    assert errors == [] and warnings == []


def test_check_catches_drift_markers_and_missing_sources(ledger_path):
    items = claims()
    items[0]["text"] = "Autoimmune diseases affect tens of millions of Americans."
    items[1]["source"] = {"citation": "Doe J."}
    items[2]["source"] = {"path": "evidence/missing.json"}
    write_ledger(ledger_path, items)
    doc = ledger_path.with_name("narrative.md")
    doc.write_text(DOC + "\nWe saw 40% fewer flares in a study. [[C09]]\nUsers logged 12 meals a day.\n")
    errors, warnings = swarm.check(swarm.load(ledger_path))
    joined = "\n".join(errors)
    assert "C01: text not found" in joined
    assert "C02: cited claims need a pmid" in joined
    assert "source path does not exist" in joined
    assert "[[C09]] in the document has no ledger entry" in joined
    assert any("Users logged 12 meals a day." in w for w in warnings)


def test_unanimous_support_verifies_and_batches_by_source(ledger_path):
    runner = FakeRunner()
    led = swarm.load(ledger_path)
    swarm.verify(led, runner=runner, log=lambda _: None)
    # C01+C02 share a PMID: one run per verifier for them, one per verifier for C03.
    assert len(runner.verify_calls) == 6
    assert all(c["role"] == "verifier" and c["initiative"] == "nih_cluster" for c in runner.calls)
    web = [c for c in runner.verify_calls if "C01" in c["prompt"]]
    assert all("C02" in c["prompt"] and c["tools"] == "WebFetch,WebSearch" for c in web)
    repo = [c for c in runner.verify_calls if "C03" in c["prompt"]]
    assert all(c["tools"] == "Read,Grep,Glob,Bash" and "Bash(node *)" in c["allowed_tools"] for c in repo)
    st = swarm.status(led)
    assert st["counts"] == {"verified": 3, "flagged": 0, "pending": 0}
    assert not st["ready"] and st["review"] == "not run"
    swarm.review(led, runner=runner, log=lambda _: None)
    assert swarm.status(led)["ready"]
    # Verified claims are never re-run.
    swarm.verify(led, runner=runner, log=lambda _: None)
    assert len(runner.verify_calls) == 6


def test_one_dissent_flags_and_is_sticky_until_the_claim_changes(ledger_path):
    runner = FakeRunner(policy=lambda cid, slot: "not_supported" if (cid, slot) == ("C01", 2) else "supported")
    led = swarm.load(ledger_path)
    swarm.verify(led, runner=runner, log=lambda _: None)
    st = swarm.status(led)
    assert [f["id"] for f in st["flagged"]] == ["C01"] and not st["ready"]
    assert "not supported" in st["flagged"][0]["reasons"][0]
    again = FakeRunner()
    swarm.verify(swarm.load(ledger_path), runner=again, retry_unverifiable=True, log=lambda _: None)
    assert again.verify_calls == []  # re-running cannot launder a dissent
    assert swarm.status(led)["counts"]["flagged"] == 1

    items = claims()
    items[0]["text"] = "Autoimmune diseases affect millions of Americans."
    items[0]["source"] = {"pmid": "456", "citation": "Roe R. Better paper. 2026."}
    write_ledger(ledger_path, items)
    fresh = FakeRunner()
    swarm.verify(swarm.load(ledger_path), runner=fresh, log=lambda _: None)
    assert len(fresh.verify_calls) == 3 and all("C01" in c["prompt"] for c in fresh.verify_calls)
    assert swarm.status(swarm.load(ledger_path))["counts"]["verified"] == 3


def test_cannot_verify_retries_only_on_request(ledger_path):
    runner = FakeRunner(policy=lambda cid, slot: "cannot_verify" if cid == "C03" and slot == 1 else "supported")
    led = swarm.load(ledger_path)
    swarm.verify(led, runner=runner, log=lambda _: None)
    assert [f["id"] for f in swarm.status(led)["flagged"]] == ["C03"]
    plain = FakeRunner()
    swarm.verify(led, runner=plain, log=lambda _: None)
    assert plain.verify_calls == []
    retry = FakeRunner()
    swarm.verify(led, runner=retry, retry_unverifiable=True, log=lambda _: None)
    assert len(retry.verify_calls) == 1
    assert swarm.status(led)["counts"]["verified"] == 3


def test_supported_without_quote_or_missing_verdict_is_not_accepted(ledger_path):
    def runner(prompt, **kw):
        return Res({"source_checked": "x", "verdicts": [{"id": "C01", "verdict": "supported", "reason": "trust me"}]})

    led = swarm.load(ledger_path)
    swarm.verify(led, runner=runner, only={"C01", "C02"}, log=lambda _: None)
    recs = swarm.read_records(led)
    c01 = [r for r in recs if r["claim_id"] == "C01"]
    c02 = [r for r in recs if r["claim_id"] == "C02"]
    assert {r["verdict"] for r in c01} == {"cannot_verify"} and "without quoting" in c01[0]["reason"]
    assert {r["verdict"] for r in c02} == {"cannot_verify"} and "no verdict" in c02[0]["reason"]


def test_stop_mid_run_keeps_finished_verdicts(ledger_path):
    inner = FakeRunner()

    def runner(prompt, **kw):
        if len(inner.calls) >= 2:
            raise BudgetExceeded("nih_cluster weekly budget used")
        return inner(prompt, **kw)

    led = swarm.load(ledger_path)
    with pytest.raises(BudgetExceeded):
        swarm.verify(led, runner=runner, log=lambda _: None)
    assert len(swarm.read_records(led)) == 4  # two finished runs (C01+C02, verifiers 1 and 2) are kept
    assert swarm.status(led)["counts"]["pending"] == 3


def test_ledger_errors_block_verifier_spend(ledger_path):
    items = claims()
    items[0]["text"] = "Something the document never says."
    write_ledger(ledger_path, items)
    runner = FakeRunner()
    with pytest.raises(ValueError, match="fails check"):
        swarm.verify(swarm.load(ledger_path), runner=runner, log=lambda _: None)
    assert runner.calls == []


def test_review_objections_gate_until_accepted_and_go_stale_on_edit(ledger_path):
    runner = FakeRunner(review={
        "objections": [{"severity": "blocking", "section": "Product", "quote": "6.0%", "problem": "No denominator."},
                       {"severity": "minor", "problem": "Tone."}],
        "uncovered_claims": [], "verdict": "close"})
    led = swarm.load(ledger_path)
    swarm.verify(led, runner=runner, log=lambda _: None)
    rec = swarm.review(led, runner=runner, log=lambda _: None)
    st = swarm.status(led)
    assert not st["ready"] and [o["severity"] for o in st["open_objections"]] == ["blocking"]
    oid = rec["objections"][0]["id"]
    # A cached review is not re-run for the same document.
    swarm.review(led, runner=runner, log=lambda _: None)
    assert sum(1 for c in runner.calls if c["json_schema"] is swarm.REVIEW_SCHEMA) == 1

    write_ledger(ledger_path, claims(), accepted={oid: "Danny: denominator is stated in the figure caption."})
    assert swarm.status(swarm.load(ledger_path))["ready"]

    doc = ledger_path.with_name("narrative.md")
    doc.write_text(DOC + "\nWe plan to add a Spanish version.\n")
    st = swarm.status(swarm.load(ledger_path))
    assert not st["ready"] and st["review"].startswith("stale")


def test_uncovered_claims_from_review_block(ledger_path):
    runner = FakeRunner(review={"objections": [], "verdict": "ok",
                                "uncovered_claims": [{"quote": "Diet is a common question", "why": "needs a source"}]})
    led = swarm.load(ledger_path)
    swarm.verify(led, runner=runner, log=lambda _: None)
    swarm.review(led, runner=runner, log=lambda _: None)
    st = swarm.status(led)
    assert not st["ready"] and st["open_objections"][0]["problem"] == "uncovered claim"


def test_real_runner_flags_reach_claude(ledger_path, fake_claude):
    verdicts = {"source_checked": "pubmed", "verdicts": [
        {"id": "C01", "verdict": "supported", "quote": "q", "reason": "r"},
        {"id": "C02", "verdict": "supported", "quote": "q", "reason": "r"}]}
    payload = success(json.dumps(verdicts), model="claude-opus-5-5")
    payload["structured_output"] = verdicts
    fake_claude.queue([(payload, 0)])
    led = swarm.load(ledger_path)
    swarm.verify(led, only={"C01", "C02"}, log=lambda _: None)
    assert len(fake_claude.calls) == 3
    argv = fake_claude.calls[0]["argv"]
    assert argv[argv.index("--model") + 1] == "claude-opus-5-5"
    assert argv[argv.index("--effort") + 1] == "max"
    assert argv[argv.index("--tools") + 1] == "WebFetch,WebSearch"
    assert json.loads(argv[argv.index("--json-schema") + 1]) == swarm.VERDICT_SCHEMA
    assert "Doe J. Paper" in fake_claude.calls[0]["stdin"]
    assert swarm.status(led)["counts"]["verified"] == 2


def test_cli_status_exit_codes(ledger_path, capsys):
    assert swarm.main(["check", str(ledger_path)]) == 0
    assert swarm.main(["status", str(ledger_path)]) == 1
    assert "NOT READY: 0/3 claims verified" in capsys.readouterr().out
