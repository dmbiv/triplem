#!/usr/bin/env python3
"""Axiom audit of every completed proof in this repository (standard library only).

For each Proofs/<ID>/Proof.lean it checks that `Proofs.<ID>.solution` depends only on the standard axioms
propext, Classical.choice and Quot.sound (no sorryAx, no custom axioms, no native computation), and prints
the statement it proves. Run after `lake build`:

    python3 scripts/audit_all.py
"""

import re
import subprocess
import sys
from pathlib import Path

STANDARD = {"propext", "Classical.choice", "Quot.sound"}
ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    targets = sorted(p.parent.name for p in (ROOT / "Proofs").glob("*/Proof.lean"))
    if not targets:
        print("no proofs yet")
        return 0
    lines = [f"import Proofs.{t}.Proof" for t in targets] + [""]
    for t in targets:
        lines += [f"#print Proofs.{t}.statement", f"#print axioms Proofs.{t}.solution"]
    audit = ROOT / ".audit_all.lean"
    audit.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        out = subprocess.run(["lake", "env", "lean", audit.name], cwd=ROOT, capture_output=True, text=True)
    finally:
        audit.unlink(missing_ok=True)
    print(out.stdout + out.stderr)
    if out.returncode != 0:
        return 1
    failed = []
    for t in targets:
        decl = f"Proofs.{t}.solution"
        m = re.search(r"^'" + re.escape(decl) + r"' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])",
                      out.stdout, re.M)
        axioms = {a.strip() for a in (m.group(1) or "").split(",") if a.strip()} if m else None
        if axioms is None or axioms - STANDARD:
            failed.append((decl, axioms))
    for decl, axioms in failed:
        print(f"FAIL {decl}: {sorted(axioms) if axioms is not None else 'no axiom output'}")
    print(f"{len(targets) - len(failed)}/{len(targets)} proofs use only standard axioms")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
