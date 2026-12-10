"""Claim package for a published proof: outputs/lean_factory/<commit date>/<JSP>/.

Agents never submit. Danny opens the pull request on TheJustinSunPrize/awards from his own GitHub account
(the rules require the claimant's own account and original repository) and later the claim-award issue.
Every fact in the package comes from the catalog, the screening record, the statement review and the
verification logs; nothing is invented, and the Lean-author line says plainly that an AI pipeline wrote the
proof under Danny's operation.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from core import config
from initiatives.lean_factory import progress, project, sources, targets

AWARDS = "https://github.com/TheJustinSunPrize/awards"


def folder(jsp: str, doc: dict[str, Any]) -> Path:
    day = (doc.get("proof") or {}).get("committed_at", progress.now())[:10]
    return config.root() / "outputs" / "lean_factory" / day / jsp


def _origin(doc: dict[str, Any]) -> str:
    st = doc.get("statement") or {}
    if st.get("kind") == "formal_conjectures":
        names = ", ".join(f"`{t}`" for t in st.get("fc_theorems") or [])
        return (f"External reference, submitted for review (not, to my knowledge, a maintainer-approved statement): "
                f"google-deepmind/formal-conjectures, commit `{st.get('fc_rev')}`, theorem(s) {names}. "
                "`Statement.lean` defines `statement` as exactly the type of that theorem via `type_of%`, so it "
                "cannot differ from the upstream statement.")
    return ("Proposed statement requiring review (drafted for this submission; see the correspondence notes "
            "below).")


def pr_body(jsp: str, row: dict[str, Any], doc: dict[str, Any]) -> str:
    proof, scr, st = doc.get("proof") or {}, doc.get("screen") or {}, doc.get("statement") or {}
    ver = doc.get("verification") or {}
    remote = sources.settings()["proofs_repo"].get("remote") or "REPLACE_WITH_PUBLIC_REPO_URL"
    sha, branch = proof.get("commit", "REPLACE"), proof.get("branch", "main")
    rel = project.rel_dir(jsp)
    blob = f"{remote.rstrip('/')}/blob/{sha}"
    erdos_n = scr.get("erdos_confirmed")
    source = (f"https://www.erdosproblems.com/{erdos_n} (Erdős Problem #{erdos_n})" if isinstance(erdos_n, int)
              else row.get("catalog_url", ""))
    review = st.get("review") or {}
    prover_role = config.role("lean_prover")
    statement_role = config.role("lean_statement")
    audit_targets = (ver.get("maintainers_audit") or {}).get("targets") or []
    axioms = audit_targets[0].get("axioms") if audit_targets else proof.get("axioms")
    tool = ver.get("audit_tool") or {}
    toolchain = sources.settings()["proofs_repo"]["toolchain"]
    pubs = "\n".join(f"  - {p}" for p in row.get("publications") or [])
    return f"""## Submission type

- [ ] Mathematical solver information
- [x] Lean proof or formalization author information

## Problem

- Problem ID(s): {jsp}
- Original problem source and exact location (page, section or problem number): {source}
- Current entry and proposed change: The entry records "Lean proof: No". Proposed: record the complete Lean proof below (see CATALOG_EDIT.md for the exact field text).
- Related issue, if any: none
- For solver/publication updates: not applicable (Lean-only submission; the solution is already recorded in the catalog).

## Formal statement

- Complete mathematical solution (provided earlier or in this PR): already recorded in the catalog entry ({row.get('catalog_url', '')}). {scr.get('solution_source', '')}
  Catalog publication details:
{pubs}
- Mathematical review reference or current review status: the catalog marks the problem Solved{('; proof contributors: ' + row['solvers']) if row.get('solvers') else ''}.
- Formal statement location, pinned to a full commit SHA: {blob}/{rel}/Statement.lean
- Fully qualified target theorem name: `{project.target_decl(jsp)}` (its type is `{project.statement_decl(jsp)}`)
- Statement origin (maintainer-approved reference and version, or proposed statement requiring review): {_origin(doc)}
- Correspondence to the original problem: {review.get('plain_english', 'REPLACE_WITH_EXPLANATION').strip()}

## Proof submission

```json
[
  {{
    "repository": "{remote}",
    "branch": "{branch}",
    "commit": "{sha}"
  }}
]
```

- Proof file at the selected commit and fully qualified theorem name: `{rel}/Proof.lean`, `{project.target_decl(jsp)}` ({blob}/{rel}/Proof.lean)
- How the proof establishes the formal statement above, including any separate verification entry: `theorem solution : statement` is proved directly; `statement` is the formal statement above.

## Reproduction

- Exact Lean version and `lean-toolchain` path: `{toolchain}`, `lean-toolchain` at the repository root
- Pinned dependencies (including mathlib, if used) and manifest path: formal-conjectures `{sources.settings()['proofs_repo']['formal_conjectures_rev']}` (which pins Mathlib), all revisions in `lake-manifest.json` at the repository root
- Build instructions pinned to the selected commit: {blob}/README.md
- Commands for setup, clean build and checking each target theorem:
  ```
  git clone {remote} && cd {remote.rstrip('/').split('/')[-1]} && git checkout {sha}
  lake exe cache get
  lake build +{project.proof_module(jsp)}
  ```
- Axiom audit command and output for each target: `#print axioms {project.target_decl(jsp)}` gives `'{project.target_decl(jsp)}' depends on axioms: [{', '.join(axioms or [])}]`

## Pre-submission Lean verification (optional)

- Method/tool and version, if available: `skills/lean-verify/scripts/audit.py` from {tool.get('repo', AWARDS)} at commit `{tool.get('commit', 'n/a')}`, on a fresh clone; explicit module build first.
- Checked repository and full commit SHA; identify any difference from the submitted version: {remote} at `{sha}` (the submitted version).
- Verification date, actual conclusion and limitations: {ver.get('at', 'n/a')}; mechanical status `{(ver.get('maintainers_audit') or {}).get('mechanical_status', 'n/a')}`. Mechanical check only; the semantic correspondence is argued above.
- Summary of statement correspondence, coverage, Lean checks and trust dependencies: standard axioms only; no `sorry`, custom axioms, native computation or `implemented_by`.
- Report in this PR or external report/log/evidence links, if available: available on request.

## Attribution

- Mathematical solver(s) and contribution, if applicable: {row.get('solvers') or 'as recorded in the catalog entry'} (not claimed by this submission).
- Lean formalization author(s) and contribution, if applicable: REPLACE_WITH_YOUR_NAME. I built and operate the automated pipeline that produced this formalization: the proof was generated by Claude Code (Anthropic; model {prover_role.model}, effort {prover_role.effort}{'; statement drafted with ' + statement_role.model if st.get('kind') == 'drafted' else ''}) running in my pipeline, and checked by the Lean kernel. No other person contributed.
- Independent verifier(s), if any: none
- Public authorship evidence: {remote} is owned by the submitting account and the commit above is the proof's only source. (If it is an organization repository, add evidence linking your account to that commit.)

## Submission checklist

- [ ] I changed only the relevant catalog's solver attribution, Lean proof information or supporting sources and supplied the applicable evidence.
- [ ] The submitted result fully solves the original problem. Any submitted Lean proof is complete at the specified commit, with no `sorry`, `admit` or added unproved assumptions replacing proof steps.
- [ ] For Lean: I have linked the complete mathematical solution and its proof or publication evidence provided earlier, or supplied them in this PR, and identified the mathematical solver and Lean formalization author separately.
- [ ] For Lean: I am claiming my own contribution in the original personal or organization repository, with verifiable contribution evidence for an organization repository; the selected commit is in the named branch, and I supplied statement correspondence, reproduction commands and axiom audit results.
- [ ] This PR contains no Lean source files, archives, binaries, vendored dependencies or private identity/contact/payment information.
"""


def catalog_edit(jsp: str, row: dict[str, Any], doc: dict[str, Any]) -> str:
    proof = doc.get("proof") or {}
    remote = sources.settings()["proofs_repo"].get("remote") or "REPLACE_WITH_PUBLIC_REPO_URL"
    url = f"{remote.rstrip('/')}/blob/{proof.get('commit', 'REPLACE')}/{project.rel_dir(jsp)}/Proof.lean"
    file = (row.get("catalog_url") or "").split("/problems/")[-1].split("#")[0]
    return f"""# Catalog edit for {jsp}

File: `problems/{file}`, record `{jsp}`. Replace the row

```
| Lean proof | No |
```

with

```
| Lean proof | Yes — [Lean source]({url})<br>Formalization contributors: REPLACE_WITH_YOUR_NAME. |
```

Leave every other field alone (the maintainers update the index and eligibility columns).
"""


def submit_md(jsp: str, row: dict[str, Any], doc: dict[str, Any]) -> str:
    proof, ver = doc.get("proof") or {}, doc.get("verification") or {}
    gh = (proof.get("github_push") or {}).get("timestamp")
    swh = proof.get("software_heritage") or {}
    approval = doc.get("approval") or {}
    review = (doc.get("statement") or {}).get("review") or {}
    ready = bool(proof.get("pushed_at") and ver.get("passed"))
    file = (row.get("catalog_url") or "").split("/problems/")[-1].split("#")[0]
    return f"""# SUBMIT: Justin Sun Prize Lean claim, {jsp}

{'READY.' if ready else 'NOT READY: ' + ('proof not pushed to a public repo yet' if not proof.get('pushed_at') else 'independent verification did not pass (see Checks)') + '. Do not submit.'}
{'' if gh or not ready else chr(10) + 'Warning: GitHub push record missing. Before submitting, run `python -m initiatives.lean_factory.run claim ' + jsp + '` again (it re-reads the record) or note the push time from the repository activity page.' + chr(10)}
- **What:** a pull request to the prize's awards repository that records this Lean proof. Body: `PR_BODY.md`.
  Catalog change: `CATALOG_EDIT.md`. Problem: {row.get('title', '')} ({row.get('catalog_url', '')}).
- **Where:** {AWARDS} (fork it, edit `problems/{file}`, open the PR from your fork).
- **When:** no deadline. Priority is the proof commit `{proof.get('commit', '?')}` (pushed {proof.get('pushed_at', 'not yet')};
  GitHub push record {gh or 'missing'}), not the PR date, but other formalizers are active: submit this week.
  Review takes at least 14 days of public notice after the PR merges.

## Steps (all yours: they need your GitHub account)

1. Open {AWARDS}/pulls?q={jsp} and check that no open, merged or closed PR already records a Lean proof for {jsp}.
   If one does, stop and tell the dispatcher (the claim may be lost).
2. Fork {AWARDS}. In your fork edit `problems/{file}` exactly as `CATALOG_EDIT.md` says, with your name.
3. Open a pull request. Paste `PR_BODY.md` as the description and replace `REPLACE_WITH_YOUR_NAME` with your name
   as you want it credited (same name as in the catalog edit). Read the "Correspondence" and "Attribution"
   paragraphs: they must be true as written. Tick each checklist box yourself, only if it is true.
4. Watch the PR (GitHub notifications on). Answer reviewer questions; if they ask for a statement change, put it
   in a Your Move note and the factory will redo it.
5. After the PR is merged: open a claim-award issue ({AWARDS}/issues/new?template=claim-award.yml), title
   `[Award claim] {jsp}`, choose "Lean formalization", link the catalog entry and the merged PR.
6. Identity and payment go by email only, from/to @hejustinsun.com addresses
   (thejustinsunprize@hejustinsun.com). Never post wallet or identity details on GitHub. The team never asks for
   private keys or seed phrases.

## Checks passed

- Local: `{project.target_decl(jsp)}` builds; `#print axioms`: {', '.join(proof.get('axioms') or [])}.
- Fresh-clone build + the maintainers' own audit script: {'passed' if ver.get('passed') else 'NOT passed'}
  (status `{(ver.get('maintainers_audit') or {}).get('mechanical_status')}`, audit tool commit
  `{(ver.get('audit_tool') or {}).get('commit')}`). Logs: `audit/`.
- Statement fidelity: adversarial verifier verdict `{review.get('verdict')}`; your approval {approval.get('at', 'missing')}
  ({approval.get('via', '')}) of statement sha256 `{approval.get('sha256', '')}`.
- Priority evidence: commit {proof.get('commit', '?')}; GitHub push record {gh or 'missing'};
  Software Heritage save request {swh.get('save_request_date') or swh.get('error') or 'not made'}.

## Disclosures

The proof was generated by an AI pipeline (Claude Code; model and effort are stated in `PR_BODY.md`) that you
built and operate, and checked by the Lean kernel. The PR says so. The mathematical solution belongs to the
authors in the catalog; this claim is for the Lean formalization only.
"""


def build(jsp: str) -> Path:
    doc = progress.get(jsp)
    proof = doc.get("proof") or {}
    remote = sources.settings()["proofs_repo"].get("remote")
    if proof.get("pushed_at") and remote and not (proof.get("github_push") or {}).get("timestamp"):
        from initiatives.lean_factory import timestamp

        if timestamp.owner_repo(remote):  # re-read GitHub's push record (it can lag the push)
            proof["github_push"] = timestamp.github_push_record(remote, proof.get("branch", "main"), proof["commit"],
                                                                attempts=1)
            progress.save(doc)
    row = targets.get(jsp) or {"jsp": jsp}
    out = folder(jsp, doc)
    out.mkdir(parents=True, exist_ok=True)
    (out / "PR_BODY.md").write_text(pr_body(jsp, row, doc), encoding="utf-8")
    (out / "CATALOG_EDIT.md").write_text(catalog_edit(jsp, row, doc), encoding="utf-8")
    (out / "SUBMIT.md").write_text(submit_md(jsp, row, doc), encoding="utf-8")
    vdir = project.work_dir(jsp) / "verify"
    if vdir.exists():
        dst = out / "audit"
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(vdir, dst)
    doc["claim"] = {"folder": str(out.relative_to(config.root())), "built_at": progress.now(),
                    "ready": bool((doc.get("proof") or {}).get("pushed_at") and (doc.get("verification") or {})
                                  .get("passed"))}
    progress.save(doc)
    (out / "claim.json").write_text(json.dumps(doc["claim"], indent=2), encoding="utf-8")
    return out
