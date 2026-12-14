"""Every test runs against a throwaway copy of hub/ with its own runs/ and ledger."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
SECRET_ENV = ("ANTHROPIC_API_KEY", "NTFY_TOPIC", "NTFY_SERVER", "NTFY_TOKEN", "PUSHOVER_TOKEN", "PUSHOVER_USER",
              "SMTP_HOST", "NOTIFY_EMAIL_TO", "SMTP_USER", "SMTP_PASSWORD", "TRIPLEM_CLAUDE_BIN")


class Hub:
    def __init__(self, root: Path):
        self.root = root

    def edit(self, name: str, fn) -> None:
        path = self.root / "hub" / name
        data = yaml.safe_load(path.read_text())
        fn(data)
        path.write_text(yaml.safe_dump(data, sort_keys=False))

    def set_channel(self, channel: str) -> None:
        self.edit("config.yaml", lambda c: c["notifications"].__setitem__("channel", channel))

    @property
    def runs(self) -> Path:
        return self.root / "runs"


@pytest.fixture(autouse=True)
def hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Hub:
    root = tmp_path / "repo"
    shutil.copytree(REPO / "hub", root / "hub")
    monkeypatch.setenv("TRIPLEM_ROOT", str(root))
    monkeypatch.setenv("TRIPLEM_RUNS_DIR", str(root / "runs"))
    monkeypatch.setenv("TRIPLEM_LEDGER", str(root / "ledger" / "ledger.sqlite"))
    monkeypatch.setenv("TRIPLEM_SOURCE", "test")
    for name in SECRET_ENV:
        monkeypatch.delenv(name, raising=False)
    hub = Hub(root)
    # Tests exercise these initiatives' code as if they were running; the live registry may have them
    # paused or killed. bittensor_miner stays paused (a test relies on that).
    running = {"lean_factory", "nih_cluster", "kaggle_search", "metaculus_bot"}
    hub.edit("registry.yaml", lambda r: [i.__setitem__("status", "building") for i in r["initiatives"]
                                         if i["id"] in running])
    return hub


class FakeClaude:
    """A stand-in `claude` binary: replays queued (json payload, exit code) responses and logs calls."""

    def __init__(self, tmp: Path):
        self.dir = tmp / "fake_claude"
        self.dir.mkdir()
        self.bin = self.dir / "claude"
        self.bin.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            f"d = {str(self.dir)!r}\n"
            "q = json.load(open(os.path.join(d, 'queue.json')))\n"
            "n = len(open(os.path.join(d, 'calls.jsonl')).readlines()) if os.path.exists(os.path.join(d, 'calls.jsonl')) else 0\n"  # noqa: E501
            "with open(os.path.join(d, 'calls.jsonl'), 'a') as f:\n"
            "    f.write(json.dumps({'argv': sys.argv[1:], 'stdin': sys.stdin.read()}) + '\\n')\n"
            "payload, rc = q[min(n, len(q) - 1)]\n"
            "print(json.dumps(payload) if payload is not None else 'garbage')\n"
            "sys.exit(rc)\n"
        )
        self.bin.chmod(0o755)
        self.queue([])

    def queue(self, responses: list[tuple[dict[str, Any] | None, int]]) -> None:
        (self.dir / "queue.json").write_text(json.dumps(responses))

    @property
    def calls(self) -> list[dict[str, Any]]:
        path = self.dir / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def success(text: str = "OK", cost: float = 0.01, model: str = "claude-haiku-5-5") -> dict[str, Any]:
    return {
        "type": "result", "subtype": "success", "is_error": False, "result": text, "session_id": "s-1",
        "num_turns": 1, "duration_ms": 400, "total_cost_usd": cost,
        "usage": {"input_tokens": 2, "output_tokens": 4, "cache_creation_input_tokens": 100,
                  "cache_read_input_tokens": 600},
        "modelUsage": {model: {"inputTokens": 2, "outputTokens": 4, "cacheReadInputTokens": 600,
                               "cacheCreationInputTokens": 100, "costUSD": cost}},
    }


def error(result: str | None = None, subtype: str = "error_during_execution", status: int | None = None,
          errors: list[str] | None = None, cost: float = 0.0) -> dict[str, Any]:
    return {"type": "result", "subtype": subtype, "is_error": True, "result": result, "api_error_status": status,
            "errors": errors or [], "total_cost_usd": cost, "usage": {}, "modelUsage": {}}


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeClaude:
    fc = FakeClaude(tmp_path)
    monkeypatch.setenv("TRIPLEM_CLAUDE_BIN", str(fc.bin))
    return fc
