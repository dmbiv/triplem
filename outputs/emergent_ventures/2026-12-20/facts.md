# Fact sheet — Danny's work (from this repo only)

Every fact cites the repo file it came from. Nothing here is from memory or the web.

## About Danny

- High-school senior in Cincinnati; "strong engineer, builds fast with coding agents, short on hours (school,
  swim training)." — `CLAUDE.md`
- Owns a single-member Ohio LLC, Waveletic LLC. — `CLAUDE.md`
- Under 18 on 2027-03-26; turns 18 before 2027-05-14. — `hub/registry.yaml` (ReGen kill note, NEI note),
  `docs/build-plan.md` Phase 4

## triplem (built Dec 9–10, 2026)

- A private portfolio of AI-agent-run initiatives aimed at prize pools "that pay for output a machine or a judge
  can verify." — `CLAUDE.md`, `docs/portfolio-report.md:3`
- Design: the repo holds code, config and the task registry; a Notion hub; GitHub Actions cron for light jobs;
  an always-on box for long loops; a scheduled Claude "dispatcher" that sends sub-agents at due work and
  notifies Danny only when urgent. — `CLAUDE.md`, `docs/architecture.md`
- Agents prepare everything; Danny does every registration, account, payment and submission himself.
  — `CLAUDE.md`
- Token ledger and usage budgets, with pause-and-notify when a budget runs out. — `CLAUDE.md`, `docs/build-plan.md` Phase 0
- A "verification swarm": independent agents re-derive every factual claim from primary sources before it ships.
  v1 is `core/swarm.py`. — `CLAUDE.md`, `docs/build-plan.md` Phase 2
- Every initiative has a kill date; dead ones get killed. ReGen was killed on 2026-12-09 because Danny is under
  18 on its deadline. — `CLAUDE.md`, `hub/registry.yaml`

### What is built (status as written in the repo)

| Piece | Status | Source |
|---|---|---|
| Phase 0 control layer (runner, ledger, notifier, dispatcher) | Built 2026-12-09 | `docs/build-plan.md` |
| Metaculus forecasting bot (median of 5 forecasts, 30-min workflow) | Built and tested offline, 42 bot tests; not live yet | `docs/build-plan.md`, `initiatives/metaculus_bot/README.md` |
| NOURISH prototype (diet-and-symptom app for autoimmune disease) | "50 unit + e2e pass"; narrative 5 pages / 83 claims; not submitted | `runs/2026-12-10/host-vm.jsonl`, `initiatives/nih_cluster/nourish/README.md` |
| Lean factory (Lean 4 proofs for already-solved Justin Sun Prize problems) | Pipeline built, tested end to end with real Lean on a synthetic target; no real proof, no claim filed | `docs/build-plan.md` Phase 3, `initiatives/lean_factory/README.md` |
| Lean targets | 292 of 1,072 catalog problems are Solved with no Lean proof recorded | `initiatives/lean_factory/README.md` |

**Results so far: none.** No prize, award, or live system yet. Everything above is days old.

## Danny to confirm/fill (the repo only hints at these)

- **Wearable project.** The repo says "two years of IMU wearable work" (`docs/portfolio-report.md:44`) and
  "his two-year wearable project" (`docs/portfolio-report.md:46`). It does not say it is a swim-biomechanics
  device. Fill in: what it measures, what you built, results, users, current state. `[DANNY]`
- **Patent.** Not found in the repo. If one exists: status, title, number. `[DANNY]`
- **IEEE paper.** Not found in the repo. If one exists: title, venue, date, link. `[DANNY]`
- **"Government–corporate money tooling."** Mentioned as existing work (`docs/portfolio-report.md:52`), not
  described. What is it? `[DANNY]`
- Links to show (GitHub, demo, video). `[DANNY]`
