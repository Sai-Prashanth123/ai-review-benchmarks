"""Command line: python -m bench <command>.  Run `python -m bench -h` for the list."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from . import collect as collect_mod
from . import grading, report, runner
from .core import PROTOCOL, ROOT, git, load_attempts, load_providers

SEALED = ["PROTOCOL.md", "answer-key.json", "cases.json",
          "holdout/09/change.patch", "holdout/09/title.txt", "holdout/09/body.md",
          "holdout/10/change.patch", "holdout/10/title.txt", "holdout/10/body.md"]


def seal_digest() -> dict:
    return {name: hashlib.sha256((PROTOCOL / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for name in SEALED}


def cmd_seal(args):
    (PROTOCOL / "SEAL").write_text(json.dumps(seal_digest(), indent=2) + "\n")
    print("wrote protocol/SEAL; commit it and tag protocol-v1 before opening any PR")


def cmd_verify_seal(args):
    sealed = json.loads((PROTOCOL / "SEAL").read_text())
    changed = [n for n, h in seal_digest().items() if sealed.get(n) != h]
    if changed:
        sys.exit(f"protocol changed since seal: {changed}")
    print("protocol matches SEAL")


def cmd_fetch_cases(args):
    """Fetch every commit the cases reference (upstream pilot branches + our holdouts)."""
    remotes = git("remote").split()
    if "upstream" not in remotes:
        git("remote", "add", "upstream", "https://github.com/prooflinedev/ai-review-benchmarks.git")
    git("fetch", "--quiet", "upstream", "refs/heads/pilot/*:refs/remotes/upstream/pilot/*")
    git("fetch", "--quiet", "origin", "refs/heads/holdout/*:refs/remotes/origin/holdout/*")
    from .core import load_cases
    cases = load_cases()
    pinned = [cases["base"]["sha"], *(c["sha"] for c in cases["cases"].values())]
    missing = [sha for sha in pinned
               if subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", f"{sha}^{{commit}}"]).returncode != 0]
    if missing:
        sys.exit(f"pinned case commits missing after fetch: {missing}")
    print(f"all {len(pinned)} pinned case commits available")


def _providers(names):
    providers = load_providers()
    if not names or names == ["all"]:
        return list(providers.values())
    missing = [n for n in names if n not in providers]
    if missing:
        sys.exit(f"unknown provider(s) {missing}; configured: {sorted(providers)}")
    return [providers[n] for n in names]


def cmd_seed(args):
    for p in _providers(args.provider):
        runner.seed(p)


def cmd_run(args):
    cmd_verify_seal(args)
    for p in _providers(args.provider):
        runner.run(p, args.cases, args.condition, args.repeat, args.dry_run)


def cmd_collect(args):
    providers = load_providers()
    wanted = {p.name for p in _providers(args.provider)}  # expands `all`, rejects unknown names
    for a in load_attempts():
        if a.provider not in wanted:
            continue
        before = a.status
        a = collect_mod.collect(providers[a.provider], a, final=args.final)
        if a.status != before or args.verbose:
            print(f"{a.id}: {before} -> {a.status} ({len(a.event_ids)} events)")


def cmd_rescore(args):
    from datetime import datetime, timezone
    changes = collect_mod.rescore(load_providers(), final_after=datetime.now(timezone.utc))
    for aid, s0, s1, n0, n1 in changes:
        print(f"{aid}: {s0} -> {s1} (events {n0} -> {n1})")
    print(f"{len(changes)} attempts changed")


def cmd_status(args):
    rows = load_attempts()
    if not rows:
        print("no attempts yet")
    for a in rows:
        print(f"{a.id:34} {a.status:11} PR #{a.pr_number or '-':<4} events={len(a.event_ids):<3} {'; '.join(a.notes)}")


def cmd_skip(args):
    """Record planned attempts that will not run, so they stay visible in the coverage table."""
    from .core import Attempt, attempt_id, branch_name, load_cases, planned_conditions
    cases = load_cases()
    for p in _providers(args.provider):
        for case, condition in planned_conditions(cases):
            aid = attempt_id(p.name, case, condition, 1)
            path = ROOT / "results" / "attempts" / f"{aid}.json"
            if path.exists():
                continue
            Attempt(id=aid, provider=p.name, case=case, condition=condition, repeat=1, repo=p.repo,
                    branch=branch_name(case, condition, 1), base_sha=cases["base"]["sha"],
                    head_sha=cases["cases"][case]["sha"], status="unattempted", notes=[args.reason]).save()
        print(f"{p.name}: marked unattempted ({args.reason})")


def cmd_all(args):
    cmd_verify_seal(args)  # same guard as `bench run`: never open PRs against a modified protocol
    for p in _providers(args.provider):
        runner.seed(p)
        runner.run(p)
    print("PRs opened; run `python -m bench collect` until the window closes")


def cmd_blind(args):
    paths = grading.blind()
    leaks = grading.leak_check()
    print(f"wrote {len(paths)} blinded packets")
    if leaks:
        sys.exit("identity leak in blinded packets:\n" + "\n".join(leaks))


def cmd_grader_order(args):
    print("\n".join(grading.grader_order(args.grader)))


def cmd_grader_workspace(args):
    print(grading.grader_workspace(args.grader, Path(args.dest)))


def cmd_adjudicate(args):
    grading.adjudicate_interactive()


def cmd_report(args):
    report.write()


def main(argv=None):
    cli = argparse.ArgumentParser(prog="bench", description="AI pull-request reviewer benchmark")
    sub = cli.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seal", help="hash the protocol + answer key").set_defaults(fn=cmd_seal)
    sub.add_parser("verify-seal", help="check the protocol is unchanged").set_defaults(fn=cmd_verify_seal)
    sub.add_parser("fetch-cases", help="fetch case commits").set_defaults(fn=cmd_fetch_cases)
    s = sub.add_parser("seed", help="create run repos and push the base app")
    s.add_argument("provider", nargs="*")
    s.set_defaults(fn=cmd_seed)
    r = sub.add_parser("run", help="open PRs and trigger reviews (resumable)")
    r.add_argument("provider", nargs="*")
    r.add_argument("--cases", nargs="*")
    r.add_argument("--condition", choices=["code", "snapshot"])
    r.add_argument("--repeat", type=int, default=1)
    r.add_argument("--dry-run", action="store_true")
    r.set_defaults(fn=cmd_run)
    c = sub.add_parser("collect", help="fetch provider output and classify attempts")
    c.add_argument("provider", nargs="*")
    c.add_argument("--final", action="store_true", help="freeze open attempts as timeouts")
    c.add_argument("-v", "--verbose", action="store_true")
    c.set_defaults(fn=cmd_collect)
    sub.add_parser("status", help="list attempts").set_defaults(fn=cmd_status)
    sub.add_parser("rescore", help="re-derive scored events from stored raw data (offline)").set_defaults(fn=cmd_rescore)
    k = sub.add_parser("skip", help="record a provider's planned attempts as unattempted, with a reason")
    k.add_argument("provider", nargs="+")
    k.add_argument("--reason", required=True)
    k.set_defaults(fn=cmd_skip)
    a = sub.add_parser("all", help="seed + run for providers")
    a.add_argument("provider", nargs="*")
    a.set_defaults(fn=cmd_all)
    sub.add_parser("blind", help="write anonymized grading packets").set_defaults(fn=cmd_blind)
    g = sub.add_parser("grader-order", help="print a grader's shuffled packet order")
    g.add_argument("grader", choices=["A", "B"])
    g.set_defaults(fn=cmd_grader_order)
    w = sub.add_parser("grader-workspace", help="build an isolated folder for one grader")
    w.add_argument("grader", choices=["A", "B"])
    w.add_argument("dest")
    w.set_defaults(fn=cmd_grader_workspace)
    sub.add_parser("adjudicate", help="human second reader for disagreements").set_defaults(fn=cmd_adjudicate)
    sub.add_parser("report", help="regenerate results tables and HTML").set_defaults(fn=cmd_report)
    args = cli.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
