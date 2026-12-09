from datetime import UTC, datetime

from core import config, deadlines, notify

NOW = datetime(2026, 12, 16, 17, 0, tzinfo=UTC)  # Wed Dec 16 12:00 ET


def test_registry_deadlines_load_in_new_york_time():
    items = {d.key: d for d in deadlines.load()}
    oh = next(d for d in items.values() if d.what == "NOURISH office hours" and d.day.day == 17)
    assert oh.due_at == datetime(2026, 12, 17, 16, 0, tzinfo=config.TZ)
    regen = next(d for d in items.values() if d.what == "Evidence packages due")
    assert regen.due_at == datetime(2027, 3, 26, 0, 0, tzinfo=config.TZ)  # date-only: start of day


def test_watch_pings_within_48h_once():
    first = dict(deadlines.watch(NOW))
    assert any("nourish-office-hours" in k for k in first)  # Thu Dec 17 16:00 ET is 28h away
    second = dict(deadlines.watch(NOW))
    assert all(v in ("duplicate",) for k, v in second.items() if not v.startswith("flushed"))


def test_done_and_killed_are_skipped(hub):
    def mark(reg):
        for item in reg["initiatives"]:
            if item["id"] == "nih_cluster":
                item["deadlines"][0]["done"] = True
            if item["id"] == "emergent_ventures":
                item["status"] = "killed"

    hub.edit("registry.yaml", mark)
    labels = [d.label() for d in deadlines.upcoming(30, datetime(2026, 12, 10, 12, tzinfo=UTC))]
    assert not any("NOURISH office hours" in x and "Dec 17" in x for x in labels)
    assert not any("emergent_ventures" in x for x in labels)


def test_kill_dates():
    kills = deadlines.kill_dates(days=60, now=datetime(2026, 12, 10, 12, tzinfo=UTC))
    assert {"id": "lean_factory", "kill_date": "2027-02-03", "passed": False} in kills
    passed = deadlines.kill_dates(days=0, now=datetime(2027, 2, 4, 12, tzinfo=UTC))
    assert any(k["id"] == "lean_factory" and k["passed"] for k in passed)


def test_export_has_notion_pages():
    rows = deadlines.export()
    assert all(r["initiative_page"] for r in rows)
    assert len({r["key"] for r in rows}) == len(rows)


def test_watch_uses_configured_hours(hub):
    hub.edit("config.yaml", lambda c: c["notifications"].__setitem__("urgent", [{"human_task_due_within_hours": 1}]))
    assert notify.urgent_rule("human_task_due_within_hours") == 1
    assert [r for r in deadlines.watch(NOW) if not r[1].startswith("flushed")] == []
