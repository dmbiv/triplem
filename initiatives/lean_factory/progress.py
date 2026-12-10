"""Per-target state: data/progress/<JSP>.yaml (one file per target, so concurrent writers rarely conflict).

States, in order:
  new -> screened -> statement_review -> approved -> proving -> proved -> published -> claimed
and the terminal side states lost (someone else's formal proof is recorded first) and dropped.

Fields: jsp, state, screen{}, statement{}, approval{}, rounds[], proof{}, claim{}, history[].
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from initiatives.lean_factory import sources

STATES = ("new", "screened", "statement_review", "approved", "proving", "proved", "published", "claimed",
          "lost", "dropped")


def path(jsp: str) -> Path:
    return sources.data_dir() / "progress" / f"{jsp}.yaml"


def load(jsp: str) -> dict[str, Any] | None:
    p = path(jsp)
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


def get(jsp: str) -> dict[str, Any]:
    return load(jsp) or {"jsp": jsp, "state": "new", "history": []}


def save(doc: dict[str, Any]) -> Path:
    p = path(doc["jsp"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8")
    return p


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def transition(doc: dict[str, Any], state: str, note: str = "") -> dict[str, Any]:
    if state not in STATES:
        raise ValueError(f"unknown state {state!r}")
    doc.setdefault("history", []).append({"at": now(), "from": doc.get("state", "new"), "to": state,
                                          **({"note": note} if note else {})})
    doc["state"] = state
    return doc


def all_docs() -> list[dict[str, Any]]:
    base = sources.data_dir() / "progress"
    if not base.exists():
        return []
    return [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(base.glob("JSP-*.yaml"))]
