"""Independent verification of a published proof, the way the prize maintainers do it.

Fresh checkout of the proofs repo at the exact commit (from the public remote when pushed), explicit
module build, then the maintainers' own audit tool (TheJustinSunPrize/awards skills/lean-verify/scripts/audit.py,
from the awards checkout, commit recorded) on a target manifest in their schema. Results and logs go to
data/progress (summary) and to the claim folder (claim.py copies them).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from core import runs
from initiatives.lean_factory import lean, progress, project, sources
from initiatives.lean_factory.sources import git


def manifest(jsp: str, root: Path, repository: str, commit: str, toolchain: str, source_url: str) -> dict[str, Any]:
    pid = jsp.lower()
    return {
        "schema_version": 1,
        "project": {"root": str(root), "repository": repository, "commit": commit, "toolchain": toolchain},
        "problems": [{"id": pid, "source": source_url,
                      "requirements": [{"id": "main", "description": f"{jsp}: the complete original problem",
                                        "targets": ["main"], "coverage": "pending"}]}],
        "targets": [{"id": "main", "problem": pid, "role": "theorem", "module": project.proof_module(jsp),
                     "source": f"{project.rel_dir(jsp)}/Proof.lean", "declaration": project.target_decl(jsp)}],
    }


def toolchain_lake(project_dir: Path) -> str:
    """Absolute path of the pinned toolchain's lake (the maintainers' script requires one)."""
    out = subprocess.run(["elan", "which", "lake"], cwd=project_dir, capture_output=True, text=True)
    path = out.stdout.strip()
    return path if out.returncode == 0 and path else lean.lake_bin()


def run(jsp: str, root: Path | None = None) -> dict[str, Any]:
    root = root or project.proofs_root()
    doc = progress.get(jsp)
    proof = doc.get("proof") or {}
    sha = proof.get("commit")
    if not sha:
        raise ValueError(f"{jsp}: nothing published to verify")
    remote = sources.settings()["proofs_repo"].get("remote")
    origin = remote if proof.get("pushed_at") and remote else str(root)
    work = Path(tempfile.mkdtemp(prefix=f"verify-{jsp}-"))
    checkout = work / "proofs"
    out_dir = sources.data_dir().parent / "work" / jsp / "verify"
    result: dict[str, Any] = {"at": progress.now(), "commit": sha, "origin": origin}
    with runs.run("lean_factory", f"verify:{jsp}") as r:
        git("clone", "--quiet", origin, str(checkout), timeout=900)
        git("checkout", "--quiet", sha, cwd=checkout)
        # Reuse the pinned dependency checkouts (hard links) instead of re-cloning Mathlib; Lake re-checks the
        # manifest revisions and refetches anything that differs. Our own package is built from scratch.
        pk = root / ".lake" / "packages"
        if pk.exists():
            (checkout / ".lake").mkdir(exist_ok=True)
            subprocess.run(["cp", "-al", str(pk), str(checkout / ".lake" / "packages")], check=True)
        build = lean.build_module(checkout, project.proof_module(jsp),
                                  timeout=sources.settings()["prover"]["build_timeout_s"])
        result["clean_build"] = {"ok": build.ok, "seconds": build.seconds, "errors": build.errors[:10]}
        awards = sources.checkout("awards", refresh=False)
        script = awards / sources.settings()["verify"]["awards_audit_script"]
        result["audit_tool"] = {"repo": sources.settings()["upstream"]["awards"]["url"],
                                "commit": sources.head(awards), "path": str(script.relative_to(awards))}
        toolchain = (checkout / "lean-toolchain").read_text(encoding="utf-8").strip()
        row_url = f"https://github.com/TheJustinSunPrize/awards/blob/main/problems/README.md#{jsp}"
        man = manifest(jsp, checkout, remote or "local", sha, toolchain, row_url)
        man_path = work / "targets.json"
        man_path.write_text(json.dumps(man, indent=2), encoding="utf-8")
        audit_out = work / "audit"
        proc = subprocess.run(["python3", str(script), "run", str(man_path), "--out", str(audit_out),
                               "--lake", toolchain_lake(checkout), "--timeout", "1800"],
                              capture_output=True, text=True)
        rj = audit_out / "result.json"
        audit = json.loads(rj.read_text(encoding="utf-8")) if rj.exists() else {}
        result["maintainers_audit"] = {"exit_code": proc.returncode,
                                       "mechanical_status": audit.get("mechanical_status"),
                                       "targets": [{k: t.get(k) for k in ("id", "declaration", "status", "axioms")}
                                                   for t in audit.get("targets", [])],
                                       "stderr": proc.stderr[-500:]}
        result["passed"] = bool(build.ok and proc.returncode == 0
                                and audit.get("mechanical_status") == "standard_axioms_only")
        if out_dir.exists():
            shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True)
        shutil.copy2(man_path, out_dir / "targets.json")
        if audit_out.exists():
            for f in audit_out.iterdir():
                if f.is_file() and f.stat().st_size < 2_000_000:
                    shutil.copy2(f, out_dir / f.name)
        (out_dir / "targets.json").write_text(
            (out_dir / "targets.json").read_text().replace(str(checkout), "<fresh checkout of the proofs repo>"))
        doc = progress.get(jsp)
        doc["verification"] = result
        progress.save(doc)
        shutil.rmtree(work, ignore_errors=True)
        if not result["passed"]:
            status = result["maintainers_audit"]["mechanical_status"]
            r.set("Failed", f"{jsp}: independent verification FAILED: {status}; build ok={build.ok}")
        else:
            r.summary = f"{jsp}: fresh-checkout build + maintainers' audit.py: standard axioms only"
    return result
