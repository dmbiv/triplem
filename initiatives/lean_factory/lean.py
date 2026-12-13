"""Lean checks, LLM-free: build a module, compile a file, audit axioms, scan source for trust escapes.

The axiom audit mirrors the maintainers' skills/lean-verify/scripts/audit.py (same `#print axioms` parsing and
the same three standard axioms), so a proof that passes here passes their mechanical check. Their script is
also run for real before any claim (verify.py).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
_DIAG = re.compile(r"^(?P<file>[^\n:]+\.lean):(?P<line>\d+):(?P<col>\d+): (?P<sev>error|warning|info): (?P<msg>.*)$",
                   re.M)

# Constructs that can make a "proof" not a proof, or that need trust review. Mirrors the trust list in the
# maintainers' lean-verify skill. Hits are not automatic failures (the axiom audit is the real test) but a
# proof with any of them is never auto-published.
SUSPICIOUS = {
    "sorry": r"\bsorry\b",
    "admit": r"\badmit\b",
    "axiom_decl": r"^\s*(?:private\s+|protected\s+)?axiom\s",
    "opaque_decl": r"^\s*(?:private\s+)?opaque\s",
    "native_decide": r"\bnative_decide\b|decide\s*\+\s*native|\bdecide!",
    "implemented_by": r"implemented_by|@\[\s*extern",
    "skip_kernel": r"debug\.skipKernelTC|Kernel\.(?:enableDiag|unsafe)",
    "unsafe": r"\bunsafe\b",
    "env_meta": r"^\s*(?:elab|macro|syntax|initialize|builtin_initialize|run_cmd|run_meta|run_elab)\b|"
                r"addDecl|modifyEnv|setEnv",
}


@dataclass
class Result:
    ok: bool
    returncode: int
    output: str
    seconds: float = 0.0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def sorry_warnings(self) -> list[str]:
        return [w for w in self.warnings if "sorry" in w]


def lake_bin() -> str:
    found = os.environ.get("TRIPLEM_LAKE") or shutil.which("lake") or str(Path.home() / ".elan" / "bin" / "lake")
    return found


def run_lake(args: list[str], cwd: Path, timeout: float = 1800) -> Result:
    import time

    env = dict(os.environ)
    env.pop("LEAN_PATH", None)
    env.pop("LEAN_SRC_PATH", None)
    started = time.monotonic()
    try:
        proc = subprocess.run([lake_bin(), *args], cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
        out, rc = (proc.stdout or "") + (proc.stderr or ""), proc.returncode
    except subprocess.TimeoutExpired as exc:
        out = f"{exc.stdout or ''}{exc.stderr or ''}\nTIMEOUT after {timeout:.0f}s"
        rc = -9
    except FileNotFoundError:
        return Result(False, 127, f"lake not found ({lake_bin()}); install elan and the pinned toolchain")
    res = Result(ok=rc == 0, returncode=rc, output=out, seconds=round(time.monotonic() - started, 1))
    for m in _DIAG.finditer(out):
        line = f"{m['file']}:{m['line']}:{m['col']}: {m['msg']}"
        if m["sev"] == "error":
            res.errors.append(line)
        elif m["sev"] == "warning":
            res.warnings.append(line)
    if rc != 0 and not res.errors:
        res.errors.append(out.strip()[-2000:])
    return res


def build_module(project: Path, module: str, timeout: float = 1800) -> Result:
    """`lake build +Module` (explicit module target, as the maintainers' audit does)."""
    return run_lake(["build", f"+{module}"], project, timeout)


def check_file(project: Path, rel_path: str, timeout: float = 1800) -> Result:
    return run_lake(["env", "lean", rel_path], project, timeout)


def parse_axioms(output: str, declaration: str) -> list[str] | None:
    """Same format as the maintainers' parser. None if the output has no (or several) axiom lines."""
    pattern = (r"^'" + re.escape(declaration) +
               r"' (?:does not depend on any axioms|depends on axioms:\s*\[([^\]]*)\])\s*$")
    matches = list(re.finditer(pattern, output, re.M))
    if len(matches) != 1:
        return None
    body = matches[0].group(1)
    return [a.strip() for a in body.split(",")] if body and body.strip() else []


@dataclass
class Audit:
    declaration: str
    ok: bool                      # compiled, axioms parsed, standard axioms only
    status: str                   # standard_axioms_only | proof_gap | trust_review_required | incomplete
    axioms: list[str] | None
    statement: str                # `#check` output (the type as Lean prints it)
    output: str


def audit(project: Path, module: str, declaration: str, timeout: float = 1800) -> Audit:
    src = (f"import {module}\n\nset_option pp.universes false in\n#check @{declaration}\n"
           f"set_option pp.universes false in\n#print axioms {declaration}\n")
    with tempfile.NamedTemporaryFile("w", suffix=".lean", dir=project, prefix=".axiom_audit_",
                                     delete=False, encoding="utf-8") as fh:
        fh.write(src)
        path = Path(fh.name)
    try:
        res = check_file(project, path.name, timeout)
    finally:
        path.unlink(missing_ok=True)
    axioms = parse_axioms(res.output, declaration) if res.ok else None
    if axioms is None:
        status = "incomplete"
    elif "sorryAx" in axioms:
        status = "proof_gap"
    elif set(axioms) - STANDARD_AXIOMS:
        status = "trust_review_required"
    else:
        status = "standard_axioms_only"
    check = res.output.split(f"'{declaration}'")[0].strip() if res.ok else ""
    return Audit(declaration, status == "standard_axioms_only", status, axioms, check, res.output)


def scan(text: str) -> list[str]:
    """Names of SUSPICIOUS constructs present in Lean source (comments stripped first)."""
    text = re.sub(r"/-.*?-/", " ", text, flags=re.S)
    text = re.sub(r"--[^\n]*", " ", text)
    return [name for name, pat in SUSPICIOUS.items() if re.search(pat, text, re.M)]


def scan_dir(path: Path) -> dict[str, list[str]]:
    hits = {}
    for f in sorted(Path(path).rglob("*.lean")):
        found = scan(f.read_text(encoding="utf-8"))
        if found:
            hits[str(f)] = found
    return hits
