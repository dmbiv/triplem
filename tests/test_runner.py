from datetime import UTC, datetime, timedelta

import pytest
from conftest import error, success

from core import claude_runner, config, notify, runs
from core.claude_runner import (
    BillingGuardError,
    BudgetExceeded,
    ClaudeError,
    InitiativeStopped,
    RateLimited,
    parse_reset,
)
from core.ledger import Ledger

NOON = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)  # Wed 12:00 ET, outside quiet hours
REGEN_BUDGET = 20.0 * 0.65 * 0.30  # provisional Pro capacity x triplem share x regen share


def at_noon():
    return NOON


def spend(initiative: str, cost: float, when: datetime = NOON - timedelta(hours=1)) -> None:
    runs.write({"kind": "usage", "run_id": "r-old", "initiative": initiative, "role": "regen_writer",
                "model": "claude-opus-5-5", "effort": "max", "cost_usd": cost}, now=when)


def test_success_logs_tokens_and_uses_config_model(fake_claude):
    fake_claude.queue([(success("OK", cost=0.02), 0)])
    res = claude_runner.run("Reply OK", role="cheap_utility", initiative="other", now_fn=at_noon)
    assert res.ok and res.text == "OK"
    call = fake_claude.calls[0]
    argv = call["argv"]
    assert call["stdin"] == "Reply OK"
    assert argv[argv.index("--model") + 1] == "claude-haiku-5-5"
    assert argv[argv.index("--effort") + 1] == "low"
    assert argv[argv.index("--output-format") + 1] == "json"
    assert float(argv[argv.index("--max-budget-usd") + 1]) == pytest.approx(20 * 0.65 * 0.05, abs=1e-3)
    usage = runs.read(kinds=["usage"], now=NOON)
    assert usage[0]["input_tokens"] == 2 and usage[0]["cache_read_input_tokens"] == 600
    assert usage[0]["cost_usd"] == 0.02 and usage[0]["run_id"] == res.run_id
    led = Ledger()
    led.ingest(now=NOON)
    assert led.status("other", NOON).used == pytest.approx(0.02)


def test_premium_role_gets_max_effort(fake_claude):
    fake_claude.queue([(success(model="claude-opus-5-5"), 0)])
    claude_runner.run("prove", role="lean_prover", initiative="lean_factory", now_fn=at_noon)
    argv = fake_claude.calls[0]["argv"]
    assert argv[argv.index("--model") + 1] == "claude-opus-5-5"
    assert argv[argv.index("--effort") + 1] == "max"


def test_api_key_is_refused(fake_claude, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    with pytest.raises(BillingGuardError):
        claude_runner.run("x", role="cheap_utility", initiative="other", now_fn=at_noon)
    assert fake_claude.calls == []


def test_paused_initiative_is_refused(fake_claude):
    with pytest.raises(InitiativeStopped):
        claude_runner.run("x", role="builder", initiative="bittensor_miner", now_fn=at_noon)
    assert fake_claude.calls == []


def test_fake_budget_breach_pauses_and_pings(fake_claude):
    """Phase 0 done-when: a budget breach pauses the initiative and pings Danny."""
    fake_claude.queue([(success(), 0)])
    spend("regen_factory", REGEN_BUDGET)
    with pytest.raises(BudgetExceeded):
        claude_runner.run("write", role="regen_writer", initiative="regen_factory", now_fn=at_noon)
    assert fake_claude.calls == []  # paused: claude was never called
    pings = [n for n in notify.outbox(now=NOON) if n["key"].startswith("budget100:regen_factory")]
    assert len(pings) == 1 and "paused" in pings[0]["title"]
    # other initiatives keep running
    claude_runner.run("x", role="lean_statement", initiative="lean_factory", now_fn=at_noon)
    # a second breach in the same week does not ping again
    with pytest.raises(BudgetExceeded):
        claude_runner.run("write", role="regen_writer", initiative="regen_factory", now_fn=at_noon)
    assert len([n for n in notify.notices(now=NOON) if n.startswith("budget100:")]) == 1


def test_budget_breach_sends_through_configured_channel(fake_claude, hub, monkeypatch):
    hub.set_channel("ntfy")
    sent = []
    monkeypatch.setitem(notify.SENDERS, "ntfy", lambda t, m, lvl: sent.append((t, lvl)))
    spend("regen_factory", REGEN_BUDGET * 2)
    with pytest.raises(BudgetExceeded):
        claude_runner.run("write", role="regen_writer", initiative="regen_factory", now_fn=at_noon)
    assert sent and sent[0][1] == "urgent"


def test_80_percent_warns_but_runs(fake_claude):
    fake_claude.queue([(success(), 0)])
    spend("regen_factory", REGEN_BUDGET * 0.85)
    claude_runner.run("write", role="regen_writer", initiative="regen_factory", now_fn=at_noon)
    assert len(fake_claude.calls) == 1
    assert any(n["key"].startswith("budget80:regen_factory") for n in notify.outbox(now=NOON))


def test_cli_max_budget_subtype_is_budget_exceeded(fake_claude):
    fake_claude.queue([(error(subtype="error_max_budget_usd", errors=["Reached maximum budget"], cost=0.5), 1)])
    with pytest.raises(BudgetExceeded):
        claude_runner.run("x", role="regen_writer", initiative="regen_factory", now_fn=at_noon)
    assert runs.read(kinds=["usage"], now=NOON)[0]["cost_usd"] == 0.5


def test_rate_limit_backs_off_until_reset(fake_claude):
    fake_claude.queue([(error(result="You've hit your limit · resets 3pm (America/New_York)"), 1)])
    with pytest.raises(RateLimited) as exc:
        claude_runner.run("x", role="cheap_utility", initiative="other", now_fn=at_noon)
    assert exc.value.until == datetime(2026, 12, 9, 15, 0, tzinfo=config.TZ)
    with pytest.raises(RateLimited):  # account-wide backoff: no second call
        claude_runner.run("x", role="builder", initiative="lean_factory", now_fn=at_noon)
    assert len(fake_claude.calls) == 1
    later = datetime(2026, 12, 9, 20, 1, tzinfo=UTC)
    fake_claude.queue([(success(), 0)])
    assert claude_runner.run("x", role="cheap_utility", initiative="other", now_fn=lambda: later).ok


def test_rate_limit_wait_mode_sleeps_then_runs(fake_claude):
    clock = [NOON]
    fake_claude.queue([(error(result="Claude AI usage limit reached|1796846400"), 1), (success(), 0)])

    def sleep(seconds):
        clock[0] += timedelta(seconds=seconds)

    res = claude_runner.run("x", role="cheap_utility", initiative="other", wait_on_rate_limit=True,
                            now_fn=lambda: clock[0], sleep=sleep)
    assert res.ok and clock[0] >= datetime.fromtimestamp(1796846400, UTC)


def test_transient_errors_retry(fake_claude):
    fake_claude.queue([(error(result="Overloaded", status=529), 1), (success(), 0)])
    slept = []
    res = claude_runner.run("x", role="cheap_utility", initiative="other", now_fn=at_noon, sleep=slept.append)
    assert res.ok and slept == [30]


def test_garbage_output_exhausts_retries(fake_claude):
    fake_claude.queue([(None, 1)])
    with pytest.raises(ClaudeError):
        claude_runner.run("x", role="cheap_utility", initiative="other", now_fn=at_noon, sleep=lambda s: None)
    assert len(fake_claude.calls) == 3


def test_real_error_is_not_retried(fake_claude):
    fake_claude.queue([(error(result="something broke"), 1)])
    with pytest.raises(ClaudeError):
        claude_runner.run("x", role="cheap_utility", initiative="other", now_fn=at_noon, sleep=lambda s: None)
    assert len(fake_claude.calls) == 1


def test_cli_writes_run_record(fake_claude, capsys):
    fake_claude.queue([(success("OK"), 0)])
    rc = claude_runner.main(["--role", "cheap_utility", "--initiative", "other", "--job", "smoke-test",
                             "--prompt", "Reply OK"])
    assert rc == 0
    rec = runs.read(kinds=["run"])[0]
    assert rec["job"] == "smoke-test" and rec["result"] == "OK"
    row = runs.pending()[0]
    assert row["tokens"] == 706 and row["model"] == "claude-haiku-5-5 (low)"


def test_cli_blocked_exit_code(fake_claude):
    assert claude_runner.main(["--role", "builder", "--initiative", "bittensor_miner", "--prompt", "x"]) == 2
    assert runs.read(kinds=["run"])[0]["result"] == "Blocked"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Claude AI usage limit reached|1796846400", datetime.fromtimestamp(1796846400, UTC)),
        ("5-hour limit reached ∙ resets 3pm", datetime(2026, 12, 9, 15, 0, tzinfo=config.TZ)),
        ("You've hit your limit · resets 9am (America/New_York)", datetime(2026, 12, 10, 9, 0, tzinfo=config.TZ)),
        ("Weekly limit reached · resets Dec 12, 9am", datetime(2026, 12, 12, 9, 0, tzinfo=config.TZ)),
        ("weekly limit, resets Thu 9:00 AM", datetime(2026, 12, 10, 9, 0, tzinfo=config.TZ)),
        ("weekly limit, resets Wed 9:00 AM", datetime(2026, 12, 16, 9, 0, tzinfo=config.TZ)),
        ("limit reached, resets at 6:30 p.m. (UTC)", datetime(2026, 12, 9, 18, 30, tzinfo=UTC)),
        ("limit reached, resets at 3:30 p.m. (UTC)", datetime(2026, 12, 10, 15, 30, tzinfo=UTC)),
        ("rate limited, try later", None),
    ],
)
def test_parse_reset(text, expected):
    assert parse_reset(text, NOON) == expected
