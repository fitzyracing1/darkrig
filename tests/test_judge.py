from types import SimpleNamespace

import pytest

from darkrig.errors import JudgeFailed
from darkrig.judge import judge, run_fakegreen
from tests.conftest import load_json


def _fork_api(api, runs_name: str):
    api.add("GET", "/repos/fitzyracing1/darkbot", load_json("repo_fork_darkbot.json"))
    api.add("GET", "/repos/fitzyracing1/darkbot/branches/main", load_json("branch_fork_darkbot.json"))
    api.add("GET", "/repos/fitzyracing1/darkbot/contents/.github/workflows", load_json("workflows_darkbot.json"))
    api.add("GET", "/repos/fitzyracing1/darkbot/actions/runs", load_json(runs_name))
    api.add("GET", "/repos/fitzyracing1/darkbot/compare/main...try/fix-ci", load_json("compare_fix.json"))
    return api


def _runner(returncode: int, stdout: str = "", stderr: str = ""):
    def run(*_a, **_k):
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    return run


def test_judge_pass_when_lit_and_fakegreen_clean(api):
    _fork_api(api, "runs_fork_success.json")
    verdict = judge(
        api.client(),
        "fitzyracing1/darkbot",
        branch="try/fix-ci",
        runner=_runner(0, "fakegreen: clean\n"),
    )
    assert verdict["success"] is True
    assert verdict["lit"] is True
    assert verdict["fakegreen_clean"] is True


def test_judge_fails_when_fork_ci_is_dark(api):
    _fork_api(api, "runs_fork_failure.json")
    with pytest.raises(JudgeFailed) as exc:
        judge(
            api.client(),
            "fitzyracing1/darkbot",
            branch="try/fix-ci",
            runner=_runner(0, "clean"),
        )
    assert exc.value.verdict["lit"] is False
    assert "not success" in str(exc.value)


def test_judge_fails_when_fakegreen_flags_skipped_tests(api):
    _fork_api(api, "runs_fork_success.json")
    with pytest.raises(JudgeFailed) as exc:
        judge(
            api.client(),
            "octo/darkbot",
            fork="fitzyracing1/darkbot",
            branch="try/fix-ci",
            runner=_runner(1, "tests/test_app.py:12 high skipped test pytest.mark.skip\n"),
        )
    assert exc.value.verdict["lit"] is True
    assert exc.value.verdict["fakegreen_clean"] is False
    assert exc.value.verdict["fakegreen"]["findings"]


def test_run_fakegreen_usage_error():
    with pytest.raises(Exception, match="bad flags"):
        run_fakegreen("diff", runner=_runner(2, "", "bad flags"))
