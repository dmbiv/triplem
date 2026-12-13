# Always-on box: Lean factory

Not yet run on a real box (the machine is still an open decision in hub/registry.yaml).

1. Clone dmbiv/triplem to `~/triplem` with a credential that can push to `main` (the loop pushes its state).
2. Install Claude Code and log in to Danny's plan. Never set `ANTHROPIC_API_KEY`.
3. Push access to the public proofs repo with its own key: `ssh-keygen -t ed25519 -f ~/.ssh/lean_proofs -N ""`,
   add `~/.ssh/lean_proofs.pub` in the repo's Settings > Deploy keys with "Allow write access", and add to
   `~/.ssh/config`:
   ```
   Host lean-proofs
     HostName github.com
     User git
     IdentityFile ~/.ssh/lean_proofs
     IdentitiesOnly yes
   ```
4. `bash infra/lean-box/setup.sh lean-proofs:<owner>/<proofs-repo>.git` (elan, Lean, Mathlib cache, proofs
   checkout at `~/lean-proofs`, first commit pushed). Uses ~11 GB of disk (measured); allow 30 GB.
5. Set `proofs_repo.remote` in `initiatives/lean_factory/settings.yaml` to the repo's HTTPS URL and commit.
6. Install `lean-factory.service` and `lean-factory.timer` (steps in the service file).

The loop proves only statements Danny approved (the dispatcher records approvals in
`initiatives/lean_factory/data/progress/`). It stops when the `lean_factory` plan budget runs out or the plan
is rate-limited, and picks up again on the next timer tick. Logs: `journalctl --user -u lean-factory`.
