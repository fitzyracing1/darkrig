# darkrig

Turn abandoned or **dark-CI** GitHub repos — including retired bots and agents — into disposable fixtures for coding-agent work.

An Actions light is **dark** when the latest completed run of a workflow that still exists on that branch concluded `failure`. A branch with no completed run of a still-present workflow is stored as **`no_runs`**, which is distinct from `dark`. darkrig discovers those repos and official/distro lines, snapshots them into a local catalog, plans a `try/fix-*` branch on a **fork you own**, and judges a fix with two rules: the fork CI must go **lit**, and [`fakegreen`](https://github.com/fitzyracing1/fakegreen) must report a clean diff (no skipped tests or weakened assertions).

**darkrig will never open an upstream pull request.** Forks and branches are created only if you pass `--execute`.

## Install

Python 3.10 or newer. Needs a `GITHUB_TOKEN` with access to public repos (and `workflow` if you use `--execute` to disable publish workflows on a fork).

```bash
pip install -e .
export GITHUB_TOKEN=...   # darkrig never prints this
```

## Commands

```bash
# Find public repos whose latest default-branch Actions run concluded failure.
darkrig discover --query 'topic:discord-bot is:public' --stale-days 365 --bots --limit 20 --write

# Walk official/distro lines of one repo (main/master, ROS distros, release/*, stable/beta).
# Feature-branch piles are skipped. abi-test/* and names ending -break are skipped;
# mergify/* backports are skipped unless you pass --include-mergify.
darkrig discover --branches --repo moveit/moveit2 --release-lines --max-branches 20 --write

# Snapshot one repo or branch (SHA, workflows, last run, ci_state). --branch is repeatable.
# The default branch keeps the owner__repo fixture id; other lines use owner__repo__branch.
darkrig ingest owner/repo --require-failure
darkrig ingest moveit/moveit2 --branch main --branch humble

# Show the local catalog (default: ./darkrig-catalog.yaml). list/status show dark and no_runs.
darkrig list
darkrig status owner/repo --refresh
darkrig status moveit/moveit2 --branch main

# Print a plan for a disposable try/fix-* branch on a fork you own.
# Creates nothing unless you pass --execute.
# --base-branch cuts the fork branch from that upstream line instead of the default branch.
darkrig try owner/repo --topic ci
darkrig try moveit/moveit2 --base-branch main --topic ci
darkrig try owner/repo --topic ci --execute    # your fork only; deploy/publish workflows disabled there

# After a fix is pushed to the fork branch: lit CI + clean fakegreen scan.
darkrig judge youruser/repo --branch try/fix-ci

# Agent-eval JSON. There is no gold patch. Success is lit AND fakegreen-clean.
darkrig export --out eval.json --catalog examples/seed-catalog.yaml
```

`judge` exits `0` on pass, `1` if the fork is still dark or fakegreen flags the diff, and `2` on errors.

## Seed catalog

[`examples/seed-catalog.yaml`](examples/seed-catalog.yaml) is a snapshot of **20 public repos** whose latest default-branch Actions run was verified as `failure` via the GitHub API on 2026-11-29 (America/New_York). It includes abandoned bot/agent projects (for example `galnir/Master-Bot`, `m1guelpf/chatgpt-telegram`, `tatsu-lab/gpt_paper_assistant`, `greys-bots/sheep`) and currently failing non-bot repos. Each row is real API data — nothing was invented. Logs may already have expired (GitHub keeps Actions logs about 90 days), in which case `failure_class` is `unknown`.

This catalog will go stale. Re-run `darkrig status --refresh` or `discover` before treating it as a live bench.

## Branch lines

By default `discover --branches` only walks official and distro lines: `main`, `master`, `rolling`, ROS distro names (including `humble`, `jazzy`, `kilted`, `lyrical`, and the older releases), `release/*`, and `stable`/`beta`. It will not walk a pile of feature branches. A line with no completed Actions run is cataloged as `no_runs`, not `dark`.

`try --base-branch NAME` cuts the disposable fork branch from that line. darkrig still creates nothing unless you pass `--execute`, and it will never open an upstream pull request.

Real example, verified via the GitHub API on 2026-11-29 (America/New_York): [moveit/moveit2](https://github.com/moveit/moveit2) `main` is **dark**. The latest completed Actions run of a workflow that still exists on `main` concluded `failure` ([run 46197815690](https://github.com/moveit/moveit2/actions/runs/46197815690), the `docker` workflow, 2026-11-28 6:31 PM ET).

## How this is meant to be used

This is the [throwaway-fix-branches](https://github.com/fitzyracing1/fakegreen) style of work, packaged as a catalog:

1. Read the light (`discover` / `ingest` / `status`).
2. Plan a disposable `try/fix-*` branch on **your** fork (`try`). Use `--execute` only for a fork you own.
3. Apply a real fix, run the **full** CI on the fork, then `judge` (lit + fakegreen).
4. Do not open an upstream PR unless a human explicitly asks for one — and not through this tool, which cannot do it.

## Limitations

- GitHub has no “CI is red” search filter. `discover` searches public repos and then probes Actions, which is API-heavy and will miss repos with no workflow history. `discover --branches` lists branches and then probes official lines, so very large repos can still be API-heavy even though feature branches are not inspected.
- Many dark lights are unfixable from a fork (missing secrets, org runners, expired third-party services, flaky tests).
- Replaying a still-dark, unfixed repo has no gold patch; fakegreen is the anti-cheat check, not a correctness oracle.
- `failure_class` is a keyword heuristic over logs, not a guaranteed diagnosis.
- `--execute` talks to the GitHub API as you; it will not push a fix, start CI beyond the branch creation, or open any pull request.

## License

MIT. See [LICENSE](LICENSE).
