# darkrig

Turn abandoned or **dark-CI** GitHub repos — including retired bots and agents — into disposable fixtures for coding-agent work.

A default-branch Actions light is **dark** when the latest completed run of a workflow that still exists on that branch concluded `failure`. darkrig discovers those repos, snapshots them into a local catalog, plans a `try/fix-*` branch on a **fork you own**, and judges a fix with two rules: the fork CI must go **lit**, and [`fakegreen`](https://github.com/fitzyracing1/fakegreen) must report a clean diff (no skipped tests or weakened assertions).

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

# Snapshot one repo (SHA, workflows, last run, failure class from logs when they still exist).
darkrig ingest owner/repo --require-failure

# Show the local catalog (default: ./darkrig-catalog.yaml).
darkrig list
darkrig status owner/repo --refresh

# Print a plan for a disposable try/fix-* branch on a fork you own.
# Creates nothing unless you pass --execute.
darkrig try owner/repo --topic ci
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

## How this is meant to be used

This is the [throwaway-fix-branches](https://github.com/fitzyracing1/fakegreen) style of work, packaged as a catalog:

1. Read the light (`discover` / `ingest` / `status`).
2. Plan a disposable `try/fix-*` branch on **your** fork (`try`). Use `--execute` only for a fork you own.
3. Apply a real fix, run the **full** CI on the fork, then `judge` (lit + fakegreen).
4. Do not open an upstream PR unless a human explicitly asks for one — and not through this tool, which cannot do it.

## Limitations

- GitHub has no “CI is red” search filter. `discover` searches public repos and then probes Actions, which is API-heavy and will miss repos with no workflow history.
- Many dark lights are unfixable from a fork (missing secrets, org runners, expired third-party services, flaky tests).
- Replaying a still-dark, unfixed repo has no gold patch; fakegreen is the anti-cheat check, not a correctness oracle.
- `failure_class` is a keyword heuristic over logs, not a guaranteed diagnosis.
- `--execute` talks to the GitHub API as you; it will not push a fix, start CI beyond the branch creation, or open any pull request.

## License

MIT. See [LICENSE](LICENSE).
