"""Scout: one scan with a fake claude, scoring, dedupe, pings, decisions and the Notion queue."""

from __future__ import annotations

import pytest
import yaml
from conftest import success

from core import notify
from initiatives.scout import scout


def _structured(obj, cost=0.5):
    payload = success("ok", cost=cost, model="claude-opus-5-5")
    payload["structured_output"] = obj
    return payload


def cand(name, *, verdict="open", high=40000, scores=None, evidence="paid 2026 (https://x.example/p)"):
    return {
        "name": name, "one_liner": f"{name} runs and the marketplace pays.", "structure": "marketplace",
        "payer": "Example Marketplace", "payment_terms": "70% to the seller (https://x.example/terms)",
        "payment_evidence": evidence, "est_annual_usd_low": 2000, "est_annual_usd_high": high,
        "est_reasoning": "r", "crowding": {"summary": "3 listings since 2026-05", "competitor_count": 3,
                                           "oldest_competitor": "2026-05-01", "verdict": verdict},
        "danny_one_time": ["seller account"], "danny_recurring": [], "capital_usd": 0,
        "days_to_first_dollar": 30, "agent_work": "build and support", "llm_in_product": "none",
        "adult_account_needed": True, "account_note": "LLC", "risks": ["review delay"],
        "first_step": "measure demand", "sources": ["https://x.example/terms"],
        "scores": scores or {"money": 4, "evidence": 4, "openness": 4, "autonomy": 5, "speed": 4},
    }


def test_scan_records_scores_dedupes_and_pings(fake_claude):
    doc = scout.load()
    scout.merge(doc, {"candidates": [cand("Old idea")], "rejected": [{"name": "Contest X", "reason": "contest"}]},
                run_id="seed", angle="seed")
    scout.save(doc)
    out = {"candidates": [cand("Strong app gap"), cand("Crowded thing", verdict="crowded"), cand("old  IDEA")],
           "rejected": [{"name": "Shopify apps", "reason": "22,546 apps"}, {"name": "contest x", "reason": "dup"}],
           "checked": "12 searches"}
    fake_claude.queue([(_structured(out), 0)])
    res = scout.scan(angle_index=1)
    call = fake_claude.calls[0]
    argv, prompt = call["argv"], call["stdin"]
    assert argv[argv.index("--model") + 1] == "claude-opus-5-5" and argv[argv.index("--effort") + 1] == "high"
    assert "WebSearch" in argv[argv.index("--allowed-tools") + 1] and "--json-schema" in argv
    assert "Rescue-pool scale" in prompt and "- Old idea (new)" in prompt and "Contest X (rejected" in prompt
    assert "Competitions, prizes" in prompt and "{seen}" not in prompt
    names = [o["name"] for o in res["added"]]
    assert names == ["Strong app gap", "Crowded thing"]  # "old  IDEA" is a duplicate of "Old idea"
    strong, crowded = res["added"]
    assert strong["score"] == pytest.approx(4.2) and crowded["score"] == 2.5
    doc = scout.load()
    assert [r["name"] for r in doc["rejected"]] == ["Contest X", "Shopify apps"]
    assert doc["scans"][-1]["added"] == [strong["id"], crowded["id"]]
    keys = notify.notices()
    assert f"scout:{strong['id']}" in keys and f"scout:{crowded['id']}" not in keys


def test_angles_rotate_least_recently_used():
    doc = scout.load()
    first = scout.pick_angle(doc)
    doc["angles_last_used"][scout.angle_key(first)] = "2026-12-14T00:00:00Z"
    second = scout.pick_angle(doc)
    assert second != first
    for a in scout.settings()["angles"]:
        doc["angles_last_used"].setdefault(scout.angle_key(" ".join(a.split())), "2026-12-15T00:00:00Z")
    assert scout.pick_angle(doc) == first  # the oldest timestamp comes round again


def test_no_evidence_caps_score_and_decisions_flow():
    doc = scout.load()
    added = scout.merge(doc, {"candidates": [cand("Thin claim", evidence="")], "rejected": []},
                        run_id="r", angle="a")
    scout.save(doc)
    assert added[0]["score"] == 2.0
    oid = added[0]["id"]
    pending = scout.pending_notion()
    assert [p["id"] for p in pending] == [oid] and "**Crowding (open):**" in pending[0]["body"]
    scout.set_notion(oid, "page-1")
    assert scout.pending_notion() == []
    assert scout.decide(oid, "go", via="notion:page-1")["status"] == "go"
    with pytest.raises(ValueError):
        scout.decide(oid, "maybe", via="x")


def test_changelog_block_inlines_new_non_live_items(tmp_path, monkeypatch):
    from initiatives.scout import scout as sc
    f = tmp_path / "changelog_watch.yaml"
    f.write_text(yaml.safe_dump({"items": [
        {"platform": "Shopify developers", "category": "rescue", "title": "S", "link": "l", "first_seen": "2026-12-15"},
        {"platform": "HubSpot developers", "category": "rescue", "title": "H new", "link": "h",
         "first_seen": "2026-12-15", "summary": "sunset"},
        {"platform": "HubSpot developers", "category": "rescue", "title": "H old", "link": "o",
         "first_seen": "2026-12-01"},
    ]}))
    monkeypatch.setattr(sc, "CHANGELOG", f)
    angle = "Rescue pools (start from initiatives/scout/data/changelog_watch.yaml)"
    doc = {"angles_last_used": {sc.angle_key(angle): "2026-12-10T00:00:00Z"}}
    block = sc.changelog_block(angle, doc)
    assert "H new" in block and "H old" not in block and "| S |" not in block
    assert sc.changelog_block("Other angle", doc) == ""
