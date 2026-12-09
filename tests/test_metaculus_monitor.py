from datetime import UTC, datetime

import pytest

from core import notify
from initiatives.metaculus_bot import monitor

NOON = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)
REPO = "someone/forecast-bot"


@pytest.fixture
def with_repo(hub):
    def set_repo(reg):
        for item in reg["initiatives"]:
            if item["id"] == "metaculus_bot":
                item["repo"] = REPO

    hub.edit("registry.yaml", set_repo)


def fake_github(conclusions, state="active", failed_step="Forecast"):
    runs_ = [{"id": 100 - i, "conclusion": c, "created_at": f"2026-12-09T1{i}:11:00Z",
              "html_url": f"https://github.com/{REPO}/actions/runs/{100 - i}"} for i, c in enumerate(conclusions)]

    def get(path):
        if path.endswith(f"workflows/{monitor.WORKFLOW}"):
            return {"state": state}
        if "/runs?" in path:
            return {"workflow_runs": runs_}
        if path.endswith("/jobs"):
            return {"jobs": [{"steps": [{"name": "Install", "conclusion": "success"},
                                        {"name": failed_step, "conclusion": "failure"}]}]}
        raise AssertionError(path)

    return get


def test_no_repo_yet_is_skipped(hub):
    hub.edit("registry.yaml", lambda reg: [i.pop("repo", None) for i in reg["initiatives"]])
    assert monitor.check(fake_github([]), now=NOON)[0][0] == "no_repo"


def test_healthy_bot_sends_nothing(with_repo):
    assert monitor.check(fake_github(["success", "failure", "success"]), now=NOON)[0][0] == "ok"
    assert notify.outbox(now=NOON) == []


def test_two_failures_ping_once(with_repo):
    get = fake_github(["failure", "failure", "success"])
    assert monitor.check(get, now=NOON) == [("failing", "outbox")]
    assert monitor.check(get, now=NOON) == [("failing", "duplicate")]
    [n] = notify.outbox(now=NOON)
    assert "failed 2x" in n["title"] and "Forecast" in n["message"]


def test_cancelled_runs_do_not_break_the_streak(with_repo):
    s = monitor.status(REPO, fake_github(["failure", "cancelled", "failure", "success"]))
    assert s["failure_streak"] == 2


def test_credit_exhaustion_has_its_own_message(with_repo):
    monitor.check(fake_github(["failure", "failure"], failed_step=monitor.CREDIT_STEP), now=NOON)
    [n] = notify.outbox(now=NOON)
    assert "credit" in n["title"].lower() and "OPENROUTER_API_KEY" in n["message"]


def test_paused_schedule_pings(with_repo):
    out = monitor.check(fake_github(["success"], state="disabled_inactivity"), now=NOON)
    assert out == [("paused", "outbox")]


def test_private_repo_is_skipped_quietly(with_repo):
    def get(path):
        raise monitor.Unreachable("404")

    assert monitor.check(get, now=NOON)[0][0] == "unreachable"
    assert notify.outbox(now=NOON) == []
