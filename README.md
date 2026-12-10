# triplem

A portfolio of AI-agent-run initiatives aimed at prize money and payouts that a machine or a judge can verify.

- Start here: `CLAUDE.md`
- Control panel (models, effort, budgets, notifications): `hub/config.yaml`
- Initiatives, deadlines, human tasks: `hub/registry.yaml`
- Research behind every initiative: `docs/portfolio-report.md`
- How it fits together: `docs/architecture.md`; what to build in what order: `docs/build-plan.md`

## Commands (`pip install -e '.[dev]'`)

```
python -m core.claude_runner --role <role> --initiative <id> --job <name> --prompt "..."   # the only way code calls Claude
python -m core.ledger status                       # weekly plan budget per initiative, rate-limit backoff
python -m core.ledger checkin --week-of 2026-12-13 --weekly-usage 42 --plan Pro
python -m core.deadlines list --days 14            # upcoming deadlines and kill dates
python -m core.deadlines watch                     # ping for anything due within 48 h
python -m core.notify digest --print               # preview the weekly digest
python -m core.notify test                         # test ping through the configured channel
python -m core.runs pending                        # run records waiting for the Notion Runs sync
python -m initiatives.lean_factory.run status      # Lean factory: targets by state, what waits for Danny
ruff check . && pytest -q
```
