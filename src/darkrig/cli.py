"""Command-line interface: ``darkrig {discover,ingest,list,status,try,judge,export}``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List, Optional, TextIO

from . import __version__
from .catalog import DEFAULT_PATH, fixtures_for, load, save, upsert
from .branches import DEFAULT_MAX_BRANCHES, discover_branches
from .discover import discover
from .errors import AuthError, DarkrigError, EXIT_ERROR, EXIT_FAIL, EXIT_OK, JudgeFailed, UPSTREAM_PR_FORBIDDEN
from .export import export_instances
from .github import GitHub, token_from_env
from .ingest import ingest
from .judge import format_verdict, judge
from .try_cmd import execute_plan, format_plan, open_upstream_pull_request, plan_try


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="darkrig",
        description=(
            "Turn dark-CI GitHub repos and retired bots into disposable coding-agent fixtures. "
            + UPSTREAM_PR_FORBIDDEN
            + "."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--catalog",
        default=str(DEFAULT_PATH),
        help=f"local catalog path (default: {DEFAULT_PATH})",
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    sub = parser.add_subparsers(dest="command", metavar="{discover,ingest,list,status,try,judge,export}")
    sub.required = True

    p = sub.add_parser(
        "discover",
        help="find public repos or official/distro branch lines whose Actions run is dark or has no_runs",
    )
    p.add_argument("--query", help="GitHub repository search query (combined with the other filters)")
    p.add_argument("--stale-days", type=int, metavar="N", help="only repos with no push in the last N days")
    p.add_argument("--bots", action="store_true", help="prefer bot / agent / chatbot / GitHub App repos")
    p.add_argument("--limit", type=int, default=20, help="maximum fixtures to return (default 20)")
    p.add_argument("--with-logs", action="store_true", help="download logs when they still exist, to classify the failure")
    p.add_argument("--write", action="store_true", help="upsert hits into the catalog")
    p.add_argument("--branches", action="store_true", help="walk official/distro lines of --repo instead of searching")
    p.add_argument("--repo", help="owner/repo (required with --branches)")
    p.add_argument(
        "--release-lines",
        action="store_true",
        help="only official/distro lines (main/master, ROS distros, release/*, stable/beta); this is the default with --branches",
    )
    p.add_argument(
        "--max-branches",
        type=int,
        metavar="N",
        help=f"cap official lines inspected with --branches (default {DEFAULT_MAX_BRANCHES})",
    )
    p.add_argument(
        "--include-mergify",
        action="store_true",
        help="also inspect mergify/* backport branches (skipped by default)",
    )
    p.set_defaults(func=cmd_discover)

    p = sub.add_parser("ingest", help="snapshot one repo or branch (SHA, workflows, last run, ci_state) into the catalog")
    p.add_argument("repo", help="owner/repo")
    p.add_argument(
        "--branch",
        action="append",
        dest="branches",
        metavar="NAME",
        help="branch to snapshot (repeatable). The default branch keeps the owner__repo fixture id",
    )
    p.add_argument("--no-logs", action="store_true", help="skip log download")
    p.add_argument("--require-failure", action="store_true", help="error if the latest run on that branch is not a failure")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("list", help="list fixtures in the local catalog")
    p.add_argument("--bots", action="store_true", help="only bot/agent fixtures")
    p.add_argument("--stale-days", type=int, metavar="N", help="only fixtures whose pushed_at is at least N days ago")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("status", help="show stored (or refreshed) CI status for catalog fixtures")
    p.add_argument("repo", nargs="?", help="owner/repo (default: every fixture in the catalog)")
    p.add_argument("--branch", help="limit to one ingested branch of REPO")
    p.add_argument("--refresh", action="store_true", help="re-query GitHub for the latest run on each fixture's branch")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser(
        "try",
        help="plan a disposable try/fix-* branch on a fork you own (creates nothing unless --execute)",
    )
    p.add_argument("repo", help="upstream owner/repo")
    p.add_argument("--fork-owner", help="account that will own the fork (default: the user behind GITHUB_TOKEN)")
    p.add_argument("--topic", default="ci", help="used in try/fix-<topic> (default: ci)")
    p.add_argument("--branch", help="override the try/fix-* branch name")
    p.add_argument(
        "--base-branch",
        help="cut the fork branch from this upstream line (default: the repo's default branch)",
    )
    p.add_argument(
        "--execute",
        action="store_true",
        help="create the fork and branch, and disable deploy/publish workflows on that fork branch only",
    )
    p.set_defaults(func=cmd_try)

    p = sub.add_parser("judge", help="require a lit fork CI run and a clean fakegreen scan of the diff")
    p.add_argument("repo", help="fork owner/repo (or upstream if --fork is given)")
    p.add_argument("--branch", required=True, help="the try/fix-* branch to judge")
    p.add_argument("--fork", help="fork owner/repo, if REPO is the upstream")
    p.add_argument("--base", help="base ref for the fakegreen diff (default: the fork's default branch)")
    p.set_defaults(func=cmd_judge)

    p = sub.add_parser("export", help="write agent-eval JSON (no gold patch; success is lit + fakegreen-clean)")
    p.add_argument("--out", default="-", help="output path, or '-' for stdout (default)")
    p.set_defaults(func=cmd_export)

    return parser


def _gh(required: bool = True) -> GitHub:
    return GitHub(token_from_env(required=required))


def _emit(payload: Any, args: argparse.Namespace, text: str, stream: Optional[TextIO] = None) -> None:
    stream = stream or sys.stdout
    if args.json:
        print(json.dumps(payload, indent=2, default=str), file=stream)
    else:
        stream.write(text if text.endswith("\n") else text + "\n")
        stream.flush()


def _format_fixture(fx: dict[str, Any]) -> str:
    from .branches import ci_state

    run = fx.get("last_run") or {}
    state = fx.get("ci_state") or ci_state(run or None)
    bot = " bot" if fx.get("is_bot") else ""
    klass = fx.get("failure_class") or "unknown"
    tag = state if state == "no_runs" else f"{state}/{klass}"
    sha = (fx.get("head_sha") or run.get("head_sha") or "")[:7]
    branch = fx.get("branch") or fx.get("default_branch") or ""
    return (
        f"{fx.get('repo')}  [{tag}]{bot}  "
        f"{branch}@{sha}  {run.get('html_url') or ''}"
    ).rstrip()


def cmd_discover(args: argparse.Namespace) -> int:
    gh = _gh(True)
    branch_flags = args.branches or args.release_lines or args.include_mergify or args.max_branches is not None
    if branch_flags and not args.repo:
        raise DarkrigError("discover --branches requires --repo owner/repo")
    if args.repo and not branch_flags:
        raise DarkrigError("--repo is only valid with --branches")
    if branch_flags:
        hits = discover_branches(
            gh,
            args.repo,
            max_branches=args.max_branches or DEFAULT_MAX_BRANCHES,
            include_mergify=args.include_mergify,
            release_lines=True,
            with_logs=args.with_logs,
            limit=args.limit,
        )
    else:
        hits = discover(
            gh,
            query=args.query,
            stale_days=args.stale_days,
            bots=args.bots,
            limit=args.limit,
            with_logs=args.with_logs,
        )
    if args.write:
        data = load(Path(args.catalog))
        for fx in hits:
            upsert(data, fx)
        save(Path(args.catalog), data)
    payload = {"count": len(hits), "fixtures": hits}
    if args.json:
        _emit(payload, args, "")
    else:
        if not hits:
            print("no dark or no_runs official lines found" if branch_flags else "no dark-CI repos found for that query")
        else:
            for fx in hits:
                print(_format_fixture(fx))
            print(f"{len(hits)} fixture(s)", file=sys.stderr)
            if args.write:
                print(f"wrote {args.catalog}", file=sys.stderr)
    return EXIT_OK if hits else EXIT_FAIL


def cmd_ingest(args: argparse.Namespace) -> int:
    gh = _gh(True)
    data = load(Path(args.catalog))
    fixtures = []
    branches = args.branches or [None]
    for branch in branches:
        fx = ingest(
            gh,
            args.repo,
            branch=branch,
            with_logs=not args.no_logs,
            require_failure=args.require_failure,
        )
        upsert(data, fx)
        fixtures.append(fx)
    save(Path(args.catalog), data)
    if args.json and len(fixtures) == 1:
        _emit(fixtures[0], args, "")
    elif args.json:
        _emit({"count": len(fixtures), "fixtures": fixtures, "catalog": args.catalog}, args, "")
    else:
        text = "\n".join(_format_fixture(fx) for fx in fixtures) + f"\nwrote {args.catalog}"
        _emit(fixtures if len(fixtures) > 1 else fixtures[0], args, text)
    return EXIT_OK


def cmd_list(args: argparse.Namespace) -> int:
    from datetime import datetime, timedelta, timezone

    data = load(Path(args.catalog))
    fixtures = list(data.get("fixtures") or [])
    if args.bots:
        fixtures = [f for f in fixtures if f.get("is_bot")]
    if args.stale_days:
        cutoff = datetime.now(timezone.utc) - timedelta(days=args.stale_days)
        kept = []
        for fx in fixtures:
            pushed = fx.get("pushed_at")
            if not pushed:
                continue
            dt = datetime.fromisoformat(str(pushed).replace("Z", "+00:00"))
            if dt <= cutoff:
                kept.append(fx)
        fixtures = kept
    payload = {"count": len(fixtures), "fixtures": fixtures, "catalog": args.catalog}
    if args.json:
        _emit(payload, args, "")
    else:
        if not fixtures:
            print(f"catalog {args.catalog} has no matching fixtures")
        else:
            for fx in fixtures:
                print(_format_fixture(fx))
    return EXIT_OK


def cmd_status(args: argparse.Namespace) -> int:
    data = load(Path(args.catalog))
    if args.repo:
        targets = fixtures_for(data, args.repo, branch=args.branch)
        if not targets:
            label = f"{args.repo}" + (f" branch {args.branch}" if args.branch else "")
            raise DarkrigError(f"{label} is not in {args.catalog}")
    else:
        if args.branch:
            raise DarkrigError("--branch requires a repo argument")
        targets = list(data.get("fixtures") or [])
        if not targets:
            raise DarkrigError(f"catalog {args.catalog} is empty")
    if args.refresh:
        gh = _gh(True)
        refreshed = []
        for fx in targets:
            inspected = fx.get("branch") or fx.get("default_branch")
            updated = ingest(
                gh,
                fx["repo"],
                branch=inspected,
                with_logs=False,
                require_failure=False,
            )
            # keep previous classification if we skipped logs
            if fx.get("failure_class") and updated.get("failure_class") in {None, "unknown"}:
                updated["failure_class"] = fx.get("failure_class")
                updated["logs_available"] = fx.get("logs_available")
            upsert(data, updated)
            refreshed.append(updated)
        save(Path(args.catalog), data)
        targets = refreshed
    payload = {"count": len(targets), "fixtures": targets}
    if args.json:
        _emit(payload, args, "")
    else:
        for fx in targets:
            print(_format_fixture(fx))
    return EXIT_OK


def cmd_try(args: argparse.Namespace) -> int:
    gh = _gh(True)
    plan = plan_try(
        gh,
        args.repo,
        fork_owner=args.fork_owner,
        topic=args.topic,
        branch=args.branch,
        base_branch=args.base_branch,
    )
    if args.execute:
        plan = execute_plan(gh, plan)
        text = "executed:\n" + format_plan(plan, execute=True)
    else:
        text = format_plan(plan, execute=False)
    _emit(plan, args, text)
    # Guarantee the forbidden operation stays a hard error even if a caller asks.
    if getattr(args, "open_pr", False) or getattr(args, "pr", False):
        open_upstream_pull_request()
    return EXIT_OK


def cmd_judge(args: argparse.Namespace) -> int:
    gh = _gh(True)
    try:
        verdict = judge(gh, args.repo, branch=args.branch, fork=args.fork, base=args.base)
    except JudgeFailed as exc:
        _emit(exc.verdict, args, format_verdict(exc.verdict), stream=sys.stderr if not args.json else sys.stdout)
        if not args.json:
            print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAIL
    _emit(verdict, args, format_verdict(verdict))
    return EXIT_OK


def cmd_export(args: argparse.Namespace) -> int:
    payload = export_instances(load(Path(args.catalog)))
    text = json.dumps(payload, indent=2) + "\n"
    if args.out in (None, "-"):
        sys.stdout.write(text)
    else:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out} ({len(payload.get('instances') or [])} instances)", file=sys.stderr)
    return EXIT_OK


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (DarkrigError, AuthError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except BrokenPipeError:
        return EXIT_OK
