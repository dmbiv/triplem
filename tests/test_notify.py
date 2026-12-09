import urllib.request
from datetime import UTC, datetime, timedelta

import pytest

from core import notify, runs

NOON = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)  # Wed 12:00 ET
LATE = datetime(2026, 12, 10, 4, 0, tzinfo=UTC)  # Wed 23:00 ET, quiet hours
MORNING = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)  # Thu 07:00 ET


def test_tbd_channel_goes_to_outbox(hub):
    hub.set_channel("TBD")
    assert notify.channel_name() is None
    assert notify.urgent("x", "k1", "t", "m", now=NOON) == "outbox"
    assert [n["key"] for n in notify.outbox(now=NOON)] == ["k1"]


def test_dedupe_by_key():
    assert notify.urgent("x", "k1", "t", "m", now=NOON) == "outbox"
    assert notify.urgent("x", "k1", "t", "m", now=NOON) == "duplicate"


def test_quiet_hours_defer_then_flush(hub, monkeypatch):
    hub.set_channel("ntfy")
    sent = []
    monkeypatch.setitem(notify.SENDERS, "ntfy", lambda t, m, lvl: sent.append(t))
    assert notify.in_quiet_hours(LATE) and not notify.in_quiet_hours(MORNING)
    assert notify.urgent("x", "k1", "late ping", "m", now=LATE) == "deferred"
    assert notify.flush(LATE) == [] and sent == []
    assert notify.flush(MORNING) == [("k1", "sent")]
    assert sent == ["late ping"]
    assert notify.flush(MORNING) == []  # nothing left


def test_due_soon_breaks_quiet_hours(hub, monkeypatch):
    hub.set_channel("ntfy")
    monkeypatch.setitem(notify.SENDERS, "ntfy", lambda t, m, lvl: None)
    assert notify.urgent("x", "k1", "t", "m", due_at=LATE + timedelta(hours=3), now=LATE) == "sent"


def test_ntfy_request(hub, monkeypatch):
    hub.set_channel("ntfy")
    monkeypatch.setenv("NTFY_TOPIC", "triplem-test-topic")
    seen = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"{}"

    def fake_urlopen(req, timeout=None):
        seen["url"], seen["headers"], seen["data"] = req.full_url, dict(req.header_items()), req.data
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert notify.urgent("x", "k1", "Budget at 80% — regen", "body", now=NOON) == "sent"
    assert seen["url"] == "https://ntfy.sh/triplem-test-topic"
    assert seen["headers"]["Priority"] == "high" and seen["data"] == b"body"
    assert seen["headers"]["Title"].isascii()


def test_send_failure_lands_in_outbox_and_retries(hub, monkeypatch):
    hub.set_channel("ntfy")  # NTFY_TOPIC unset -> sender raises
    assert notify.urgent("x", "k1", "t", "m", now=NOON) == "outbox"
    assert "NTFY_TOPIC" in notify.outbox(now=NOON)[0]["error"]
    monkeypatch.setitem(notify.SENDERS, "ntfy", lambda t, m, lvl: None)
    assert notify.flush(NOON + timedelta(minutes=5)) == [("k1", "sent")]
    assert notify.outbox(now=NOON + timedelta(minutes=5)) == []


def test_mark_delivered_clears_outbox():
    notify.urgent("x", "k1", "t", "m", now=NOON)
    notify.mark_delivered("k1", "notion-task", now=NOON)
    assert notify.outbox(now=NOON) == []


def test_opportunity_threshold():
    assert notify.opportunity("Small prize", 4000, "m", now=NOON) == "queued"
    assert notify.opportunity("Big prize", 6000, "m", now=NOON) == "outbox"


@pytest.mark.parametrize(
    "now, due",
    [
        (datetime(2026, 12, 13, 23, 30, tzinfo=UTC), False),  # Sun 18:30 ET
        (datetime(2026, 12, 14, 0, 5, tzinfo=UTC), True),  # Sun 19:05 ET
        (datetime(2026, 12, 14, 4, 30, tzinfo=UTC), True),  # Sun 23:30 ET (late cron run)
        (datetime(2026, 12, 14, 13, 0, tzinfo=UTC), False),  # Mon 08:00 ET
    ],
)
def test_digest_window(now, due):
    assert notify._digest_due(now) is due


def test_digest_sends_once_and_saves(hub):
    now = datetime(2026, 12, 14, 0, 5, tzinfo=UTC)
    runs.write({"kind": "run", "run_id": "r1", "initiative": "lean_factory", "job": "prove", "result": "Failed",
                "summary": "lake build failed"}, now=now - timedelta(days=1))
    assert notify.digest(now, if_due=True) == "outbox"
    assert notify.digest(now, if_due=True) == "duplicate"
    text = (hub.runs / "digests" / "2026-12-13.md").read_text()
    assert "FAILED lean_factory/prove" in text and "Open decisions" in text
    assert notify.digest(datetime(2026, 12, 9, 17, tzinfo=UTC), if_due=True) == "not-due"
