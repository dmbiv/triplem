"""Settings and upstream checkouts for the Lean factory (shallow git clones of public repositories)."""

from __future__ import annotations

import os
import subprocess
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from core import config

PKG = Path(__file__).resolve().parent


@cache
def _settings_file() -> dict[str, Any]:
    return yaml.safe_load((PKG / "settings.yaml").read_text(encoding="utf-8")) or {}


def settings() -> dict[str, Any]:
    return _settings_file()


def data_dir() -> Path:
    """Committed factory state. TRIPLEM_ROOT redirects it (tests use a throwaway copy)."""
    return config.root() / "initiatives" / "lean_factory" / "data"


def cache_dir() -> Path:
    raw = os.environ.get("TRIPLEM_LEAN_CACHE") or settings().get("cache_dir", ".cache/lean_factory")
    p = Path(raw).expanduser()
    return p if p.is_absolute() else config.root() / p


def proofs_dir() -> Path:
    raw = os.environ.get("TRIPLEM_PROOFS_DIR") or settings()["proofs_repo"]["path"]
    return Path(raw).expanduser()


def git(*args: str, cwd: Path | None = None, timeout: float = 600, check: bool = True) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()[-800:]}")
    return proc.stdout.rstrip()  # rstrip: `git status --porcelain` lines start with a significant space


def checkout(name: str, *, refresh: bool = True) -> Path:
    """Shallow clone (or fast refresh) of an upstream repo listed in settings.yaml; returns its path."""
    spec = settings()["upstream"][name]
    path = cache_dir() / name
    if not (path / ".git").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "--quiet", "--depth", "1", "--branch", spec["ref"], spec["url"], str(path))
    elif refresh:
        git("fetch", "--quiet", "--depth", "1", "origin", spec["ref"], cwd=path)
        git("reset", "--quiet", "--hard", "FETCH_HEAD", cwd=path)
    return path


def head(path: Path) -> str:
    return git("rev-parse", "HEAD", cwd=path)
