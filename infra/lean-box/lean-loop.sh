#!/usr/bin/env bash
# One pass on the box: pull approvals from main, prepare the next statement, prove, push state back to main.
# Started by lean-factory.timer through lean-factory.service (systemd never starts a second copy while one runs).
set -uo pipefail

TRIPLEM="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$TRIPLEM"
export PATH="$HOME/.elan/bin:$PATH" TRIPLEM_SOURCE=lean-box
unset ANTHROPIC_API_KEY

git pull -q --ff-only origin main || { echo "pull failed; not running on stale state" >&2; exit 1; }
.venv/bin/python -m initiatives.lean_factory.run prepare --next "${LEAN_PREPARE_TARGETS:-1}"
rc=$?
if [ "$rc" -ne 2 ]; then   # 2 = budget, rate limit or kill switch: stop this pass
  .venv/bin/python -m initiatives.lean_factory.run loop --targets "${LEAN_LOOP_TARGETS:-1}"
  rc=$?
fi

git add runs/ initiatives/lean_factory/data/ initiatives/lean_factory/work/ outputs/lean_factory/ 2>/dev/null
if ! git diff --cached --quiet; then
  git commit -q -m "lean-box: proof loop"
  for i in 1 2 3 4; do
    git pull -q --rebase origin main && git push -q origin HEAD:main && break
    sleep $((2 ** i))
  done
fi
exit $rc
