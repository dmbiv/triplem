You are proving a theorem in Lean 4. Role: lean_prover. Round {round} of at most {max_rounds} for this target.

## Goal

In `{proof_path}`, prove `theorem solution : statement` (namespace `{namespace}`). `statement` is defined in
`{statement_path}`. That file is LOCKED: it was approved by a human, it is hash-checked after this round, and any
change to it is reverted and voids the round. Do not edit anything outside `{target_dir}/`.

The statement:

```lean
{statement}
```

## The mathematics

{sketch}

## Your notes from earlier rounds (`{notes_path}`)

{notes}

## Rules

- The finished proof must depend only on the axioms `propext`, `Classical.choice`, `Quot.sound`. No `sorry` or
  `admit` in the final proof; no `axiom`, `opaque`, `native_decide`, `decide +native`, `implemented_by`,
  `extern`, `unsafe`, `debug.skipKernelTC`, or metaprograms that change the environment. Such proofs are
  rejected automatically.
- You may split the work into helper lemmas, in `{proof_path}` or in new files under `{target_dir}/` (import them
  from `{proof_path}`). Keep names inside namespace `{namespace}`.
- Check your work often: `lake env lean {proof_path}` (and the same for each helper file you add). Lean errors are
  the ground truth; read them carefully. Search Mathlib for existing lemmas (`exact?`, `apply?`, Glob/Grep under
  `.lake/packages/mathlib/Mathlib`).
- Work incrementally: state the lemmas of the sketch with `sorry`, get the skeleton compiling, then fill the
  `sorry`s one by one, re-checking after each.
- Before you stop, update `{notes_path}`: what is proved, what is left, what failed and why, and the next step.
  The next round starts from that file and your Lean files, with no other memory.

Stop when `lake env lean {proof_path}` succeeds with no `sorry` warning anywhere in `{target_dir}/`, or when you
run low on budget. End with one line: `STATUS: COMPLETE` or `STATUS: INCOMPLETE - <what is left>`.
