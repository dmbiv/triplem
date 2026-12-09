from datetime import UTC, datetime, timedelta

import pytest

from core import notify, runs
from core.ledger import Ledger, record_checkin

NOON = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)


def test_write_read_roundtrip(hub):
    rec = runs.write({"kind": "run", "run_id": "r1", "initiative": "x", "job": "j", "result": "OK"}, now=NOON)
    path = hub.runs / "2026-12-09" / "test.jsonl"
    assert path.exists()
    assert runs.read(now=NOON) == [rec]
    with pytest.raises(ValueError):
        runs.write({"kind": "nope"})


def test_failure_streak_pings_once_per_streak():
    def finish(result, minutes):
        r = runs.Run(initiative="lean_factory", job="prove", started=NOON)
        r.set(result, f"{result} at {minutes}")
        runs.finish(r, now=NOON + timedelta(minutes=minutes))

    finish("Failed", 1)
    assert notify.notices(now=NOON + timedelta(hours=1)) == {}
    finish("Blocked", 2)  # budget/rate-limit stops do not break or extend the streak
    finish("Failed", 3)
    finish("Failed", 4)
    keys = [k for k in notify.notices(now=NOON + timedelta(hours=1)) if k.startswith("fail:")]
    assert len(keys) == 1
    finish("OK", 5)
    finish("Failed", 6)
    assert len([k for k in notify.notices(now=NOON + timedelta(hours=1)) if k.startswith("fail:")]) == 1


def test_run_context_marks_failed_and_blocked():
    class Stop(Exception):
        run_result = "Blocked"

    with pytest.raises(RuntimeError), runs.run("other", "a"):
        raise RuntimeError("boom")
    with pytest.raises(Stop), runs.run("other", "b"):
        raise Stop("budget")
    results = {r["job"]: r["result"] for r in runs.read(kinds=["run"])}
    assert results == {"a": "Failed", "b": "Blocked"}


def test_checkin_calibrates_capacity():
    led = Ledger()
    assert "provisional" in led.capacity(NOON).basis
    for day in range(5):  # $10 of metered usage in the week before the check-in
        runs.write({"kind": "usage", "run_id": f"r{day}", "initiative": "lean_factory", "cost_usd": 2.0},
                   now=NOON - timedelta(days=day + 1))
    assert record_checkin("2026-12-09", 25, "Pro", now=NOON) is not None  # 25%
    assert record_checkin("2026-12-09", 30, "Pro", now=NOON) is None  # same week: ignored
    led.ingest(now=NOON)
    cap = led.capacity(NOON + timedelta(minutes=1))
    assert cap.units == pytest.approx(40.0) and "calibrated" in cap.basis
    assert led.budget("lean_factory", NOON + timedelta(minutes=1)) == pytest.approx(40 * 0.65 * 0.30)


def test_tiny_usage_does_not_calibrate():
    runs.write({"kind": "usage", "run_id": "r", "initiative": "other", "cost_usd": 0.01}, now=NOON - timedelta(days=1))
    record_checkin("2026-12-09", 0.40, "Pro", now=NOON)
    led = Ledger()
    led.ingest(now=NOON)
    assert "provisional" in led.capacity(NOON + timedelta(minutes=1)).basis


def test_capacity_override_in_config(hub):
    hub.edit("config.yaml", lambda c: c["plan_usage"].__setitem__("week_capacity_units", 300))
    led = Ledger()
    assert led.capacity(NOON).units == 300


def test_unlisted_initiatives_share_other_bucket():
    runs.write({"kind": "usage", "run_id": "r", "initiative": "tariff_referral", "cost_usd": 0.3},
               now=NOON - timedelta(hours=1))
    led = Ledger()
    led.ingest(now=NOON)
    assert led.status("tariff_referral", NOON).bucket == "other"
    assert led.status("other", NOON).used == pytest.approx(0.3)
    assert led.status("lean_factory", NOON).used == 0
