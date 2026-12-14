"""Lean factory CLI: python -m initiatives.lean_factory.run <command>

  targets [--no-refresh]                 rebuild data/targets.yaml from the prize catalog, Erdős DB, formal-conjectures
  list [--n 20]                          working queue with tier, state and flags
  status                                 targets by state, and what is waiting for Danny
  prior-art [JSP ...] [--recheck]        LLM-free: public proof corpora + prize-repo PRs; writes data/prior_art.yaml
  screen [JSP ...] [--n N]               researcher screens targets that pass prior-art (match, feasibility, sketch)
  prepare [JSP] [--next N]               statement (formal-conjectures verbatim, or drafted), verifier review,
                                         FIDELITY.md for Danny; without JSP, the next N screened targets
  approve JSP --sha SHA --via VIA        record Danny's fidelity approval (dispatcher, from the ticked Notion task)
  reject JSP --note TEXT                 Danny rejected the statement: redraft with his note (3 more attempts)
  drop JSP --note TEXT                   stop working on a target
  prove JSP [--rounds N]                 proof-search rounds; publishes, verifies and builds the claim on success
  loop [--targets N]                     always-on box: work the proof queue until empty or blocked
  publish JSP | verify JSP | claim JSP   the steps after a proof passes (normally automatic)
  watch [--no-pr-search]                 LLM-free watcher of the prize repo (GitHub Actions)
  init-proofs PATH [--remote URL]        create a proofs checkout from proofs_template/ (box setup)

Exit codes: 0 ok, 1 failed, 2 blocked (budget, rate limit, kill switch).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from core import claude_runner, config
from initiatives.lean_factory import jobs, prior_art, progress, project, prover, sources, targets


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, default=str, ensure_ascii=False))


def cmd_targets(args) -> int:
    doc = targets.build(refresh=not args.no_refresh)
    path = targets.write(doc)
    print(f"wrote {path.relative_to(config.root())}: {doc['counts']}")
    return 0


def cmd_list(args) -> int:
    for t in targets.queue()[: args.n]:
        doc = progress.load(t["jsp"]) or {}
        scr = doc.get("screen") or {}
        print(f"{t['jsp']}  tier {t['tier']}{'' if t.get('confirmed') else '?'}  {doc.get('state', 'new'):16} "
              f"erdos {t['erdos'].get('number')} ({t['erdos']['match']})  "
              f"{('d' + str(scr['difficulty']) + ' ' + scr['recommendation']) if scr else 'unscreened':12}  "
              f"{t['title'][:70]}")
    return 0


def cmd_status(args) -> int:
    docs = progress.all_docs()
    by: dict[str, list[str]] = {}
    for d in docs:
        by.setdefault(d.get("state", "new"), []).append(d["jsp"])
    waiting = []
    for d in docs:
        if d.get("state") == "statement_review":
            waiting.append({"jsp": d["jsp"], "action": "fidelity check",
                            "file": str((project.work_dir(d["jsp"]) / "FIDELITY.md").relative_to(config.root())),
                            "sha256": (d.get("statement") or {}).get("sha256")})
        if d.get("state") == "screened" and (d.get("statement") or {}).get("drafts", 0) >= jobs.MAX_DRAFTS:
            waiting.append({"jsp": d["jsp"], "file": str(project.work_dir(d["jsp"]).relative_to(config.root())),
                            "action": "no faithful statement after 3 attempts: `drop`, or `reject` with a note"})
        if (d.get("claim") or {}).get("ready") and d.get("state") == "published":
            waiting.append({"jsp": d["jsp"], "action": "submit claim PR",
                            "file": f"{d['claim']['folder']}/SUBMIT.md"})
    counts = targets.load().get("counts")
    _print({"targets": counts, "prior_art": prior_art.summary(), "by_state": by, "waiting_for_danny": waiting,
            "proofs_remote": sources.settings()["proofs_repo"].get("remote")})
    return 0


def cmd_prior_art(args) -> int:
    rows = targets.load().get("targets", [])
    rows = [t for t in rows if t["jsp"] in args.jsp] if args.jsp else [t for t in rows if t["tier"] != "X"]
    try:
        doc = prior_art.check_all(rows, use_cache=not args.recheck)
    except prior_art.Unavailable as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return 2
    clear = sorted(j for j, v in doc.items() if not v.get("blocked"))
    _print({**prior_art.summary(doc), "clear_targets": clear})
    return 0


def cmd_screen(args) -> int:
    ids = args.jsp or [t["jsp"] for t in jobs.screen_queue(args.n or sources.settings()["targets"]["screen_top_n"])]
    if not ids:
        print("nothing to screen: every unscreened target has prior art (data/prior_art.yaml) or was screened")
    for jsp in ids:
        doc = jobs.screen(jsp)
        if doc.get("screen"):
            print(f"{jsp}: {doc['state']} ({doc['screen'].get('recommendation')})")
        else:
            print(f"{jsp}: {doc['state']} (prior art, no screening call)")
    return 0


def cmd_prepare(args) -> int:
    ids = [args.jsp] if args.jsp else jobs.prepare_queue(args.next or 1)
    for jsp in ids:
        _print({k: v for k, v in jobs.prepare(jsp).items() if k in ("jsp", "state", "statement")})
    return 0


def cmd_approve(args) -> int:
    print(jobs.approve(args.jsp, args.sha, args.via)["state"])
    return 0


def cmd_reject(args) -> int:
    print(jobs.reject(args.jsp, args.note)["state"])
    return 0


def cmd_drop(args) -> int:
    doc = progress.get(args.jsp)
    progress.transition(doc, "dropped", args.note[:300])
    progress.save(doc)
    print(doc["state"])
    return 0


def cmd_prove(args) -> int:
    doc = prover.prove(args.jsp, max_rounds=args.rounds)
    print(f"{args.jsp}: {doc.get('state')}")
    return 0


def cmd_loop(args) -> int:
    print("worked:", prover.loop(max_targets=args.targets))
    return 0


def cmd_publish(args) -> int:
    from initiatives.lean_factory import timestamp

    print(timestamp.publish(args.jsp).get("state"))
    return 0


def cmd_verify(args) -> int:
    from initiatives.lean_factory import verify

    res = verify.run(args.jsp)
    _print(res)
    return 0 if res.get("passed") else 1


def cmd_claim(args) -> int:
    from initiatives.lean_factory import claim

    print(claim.build(args.jsp).relative_to(config.root()))
    return 0


def cmd_watch(args) -> int:
    from initiatives.lean_factory import watch

    _print(watch.run(search_prs=not args.no_pr_search))
    return 0


def cmd_init_proofs(args) -> int:
    print(project.init_repo(Path(args.path), args.remote))
    return 0


def main(argv: list[str] | None = None) -> int:
    config.load_env()
    p = argparse.ArgumentParser(prog="python -m initiatives.lean_factory.run", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("targets")
    s.add_argument("--no-refresh", action="store_true")
    s = sub.add_parser("list")
    s.add_argument("--n", type=int, default=20)
    sub.add_parser("status")
    s = sub.add_parser("prior-art")
    s.add_argument("jsp", nargs="*")
    s.add_argument("--recheck", action="store_true", help="ignore cached results")
    s = sub.add_parser("screen")
    s.add_argument("jsp", nargs="*")
    s.add_argument("--n", type=int)
    s = sub.add_parser("prepare")
    s.add_argument("jsp", nargs="?")
    s.add_argument("--next", type=int, help="prepare the next N screened targets (default 1)")
    for name in ("publish", "verify", "claim"):
        sub.add_parser(name).add_argument("jsp")
    s = sub.add_parser("approve")
    s.add_argument("jsp")
    s.add_argument("--sha", required=True)
    s.add_argument("--via", required=True, help="e.g. notion:<task page id>")
    s = sub.add_parser("reject")
    s.add_argument("jsp")
    s.add_argument("--note", required=True)
    s = sub.add_parser("drop")
    s.add_argument("jsp")
    s.add_argument("--note", required=True)
    s = sub.add_parser("prove")
    s.add_argument("jsp")
    s.add_argument("--rounds", type=int)
    s = sub.add_parser("loop")
    s.add_argument("--targets", type=int, default=1)
    s = sub.add_parser("watch")
    s.add_argument("--no-pr-search", action="store_true")
    s = sub.add_parser("init-proofs")
    s.add_argument("path")
    s.add_argument("--remote")
    args = p.parse_args(argv)
    try:
        return globals()[f"cmd_{args.cmd.replace('-', '_')}"](args)
    except (claude_runner.Stopped, prior_art.Unavailable) as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return 2
    except (claude_runner.RunnerError, ValueError, KeyError, PermissionError, FileNotFoundError) as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
