"""Publish a finished proof and anchor its priority.

The prize compares formalizations by "the earliest selected commit", but says git commit dates alone are
not evidence (anyone can set them) and asks for independently checkable public history. So right after a
proof passes, this module:
  1. commits it to the proofs repo and pushes it to the public remote;
  2. records GitHub's own push record for that commit (repository activity API: server-side timestamp);
  3. asks Software Heritage to archive the repository (an independent archive with its own visit date);
and keeps all three in data/progress/<JSP>.yaml for the claim. Then it runs verification and builds the claim
package. Publishing never waits on 2-3 or on verification: the push is what matters.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from core import notify, runs
from initiatives.lean_factory import progress, project, prover, sources
from initiatives.lean_factory.sources import git

UA = "lean-proofs-publisher/1.0"


def _http(method: str, url: str, token: str | None = None, timeout: float = 30) -> Any:
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "application/json"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed https hosts)
        return json.loads(resp.read().decode("utf-8") or "null")


def owner_repo(remote: str) -> tuple[str, str] | None:
    m = re.search(r"github\.com[/:]([^/]+)/([^/.]+?)(?:\.git)?/?$", remote or "")
    return (m.group(1), m.group(2)) if m else None


def github_push_record(remote: str, branch: str, sha: str, attempts: int = 5) -> dict[str, Any] | None:
    """GitHub's server-side record of the push that made `sha` the branch head (None if not found)."""
    pair = owner_repo(remote)
    if not pair:
        return None
    url = (f"https://api.github.com/repos/{pair[0]}/{pair[1]}/activity?"
           + urllib.parse.urlencode({"ref": f"refs/heads/{branch}", "per_page": 30}))
    for i in range(attempts):
        try:
            for item in _http("GET", url, os.environ.get("GITHUB_TOKEN")) or []:
                if item.get("after") == sha:
                    return {"timestamp": item.get("timestamp"), "activity_type": item.get("activity_type"),
                            "actor": (item.get("actor") or {}).get("login"), "api": url}
        except Exception as exc:  # noqa: BLE001 (best effort; recorded)
            last = str(exc)
        time.sleep(5 * (i + 1))
    return {"error": f"push not found in activity API ({locals().get('last', 'no match')})", "api": url}


def software_heritage_save(remote: str) -> dict[str, Any]:
    url = ("https://archive.softwareheritage.org/api/1/origin/save/git/url/"
           + urllib.parse.quote(remote.rstrip("/"), safe=":/") + "/")
    try:
        r = _http("POST", url)
        keep = ("id", "request_url", "save_request_date", "save_request_status", "save_task_status")
        return {k: r.get(k) for k in keep if isinstance(r, dict)}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:300]}


def commit_message(jsp: str, doc: dict[str, Any], axioms: list[str] | None = None) -> str:
    st = doc.get("statement") or {}
    origin = (f"formal-conjectures {', '.join(st.get('fc_theorems') or [])} at {st.get('fc_rev')}"
              if st.get("kind") == "formal_conjectures" else "statement in Statement.lean")
    used = ", ".join(axioms) if axioms else "none"
    return (f"{jsp}: complete Lean proof of {project.target_decl(jsp)}\n\n"
            f"Statement: {origin}.\n"
            f"Generated with an automated pipeline built on Claude Code (Anthropic); kernel-checked; axioms: {used}.\n")


def publish(jsp: str, root: Path | None = None) -> dict[str, Any]:
    root = root or project.proofs_root()
    doc = progress.get(jsp)
    if doc.get("state") != "proved":
        raise ValueError(f"{jsp}: publish needs state proved (is {doc.get('state')})")
    result = prover.check(jsp, root)  # re-check on disk right before committing
    if not result["passed"]:
        progress.transition(doc, "proving", "re-check before publish failed")
        progress.save(doc)
        return doc
    cfg = sources.settings()
    remote, branch = cfg["proofs_repo"].get("remote"), cfg["proofs_repo"].get("branch", "main")
    with runs.run("lean_factory", f"publish:{jsp}") as r:
        sha = project.commit_proof(root, jsp, commit_message(jsp, doc, result.get("axioms")))
        proof: dict[str, Any] = {"commit": sha, "branch": branch, "committed_at": progress.now(),
                                 "theorem": project.target_decl(jsp), "axioms": result.get("axioms"),
                                 "statement_check": result.get("statement")}
        if remote and cfg["publish"].get("auto_push", True):
            git("push", "origin", f"HEAD:{branch}", cwd=root, timeout=300)
            proof["pushed_at"] = progress.now()
            proof["url"] = f"{remote.rstrip('/')}/blob/{sha}/{project.rel_dir(jsp)}/Proof.lean"
            proof["github_push"] = github_push_record(remote, branch, sha)
            if cfg["publish"].get("software_heritage", True):
                proof["software_heritage"] = software_heritage_save(remote)
            r.commit = f"{remote.rstrip('/')}/commit/{sha}"
            progress.transition(doc, "published", f"pushed {sha[:12]}")
        else:
            proof["note"] = "no public remote configured: committed locally only, priority NOT anchored"
        doc["proof"] = proof
        progress.save(doc)
        where = " and pushed" if proof.get("pushed_at") else " (local only)"
        r.summary = f"{jsp}: proof committed {sha[:12]}{where}"
    notify.fyi("lean_proof", f"lean:proof:{jsp}", f"Lean proof done: {jsp}",
               f"{project.target_decl(jsp)} compiles with standard axioms only. Commit {sha[:12]}"
               + (" pushed." if proof.get("pushed_at") else ", NOT pushed (no public repo yet)."))
    _verify_and_claim(jsp, root)
    return progress.get(jsp)


def _verify_and_claim(jsp: str, root: Path) -> None:
    from initiatives.lean_factory import claim, verify

    try:
        verify.run(jsp, root)
    finally:
        claim.build(jsp)
