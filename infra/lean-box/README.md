# Always-on box: Lean factory

Not yet run on a real box (the machine is still an open decision in hub/registry.yaml).

1. Clone dmbiv/triplem to `~/triplem` with a credential that can push to `main` (the loop pushes its state).
2. Install Claude Code and log in to Danny's plan. Never set `ANTHROPIC_API_KEY`.
3. `bash infra/lean-box/setup.sh git@github.com:<danny>/<proofs-repo>.git` (elan, Lean, Mathlib cache,
   proofs checkout at `~/lean-proofs`, first commit pushed). Needs ~30 GB of disk.
4. Set `proofs_repo.remote` in `initiatives/lean_factory/settings.yaml` to the repo's HTTPS URL and commit.
5. Install `lean-factory.service` and `lean-factory.timer` (steps in the service file).

The loop proves only statements Danny approved (the dispatcher records approvals in
`initiatives/lean_factory/data/progress/`). It stops when the `lean_factory` plan budget runs out or the plan
is rate-limited, and picks up again on the next timer tick. Logs: `journalctl --user -u lean-factory`.
