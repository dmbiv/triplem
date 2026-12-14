# Lean factory (Justin Sun Prize autoformalization)

Formalizes already-solved problems from the Justin Sun Prize catalog in Lean 4, publishes each finished proof to
a public repo the moment it passes (the commit is the priority anchor), and prepares the claim PR for Danny.

## Status (2026-12-14): paused, no target left

Six screens (12-13/14, $2.05 list-equivalent) produced nothing to attempt: five drops and one hold. All six
problems already have public Lean formalizations in github.com/plby/lean-proofs, a collection of 614 Erdős
proofs made with Codex and GPT-5.6 Sol (Erdős #570 there is 18k lines, with no sorry and no axiom). The
screener missed two of them, JSP-000267 (Erdős #321) and JSP-000460 (Erdős #570), and called them unformalized.
The prior-art check now runs first and costs nothing: a local clone of the corpus plus a GitHub
search of the prize repo's PRs. See `data/prior_art.yaml` for its results across the whole target list. The
earliest selected public commit wins a claim, so any proof finished now loses to commits made months ago.
Resume only if `run prior-art` reports clear targets (for example, newly solved problems).

## How the prize works (read from the prize's repo, 2026-12-10)

Source: github.com/TheJustinSunPrize/awards (the prize website hejustinsun.com is not reachable from triplem's cloud
sessions; its GitHub repo carries the rules).

- 1,072 problems, `JSP-000001` to `JSP-001072`. JSP numbers are not Erdős numbers. The catalog records no prize
  amounts. 292 are Solved with no Lean proof recorded: those are the targets.
- A claim is a PR to the awards repo, from the claimant's own GitHub account, that edits the problem's catalog
  record and links the proof repo, branch and full commit SHA (Lean source stays in our repo). It must link the
  existing mathematical solution. After merge: a claim-award issue, 14-day public review, identity check by email,
  payment by email (USDT/USDC per the research; the repo says only "payment network/address").
- Priority between formalizations: the earliest selected commit wins, not the PR date. Commit dates alone do not
  count; independent public history is required. Hence the push record and the Software Heritage archive below.
- Maintainers check statement fidelity themselves and run `skills/lean-verify/scripts/audit.py`. Accepted axioms:
  `propext`, `Classical.choice`, `Quot.sound`. `native_decide` gets at best a "conditional pass".
- 50 "MathDB pilot" problems use a different channel and a stated split (Solution 50% / Lean 30% / Exposition 20%).
  None of the 292 targets is a pilot problem. The legacy split for Lean-only claims is not stated in the repo; the
  "100% to the formalizer of an already-solved problem" rule in docs/portfolio-report.md is not confirmed there.

## Pipeline

```
targets (LLM-free)     catalog + Erdős DB + formal-conjectures -> data/targets.yaml, tiers A/B/C/X
prior-art (LLM-free)   public proof corpora (plby/lean-proofs) + prize-repo PRs -> data/prior_art.yaml; a hit skips
                       the target before any Claude call
screen (researcher)    confirm the Erdős match, solved status, no prior formal proof, feasibility; proof sketch
prepare                Statement.lean: formal-conjectures statement verbatim (type_of%) or drafted (lean_statement)
  + review (verifier)  adversarial fidelity review -> work/<JSP>/FIDELITY.md
approve (Danny)        Notion task ticked -> dispatcher runs `approve` with the statement's sha256 (locks it)
prove (lean_prover)    rounds of an agent that may only edit the target dir and run `lake`; Lean is the judge
publish (LLM-free)     commit + push to the public proofs repo, GitHub push record, Software Heritage save
verify (LLM-free)      fresh clone at the commit, clean build, the maintainers' audit.py
claim (LLM-free)       outputs/lean_factory/<date>/<JSP>/ SUBMIT.md, PR_BODY.md, CATALOG_EDIT.md, audit logs
watch (LLM-free, GHA)  award/candidate notices naming us (urgent), others' proofs on our targets, competing PRs
```

Models and effort come from hub/config.yaml for the roles researcher, lean_statement, lean_prover and verifier.
Every call is metered against the `lean_factory` budget by core/claude_runner.py.

Tiers: **A** confirmed Erdős match, formal-conjectures states it, no formal proof anywhere. **B** same but needs a
look (most are B only because the fuzzy match is unconfirmed). **C** no formal-conjectures statement: drafted
statement, Danny's fidelity check matters most. **X** a formal proof already exists somewhere: dropped. The fuzzy
JSP-to-Erdős matcher is weak (9 of 19 right on records that link their Erdős number), so tiers stay provisional until
screening confirms the match.

## Files

- `data/targets.yaml` (generated), `data/progress/<JSP>.yaml` (state per target), `data/watch_state.yaml`
- `work/<JSP>/`: Statement.lean, Proof.lean, helper lemmas, NOTES.md, SKETCH.md, FIDELITY.md, verify/ (private)
- `proofs_template/`: the public proofs repo's initial contents (Lake project pinned to formal-conjectures
  `17acd0f`, Lean 4.33.1, Mathlib via formal-conjectures; CI builds and audits every proof)
- `settings.yaml`: upstream repos, proofs repo, prover limits, publish switches

## Commands

```
python -m initiatives.lean_factory.run targets            # rebuild the target list
python -m initiatives.lean_factory.run list               # queue
python -m initiatives.lean_factory.run status             # by state + what waits for Danny
python -m initiatives.lean_factory.run prior-art          # LLM-free: who already has a proof or a claim PR
python -m initiatives.lean_factory.run screen --n 3       # researcher (web) on the top targets with no prior art
python -m initiatives.lean_factory.run prepare JSP-000096 # needs a proofs checkout with Lean
python -m initiatives.lean_factory.run approve JSP-000096 --sha <sha256> --via notion:<task id>
python -m initiatives.lean_factory.run prove JSP-000096   # proof search (box)
python -m initiatives.lean_factory.run loop               # box: work the proof queue until empty or blocked
```

## Tested (2026-12-10)

- Real Lean 4.33.1 + Mathlib cache + formal-conjectures at the pin: statements generated for real targets compile
  (single theorem and two-part conjunction); `type_of%` references the upstream statement verbatim.
- End to end with real Lean on a synthetic target (`JSP-999999`, not a prize problem) and a fake agent: the agent's
  edits to the locked statement and to a file outside its folder were undone, the proof built, `#print axioms`
  showed only `propext`, the commit (Lean files only, no notes) was pushed to a stand-in remote, a fresh clone
  passed the maintainers' audit.py (`standard_axioms_only`), and the claim folder was built.
- Not yet run: any real Claude call through these prompts (screen, statement, review, prover); a push to GitHub
  (GitHub push record, Software Heritage); the watcher against the live repo on GitHub Actions.
