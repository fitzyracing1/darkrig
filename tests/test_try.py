import pytest

from darkrig.errors import DarkrigError, UPSTREAM_PR_FORBIDDEN
from darkrig.try_cmd import branch_name, execute_plan, format_plan, looks_like_deploy, open_upstream_pull_request, plan_try


def test_branch_name():
    assert branch_name("ci") == "try/fix-ci"
    assert branch_name("try/fix-logs") == "try/fix-logs"
    assert branch_name("Fix the CI!!") == "try/fix-fix-the-ci"


def test_looks_like_deploy():
    assert looks_like_deploy(".github/workflows/publish.yml", "twine upload")
    assert not looks_like_deploy(".github/workflows/ci.yml", "pytest")


def test_plan_is_dry_run_and_lists_publish_workflow(seed_api):
    plan = plan_try(seed_api.client(), "octo/darkbot")
    assert plan["fork_owner"] == "fitzyracing1"
    assert plan["fork"] == "fitzyracing1/darkbot"
    assert plan["branch"] == "try/fix-ci"
    assert plan["execute"] is False
    assert plan["will_open_upstream_pr"] is False
    assert any(p.endswith("publish.yml") for p in plan["deploy_workflows"])
    text = format_plan(plan)
    assert "dry run" in text
    assert "never open an upstream pull request" in text.lower()
    # no mutating calls
    mutating = [c for c in seed_api.calls if c[0] in {"POST", "PUT", "PATCH", "DELETE"}]
    assert mutating == []


def test_execute_forks_and_creates_branch_but_never_opens_a_pr(seed_api):
    seed_api.add("GET", "/repos/fitzyracing1/darkbot", {"message": "Not Found"}, status=404)
    seed_api.add("POST", "/repos/octo/darkbot/forks", {"full_name": "fitzyracing1/darkbot"}, status=202)
    # after post, the next GET should succeed — put a flip-flop via a second add? last add wins.
    # So use a custom sequence by wrapping transport... simpler: pre-seed the fork repo
    # after POST. We'll add the 200 GET after recording, using a stateful transport.

    posts = {"forks": 0}

    original = seed_api.transport

    def sequenced(method, url, headers, body):
        if method == "POST" and url.endswith("/repos/octo/darkbot/forks"):
            posts["forks"] += 1
            seed_api.add("GET", "/repos/fitzyracing1/darkbot", __import__("json").loads(
                (__import__("pathlib").Path(__file__).parent / "fixtures/github/repo_fork_darkbot.json").read_text()
            ))
            seed_api.add(
                "GET",
                "/repos/fitzyracing1/darkbot/branches/main",
                {"name": "main", "commit": {"sha": "aaa111bbbbccccddddeeeeffff000011112222"}},
            )
        return original(method, url, headers, body)

    seed_api.transport = sequenced
    # git ref missing then created
    seed_api.add("GET", "/repos/fitzyracing1/darkbot/git/ref/refs/heads/try/fix-ci", {"message": "Not Found"}, status=404)
    seed_api.add("GET", "/repos/fitzyracing1/darkbot/git/refs/heads/try/fix-ci", {"message": "Not Found"}, status=404)
    seed_api.add("POST", "/repos/fitzyracing1/darkbot/git/refs", {"ref": "refs/heads/try/fix-ci"}, status=201)
    seed_api.add(
        "GET",
        "/repos/fitzyracing1/darkbot/contents/.github/workflows/publish.yml",
        __import__("json").loads(
            (__import__("pathlib").Path(__file__).parent / "fixtures/github/file_publish.yml.json").read_text()
        ),
    )
    seed_api.add(
        "PUT",
        "/repos/fitzyracing1/darkbot/contents/.github/workflows/publish.yml",
        {"content": "ok"},
        status=200,
    )

    client = seed_api.client()
    plan = plan_try(client, "octo/darkbot")
    result = execute_plan(client, plan, max_wait=0)
    assert result["execute"] is True
    assert result["will_open_upstream_pr"] is False
    methods_paths = [(m, p) for m, p, _b in seed_api.calls]
    assert ("POST", "/repos/octo/darkbot/forks") in methods_paths
    assert ("POST", "/repos/fitzyracing1/darkbot/git/refs") in methods_paths
    assert ("PUT", "/repos/fitzyracing1/darkbot/contents/.github/workflows/publish.yml") in methods_paths
    assert not any("/pulls" in p for m, p in methods_paths if m in {"POST", "PUT", "PATCH"})


def test_open_upstream_pr_is_hard_refused():
    with pytest.raises(DarkrigError, match="never open an upstream pull request"):
        open_upstream_pull_request("octo/darkbot")
    assert "never" in UPSTREAM_PR_FORBIDDEN
