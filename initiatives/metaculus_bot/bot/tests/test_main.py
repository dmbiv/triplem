import json

import main
from forecast_bot import credits


def test_credit_check_blocks_when_low(monkeypatch, tmp_path):
    monkeypatch.setattr(credits, "key_status", lambda *a, **k: credits.KeyStatus(99.0, 100.0, 1.0))
    out = tmp_path / "s.json"
    assert main.main(["--mode", "credit_check", "--summary-file", str(out)]) == 3
    assert json.loads(out.read_text())["status"] == "low_credit"


def test_credit_check_passes(monkeypatch):
    monkeypatch.setattr(credits, "key_status", lambda *a, **k: credits.KeyStatus(1.0, 100.0, 99.0))
    assert main.main(["--mode", "credit_check"]) == 0


def test_tournament_mode_discovers_and_publishes(monkeypatch, tmp_path):
    from forecast_bot import metaculus

    monkeypatch.setattr(credits, "key_status", lambda *a, **k: None)
    monkeypatch.setattr(metaculus, "discover_tournaments", lambda: ("fall-futureeval-2026", "minibench"))
    fetched = []
    monkeypatch.setattr(
        metaculus.ReliableMetaculusClient,
        "get_all_open_questions_from_tournament",
        lambda self, t: fetched.append(t) or [],
    )
    out = tmp_path / "s.json"
    assert main.main(["--mode", "tournament", "--summary-file", str(out)]) == 0
    summary = json.loads(out.read_text())
    assert fetched == ["fall-futureeval-2026", "minibench"]
    assert summary["publish"] is True and summary["questions_found"] == 0 and summary["status"] == "ok"


def test_anthropic_key_is_ignored(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "should-not-be-used")
    monkeypatch.setattr(credits, "key_status", lambda *a, **k: None)
    main.main(["--mode", "credit_check"])
    import os

    assert "ANTHROPIC_API_KEY" not in os.environ
