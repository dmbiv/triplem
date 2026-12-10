#!/usr/bin/env bash
# One-time setup of the Lean factory on the always-on box (Linux x86_64). Measured in the cloud test (4 cores,
# 15 GB RAM): ~11 GB of disk for Lean and the Mathlib cache; allow 30 GB.
# Not yet run on a real box: every command here was run in a triplem cloud session on 2026-12-10, but not as
# one script. Run as the user that will own the loop, from a checkout of dmbiv/triplem:
#   bash infra/lean-box/setup.sh [<proofs repo SSH URL>]
# Before running: `claude` installed and logged in to Danny's plan (never ANTHROPIC_API_KEY), and a push
# credential for the public proofs repo (deploy key: infra/lean-box/README.md step 3).
set -euo pipefail

TRIPLEM="$(cd "$(dirname "$0")/../.." && pwd)"
PROOFS="${TRIPLEM_PROOFS_DIR:-$HOME/lean-proofs}"
REMOTE="${1:-}"
TOOLCHAIN="$(cat "$TRIPLEM/initiatives/lean_factory/proofs_template/lean-toolchain")"

if [ -n "${ANTHROPIC_API_KEY:-}" ]; then echo "ANTHROPIC_API_KEY is set: unset it (plan only)" >&2; exit 1; fi
command -v claude >/dev/null || { echo "install Claude Code and log in first" >&2; exit 1; }

# 1. elan + the pinned Lean toolchain
if ! command -v elan >/dev/null && [ ! -x "$HOME/.elan/bin/elan" ]; then
  curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh | sh -s -- -y --default-toolchain none
fi
export PATH="$HOME/.elan/bin:$PATH"
elan toolchain install "$TOOLCHAIN"

# 2. Python package
cd "$TRIPLEM"
python3 -m venv .venv
.venv/bin/pip install -q -e .

# 3. Proofs checkout from the template; Mathlib's prebuilt .olean files from the cache (most of the disk use).
#    Each target's formal-conjectures module is built on first use (~3 min in the cloud test).
.venv/bin/python -m initiatives.lean_factory.run init-proofs "$PROOFS" ${REMOTE:+--remote "$REMOTE"}
cd "$PROOFS"
lake exe cache get
lake build

# 4. First commit of the template (the public repo's first history); push only if a remote was given
if [ -z "$(git log --oneline -1 2>/dev/null)" ]; then
  git add -A && git commit -q -m "Lake project: Lean $TOOLCHAIN, formal-conjectures pinned"
  if [ -n "$REMOTE" ]; then git push -u origin HEAD; fi
fi

echo "Done. Set proofs_repo.remote in initiatives/lean_factory/settings.yaml (in the repo, via a commit),"
echo "then install the systemd units: see infra/lean-box/README.md"
