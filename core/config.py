"""Read-only access to hub/ files and repo paths.

Agents never write hub/config.yaml (Danny's control panel). Paths can be redirected with environment
variables, which the tests and the fake-budget-breach demo use:

  TRIPLEM_ROOT      repo root (default: the checkout this file lives in)
  TRIPLEM_RUNS_DIR  where run records go (default: <root>/runs)
  TRIPLEM_LEDGER    SQLite ledger path (default: <root>/ledger/ledger.sqlite)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

TZ = ZoneInfo("America/New_York")

# Registry statuses under which no job may run (the kill switch).
STOPPED_STATUSES = {"paused", "killed", "done"}


def root() -> Path:
    return Path(os.environ.get("TRIPLEM_ROOT") or Path(__file__).resolve().parents[1])


def runs_dir() -> Path:
    return Path(os.environ.get("TRIPLEM_RUNS_DIR") or root() / "runs")


def ledger_path() -> Path:
    return Path(os.environ.get("TRIPLEM_LEDGER") or root() / "ledger" / "ledger.sqlite")


def load_env() -> None:
    """Load <root>/.env (gitignored) into os.environ without overriding variables already set.
    CLIs call this; GitHub Actions passes secrets as environment variables instead."""
    path = root() / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.removeprefix("export ").strip(), value.strip().strip("'\"")
        if key and value and key not in os.environ:
            os.environ[key] = value


def _load(name: str) -> dict[str, Any]:
    with open(root() / "hub" / name, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def config() -> dict[str, Any]:
    return _load("config.yaml")


def registry() -> dict[str, Any]:
    return _load("registry.yaml")


def notion() -> dict[str, Any]:
    return _load("notion.yaml")


@dataclass(frozen=True)
class RoleSpec:
    role: str
    model: str
    effort: str


def role(name: str, cfg: dict[str, Any] | None = None) -> RoleSpec:
    cfg = cfg or config()
    spec = (cfg.get("models") or {}).get(name)
    if not spec:
        raise KeyError(f"role {name!r} is not defined under models: in hub/config.yaml")
    return RoleSpec(role=name, model=spec["model"], effort=spec["effort"])


def initiatives(reg: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    reg = reg or registry()
    return {item["id"]: item for item in reg.get("initiatives") or []}


def initiative_status(initiative: str, reg: dict[str, Any] | None = None) -> str | None:
    """Registry status, or None for keys that are not initiatives (e.g. 'dispatcher', 'other')."""
    item = initiatives(reg).get(initiative)
    return item.get("status") if item else None
