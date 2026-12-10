"""The proofs repository and per-target Lean files.

Layout of a target in the public proofs repo (library `Proofs`):

  Proofs/JSP000123/Statement.lean   LOCKED once Danny approves it: `def statement : Prop := ...`
  Proofs/JSP000123/Proof.lean       `theorem solution : statement := ...` (the prover edits this)
  Proofs/JSP000123/*.lean           helper lemmas the prover adds (optional)

Work in progress never goes to the public repo. It lives in the private triplem repo under
initiatives/lean_factory/work/<JSP>/ and is copied into the proofs checkout for each prover round and back
afterwards. Only a finished, audited proof is committed to the proofs repo (and pushed: see timestamp.py).
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

from initiatives.lean_factory import sources
from initiatives.lean_factory.sources import git

TEMPLATE = sources.PKG / "proofs_template"
WORK_FILES = ("*.lean", "NOTES.md")


def slug(jsp: str) -> str:
    return jsp.replace("-", "")


def library() -> str:
    return sources.settings()["proofs_repo"].get("library", "Proofs")


def rel_dir(jsp: str) -> str:
    return f"{library()}/{slug(jsp)}"


def statement_module(jsp: str) -> str:
    return f"{library()}.{slug(jsp)}.Statement"


def proof_module(jsp: str) -> str:
    return f"{library()}.{slug(jsp)}.Proof"


def target_decl(jsp: str) -> str:
    return f"{library()}.{slug(jsp)}.solution"


def statement_decl(jsp: str) -> str:
    return f"{library()}.{slug(jsp)}.statement"


def work_dir(jsp: str) -> Path:
    return sources.data_dir().parent / "work" / jsp


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------------------------------ statements


def fc_statement(jsp: str, fc_module: str, theorems: list[str], fc_rev: str, title: str) -> str:
    """Statement file that reuses formal-conjectures statements verbatim: `type_of% @T` is exactly the type of
    the upstream theorem T at the pinned commit, so the statement cannot drift from it. Several main theorems
    (parts of one problem) become a conjunction."""
    ns = f"{library()}.{slug(jsp)}"
    body = " ∧\n    ".join(f"(type_of% @{t})" for t in theorems)
    names = ", ".join(f"`{t}`" for t in theorems)
    return f"""import {fc_module}

/-!
# {jsp}: {title}

Statement source: formal-conjectures (https://github.com/google-deepmind/formal-conjectures) at commit
`{fc_rev}`, theorem(s) {names}, used verbatim through `type_of%`.
-/

namespace {ns}

/-- The statement proved in `Proof.lean`: exactly the type of {names} at the pinned commit. -/
def statement : Prop :=
    {body}

end {ns}
"""


def proof_stub(jsp: str) -> str:
    ns = f"{library()}.{slug(jsp)}"
    return f"""import {statement_module(jsp)}

namespace {ns}

theorem solution : statement := by
  sorry

end {ns}
"""


def write_work_statement(jsp: str, statement_text: str) -> str:
    """Put a (new or redrafted) statement and a proof stub in the work dir. Returns the statement's sha256."""
    d = work_dir(jsp)
    d.mkdir(parents=True, exist_ok=True)
    (d / "Statement.lean").write_text(statement_text, encoding="utf-8")
    if not (d / "Proof.lean").exists():
        (d / "Proof.lean").write_text(proof_stub(jsp), encoding="utf-8")
    return sha256(d / "Statement.lean")


def fc_theorem_source(fc_dir: Path, rel_path: str, name: str) -> str:
    """The upstream theorem's docstring + statement text (for Danny's fidelity packet)."""
    text = (Path(fc_dir) / rel_path).read_text(encoding="utf-8")
    short = name
    while short:  # declarations are written relative to their namespace
        start = text.find(f"theorem {short} ")
        if start < 0:
            start = text.find(f"theorem {short}\n")
        if start >= 0 or "." not in short:
            break
        short = short.split(".", 1)[1]
    if start < 0:
        return ""
    doc_start = text.rfind("/--", 0, start)
    prev_decl = max(text.rfind("\ntheorem ", 0, start), text.rfind("\ndef ", 0, start))
    head = doc_start if doc_start > prev_decl else start
    end = text.find(":= by", start)
    return text[head:end if end > 0 else start + 2000].strip()


# ---------------------------------------------------------------------------------- proofs checkout


def proofs_root() -> Path:
    return sources.proofs_dir()


def init_repo(path: Path, remote: str | None = None) -> Path:
    """Create a proofs checkout from the template (box setup). Fetching Mathlib is left to `lake exe cache get`."""
    path = Path(path).expanduser()
    if (path / ".git").exists():
        return path
    shutil.copytree(TEMPLATE, path, dirs_exist_ok=True)
    git("init", "--quiet", "-b", sources.settings()["proofs_repo"].get("branch", "main"), cwd=path)
    if remote:
        git("remote", "add", "origin", remote, cwd=path)
    return path


def materialize(jsp: str, root: Path, approved_sha: str | None) -> Path:
    """Copy the work dir into the proofs checkout. Refuses if the statement is not the approved one."""
    src = work_dir(jsp)
    stmt = src / "Statement.lean"
    if not stmt.exists():
        raise FileNotFoundError(f"{jsp}: no statement in {src}")
    if approved_sha is not None and sha256(stmt) != approved_sha:
        raise PermissionError(f"{jsp}: work/Statement.lean differs from the approved statement")
    dst = root / rel_dir(jsp)
    dst.mkdir(parents=True, exist_ok=True)
    for pattern in WORK_FILES:
        for f in src.glob(pattern):
            shutil.copy2(f, dst / f.name)
    return dst


def changed_paths(root: Path) -> list[str]:
    out = git("status", "--porcelain", "--untracked-files=all", cwd=root)
    paths = []
    for line in out.splitlines():
        p = line[3:].split(" -> ")[-1].strip('"')
        if not p.startswith(".lake/") and not p.startswith(".axiom_audit_"):
            paths.append(p)
    return paths


def out_of_scope(root: Path, jsp: str) -> list[str]:
    prefix = rel_dir(jsp) + "/"
    return [p for p in changed_paths(root) if not p.startswith(prefix)]


def revert(root: Path, paths: list[str]) -> None:
    tracked = set(git("ls-files", cwd=root).splitlines())
    for p in paths:
        if p in tracked:
            git("checkout", "--", p, cwd=root)
        else:
            target = root / p
            if target.is_file():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)


def collect(jsp: str, root: Path, approved_sha: str | None) -> dict[str, Any]:
    """After a prover round: undo edits outside the target dir and to the locked statement, then copy the
    target dir back to the work dir. Returns what was undone."""
    report: dict[str, Any] = {"reverted": [], "statement_restored": False}
    stray = out_of_scope(root, jsp)
    if stray:
        revert(root, stray)
        report["reverted"] = stray
    tdir = root / rel_dir(jsp)
    wdir = work_dir(jsp)
    stmt = tdir / "Statement.lean"
    if approved_sha is not None and (not stmt.exists() or sha256(stmt) != approved_sha):
        shutil.copy2(wdir / "Statement.lean", stmt)
        report["statement_restored"] = True
    wdir.mkdir(parents=True, exist_ok=True)
    for pattern in WORK_FILES:
        for f in tdir.glob(pattern):
            if f.name != "Statement.lean":
                shutil.copy2(f, wdir / f.name)
    return report


def root_imports(root: Path) -> list[str]:
    root_file = root / f"{library()}.lean"
    if not root_file.exists():
        return []
    return [ln.split()[1] for ln in root_file.read_text(encoding="utf-8").splitlines() if ln.startswith("import ")]


def add_root_import(root: Path, module: str) -> None:
    mods = sorted(set(root_imports(root)) | {module})
    header = "-- Every completed proof in this repository. `lake build` checks them all.\n"
    (root / f"{library()}.lean").write_text(header + "".join(f"import {m}\n" for m in mods), encoding="utf-8")


def commit_proof(root: Path, jsp: str, message: str) -> str:
    """Commit one finished target (its dir + the root import file). Returns the full commit SHA."""
    add_root_import(root, proof_module(jsp))
    lean_files = sorted(str(f.relative_to(root)) for f in (root / rel_dir(jsp)).glob("*.lean"))
    git("add", "--", *lean_files, f"{library()}.lean", cwd=root)  # NOTES.md stays private
    git("commit", "--quiet", "-m", message, cwd=root)
    return git("rev-parse", "HEAD", cwd=root)
