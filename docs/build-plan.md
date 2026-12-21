# Build plan

Ordered by dependency and deadline. Each phase ends with its "done when" check passing.

## Phase 0 — skeleton and control layer (first session)

- Repo layout from docs/architecture.md; Python project, `.env.example`, CI lint.
- `core/claude_runner.py` + `core/ledger.py`: run `claude -p` on Danny's plan with model and effort from
  `hub/config.yaml` (verify current flags in the Claude Code docs), parse JSON output, log tokens, enforce
  `plan_usage` budgets, back off on rate limits. GitHub secret `CLAUDE_CODE_OAUTH_TOKEN` for Actions.
- `core/notify.py`: channel Danny picks (human task h10), quiet hours, urgent rules, weekly digest.
- Notion hub already exists (hub/notion.yaml). Build the `runs/*.jsonl` format and teach the dispatcher to
  sync runs, deadlines, initiative status, and Your Move tasks.
- `core/deadlines.py` + GitHub Actions cron for the deadline watcher and digest.
- Dispatcher: scheduled Claude task using `docs/dispatcher-prompt.md`.

Done when: a test `claude -p` run is logged with its tokens, a fake budget breach pauses and pings, and a
dispatcher dry run reads Notion, reports what is due, and writes a row to Runs.

Status (2026-12-09): built on branch `claude/adoring-planck-44iu4f`. The dispatcher and the watcher cron read
`main`, so they start working once that branch is merged. Pings reach Danny's phone once he picks a
notification channel (until then they wait in the outbox and surface as Your Move tasks). The scheduled
dispatcher exists but needs the Notion connector attached in the claude.ai routines UI (Your Move task).

## Phase 1 — Metaculus bot (target: live by 2026-12-13, before the Spring season)

- Start from the official Metaculus bot template; separate public repo for the open-source credit bonus.
- Forecast calls use Metaculus's donated LLM credits, not the plan.
- Enter MiniBench now. Multi-source research, median of 3-5 forecasts, resolution checks per question type.
- Done when: forecasts post with comments on a 30-minute cron and a backtest beats the template.
- Status 2026-12-09: built (`initiatives/metaculus_bot/`). Multi-source research, median of 5, per-type checks,
  credit guard, 30-minute workflow, backtest against the template, triplem monitor. Not yet live: waits on
  Danny's bot token, the Metaculus OpenRouter key and making the repo public (Your Move). The backtest needs those
  credits too; run it from the bot repo's Backtest workflow, and mark Phase 1 done only if it beats the template.

## Phase 2 — NOURISH prototype (due 2027-01-08 20:00 ET)

- Agents build the prototype; Danny recruits testers and writes the narrative; video by 2027-01-07.
- Done when: `outputs/nih_cluster/2027-01-08/` holds the package and SUBMIT.md.
- Status 2026-12-10: prototype built, redesigned and tested (`initiatives/nih_cluster/nourish/`), verification swarm v1
  (`core/swarm.py`, manual `swarm` workflow), package builder, narrative draft, video script and tester kit in
  `outputs/nih_cluster/2027-01-08/`. Open: Danny's tester input and placeholders, a swarm run on the plan, video.

## Phase 3 — Lean factory

- Lean 4 + Mathlib toolchain on the always-on box; target list from human task h09.
- Statement drafting with a human fidelity check, proof-search loop, timestamped commits to a public repo.
- Done when: first proof compiles with no `sorry` and a claim is filed (Danny submits).

Status (2026-12-10): pipeline built in `initiatives/lean_factory/` (README there): target list, screening,
statement prep with verifier review and Danny's fidelity check, proof search, publish to a public repo with
independent timestamps, fresh-clone verification with the prize's own audit script, claim folder, and an
LLM-free watcher (`.github/workflows/lean-watch.yml`). Tested end to end with real Lean on a synthetic target;
no real Claude call has gone through the prompts yet. The target list comes from the prize's GitHub catalog, not
h09 (the catalog has no amounts; amounts only change ranking). Blocked on: the public proofs repo (Danny creates
it) and the always-on box (`infra/lean-box/`, not yet run). Not done: no real proof, no claim filed.

## Phase 4 — NEI Vision Precision (register by 2027-01-15; submit Mar 1 - May 14, after Danny turns 18)

- ReGen is killed (Danny is under 18 on its Mar 26 deadline). NEI is the main NIH play: 8 x $30K in Phase 1,
  then Phase 2 prizes from $75K up to $250K.
- Build a real-world visual-acuity measurement solution plus the written entry, through the verification
  swarm (spec below), ready before the window opens Mar 1. Danny submits after his 18th birthday.
- Verification swarm (also used for NOURISH and the tip pipeline):
  - Claim extraction: every factual sentence becomes a claim with its cited source.
  - Three independent verifiers (role `verifier`, separate contexts) re-derive each claim from the primary
    source: resolve every citation (PubMed/DOI) and re-run every analysis.
  - An adversarial reviewer argues against the entry as a skeptical NIH judge would.
  - A claim ships only with unanimous agreement; anything else goes to Danny as a flagged item.
- Done when: a full draft entry passes the swarm with zero unresolved flags.
- Status 2026-12-13: kickoff run wrote `initiatives/nih_cluster/nei/RULES.md` (rules sheet; all UNCONFIRMED,
  no official page reachable from the session: nih.gov proxy-blocked, WebFetch/WebSearch denied) and
  `initiatives/nih_cluster/nei/SPEC.md` (build spec + ordered checklist; no citations, conventions tagged
  [verify]). Next: re-run step 0 with web access, then build from checklist step 1.

## Phase 5 — Kaggle evolutionary loop (build from 2026-12-24)

- Propose-verify-archive loop with a budget cap, pointed at the quantum compilation contest and Santa 2026.

## Phase 6 — tariff-referral pipeline (from 2027-01-09), fill-ins, tip pipeline

Bittensor is parked: inference that outside validators trigger can't run on Danny's plan.

Only after Phases 0-4 run on schedule.

## Phase 7 — Connect rescue (from 2026-12-14; Danny said Go)

Goal: own the paid Atlassian apps whose owners stopped shipping before Connect support ends (2027-01-31),
move each to Forge under its existing listing (customers and reviews stay; Atlassian's cut goes from 25% to 0%
up to $1M lifetime), and run them with agents. Full pipeline: initiatives/connect_rescue/README.md.

1. Targets (LLM-free, GitHub Actions): scout-miners keeps initiatives/scout/data/connect_rescue_targets.yaml
   current; `enrich` adds each vendor's public contact, recent reviews and the Connect descriptor (modules,
   scopes) so every app gets a Forge-feasibility note.
2. Offers: one short email per vendor, drafted by agents, sent by Danny in one batch (Your Move). Walked-away
   vendors get the hand-over offer; vendors still shipping other apps get the co-migration offer.
3. Deals: agents draft the term sheet and transfer agreement from the vendor's reply; Danny (or a parent, for
   the LLC) signs; the transfer goes through Atlassian's partner-to-partner ticket.
4. Migration factory: per app, agents port the Connect modules to Forge (Forge Remote where the app keeps a
   backend), test on a dev site, deploy from GitHub Actions with the Forge CLI token, and publish the Forge
   version as the listing's latest version.
5. Run: agents answer support, ship fixes and watch Marketplace sales; kill any app whose revenue does not
   cover its upkeep.

## Phase 8 — Shopify rescue (from 2026-12-14; Danny said Go)

1. Baseline crawl of every App Store listing (done Dec 14, `scout-miners` shopify-a/shopify-b).
2. `shopify-rescue` workflow: sitemap diff on Jan 2 and every Monday; paid apps that leave the store go to
   initiatives/shopify_rescue/data/removed.yaml with their developer's public support contact.
3. Offers through the Connect rescue send page, one batch a week while removals last.
4. Migration playbooks for agents: expiring offline tokens, theme app extensions, Gadget re-platforming.
   Drafted 2026-12-21 in initiatives/shopify_rescue/playbooks/ from Shopify's packages and repos; 27 items marked
   UNVERIFIED (shopify.dev, Gadget and Render docs were blocked) get checked before the first real migration.
5. Deals signed by Danny or a parent; Shopify Partner Support moves the app.

