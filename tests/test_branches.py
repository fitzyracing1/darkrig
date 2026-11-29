from darkrig.branches import (
    discover_branches,
    is_candidate_branch,
    is_official_line,
    should_skip_branch,
    snapshot_branch,
)
from darkrig.catalog import fixture_id, fixtures_for, get, load, save, upsert
from darkrig.errors import DarkrigError
from darkrig.export import export_instances
from darkrig.ingest import ingest
from darkrig.try_cmd import format_plan, plan_try
import pytest

from darkrig.cli import main


def test_official_line_and_skip_filters():
    assert is_official_line("main")
    assert is_official_line("master")
    assert is_official_line("humble")
    assert is_official_line("lyrical")
    assert is_official_line("rolling")
    assert is_official_line("release/kilted")
    assert is_official_line("stable")
    assert is_official_line("beta/1")
    assert not is_official_line("feature/new-ik")
    assert not is_official_line("mergify/bp-humble")
    assert not is_official_line("release/")

    assert should_skip_branch("abi-test/rmw")
    assert should_skip_branch("abi-test")
    assert should_skip_branch("rcl-break")
    assert should_skip_branch("mergify/bp-humble")
    assert not should_skip_branch("mergify/bp-humble", include_mergify=True)
    assert not should_skip_branch("humble")
    assert not is_candidate_branch("feature/new-ik")
    assert not is_candidate_branch("abi-test/rmw")
    assert is_candidate_branch("mergify/bp-humble", include_mergify=True)
    assert not is_candidate_branch("mergify/bp-humble", include_mergify=False)


def test_fixture_id_keeps_default_branch_compat():
    assert fixture_id("octo/armbot") == "octo__armbot"
    assert fixture_id("octo/armbot", "main", default_branch="main") == "octo__armbot"
    assert fixture_id("octo/armbot", "foxy", default_branch="main") == "octo__armbot__foxy"
    assert fixture_id("octo/armbot", "release/kilted", default_branch="main") == "octo__armbot__release__kilted"


def test_ingest_default_branch_keeps_old_id(armbot_api):
    fx = ingest(armbot_api.client(), "octo/armbot", with_logs=False)
    assert fx["id"] == "octo__armbot"
    assert fx["branch"] == "main"
    assert fx["ci_state"] == "dark"
    assert fx["last_run"]["id"] == 21


def test_ingest_branch_is_repeatable_and_no_runs_is_distinct(armbot_api, tmp_path):
    client = armbot_api.client()
    main = ingest(client, "octo/armbot", branch="main", with_logs=False)
    foxy = ingest(client, "octo/armbot", branch="foxy", with_logs=False)
    kilted = ingest(client, "octo/armbot", branch="release/kilted", with_logs=False)
    assert main["id"] == "octo__armbot"
    assert foxy["id"] == "octo__armbot__foxy"
    assert foxy["ci_state"] == "no_runs"
    assert foxy["last_run"] is None
    assert foxy["branch"] == "foxy"
    assert kilted["id"] == "octo__armbot__release__kilted"
    assert kilted["ci_state"] == "dark"
    assert kilted["last_run"]["id"] == 23

    catalog = tmp_path / "catalog.yaml"
    data = load(catalog)
    for fx in (main, foxy, kilted):
        upsert(data, fx)
    save(catalog, data)
    loaded = load(catalog)
    assert get(loaded, "octo/armbot")["id"] == "octo__armbot"
    assert get(loaded, "octo/armbot", branch="foxy")["ci_state"] == "no_runs"
    assert get(loaded, "octo/armbot", branch="release/kilted")["id"] == "octo__armbot__release__kilted"
    assert get(loaded, "octo/armbot", branch="main")["id"] == "octo__armbot"
    assert {fx["ci_state"] for fx in fixtures_for(loaded, "octo/armbot")} == {"dark", "no_runs"}


def test_ingest_require_failure_rejects_no_runs(armbot_api):
    with pytest.raises(DarkrigError, match="no completed Actions run"):
        ingest(armbot_api.client(), "octo/armbot", branch="foxy", require_failure=True, with_logs=False)


def test_ingest_unknown_branch_errors(armbot_api):
    with pytest.raises(DarkrigError, match="has no branch"):
        ingest(armbot_api.client(), "octo/armbot", branch="does-not-exist", with_logs=False)


def test_discover_branches_skips_feature_piles_and_green_lines(armbot_api):
    hits = discover_branches(armbot_api.client(), "octo/armbot", with_logs=False, sleep=lambda _s: None)
    by_branch = {h["branch"]: h for h in hits}
    assert set(by_branch) == {"main", "foxy", "release/kilted"}
    assert by_branch["main"]["ci_state"] == "dark"
    assert by_branch["foxy"]["ci_state"] == "no_runs"
    assert by_branch["release/kilted"]["ci_state"] == "dark"
    # green official line, feature branches, abi-test, -break, mergify are out
    assert "humble" not in by_branch
    assert "feature/new-ik" not in by_branch
    assert "abi-test/rmw" not in by_branch
    assert "rcl-break" not in by_branch
    assert "mergify/bp-humble" not in by_branch


def test_discover_branches_include_mergify_and_max(armbot_api):
    hits = discover_branches(
        armbot_api.client(),
        "octo/armbot",
        include_mergify=True,
        with_logs=False,
        sleep=lambda _s: None,
    )
    assert "mergify/bp-humble" in {h["branch"] for h in hits}

    capped = discover_branches(
        armbot_api.client(),
        "octo/armbot",
        max_branches=1,
        with_logs=False,
        sleep=lambda _s: None,
    )
    # default branch is inspected first
    assert [h["branch"] for h in capped] == ["main"]


def test_discover_branches_cli(armbot_api, tmp_path, monkeypatch, capsys):
    import darkrig.cli as cli

    monkeypatch.setattr(cli, "_gh", lambda required=True: armbot_api.client())
    catalog = tmp_path / "c.yaml"
    code = main(
        [
            "--catalog",
            str(catalog),
            "discover",
            "--branches",
            "--repo",
            "octo/armbot",
            "--release-lines",
            "--max-branches",
            "20",
            "--write",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "octo/armbot" in out
    assert "no_runs" in out
    assert "release/kilted" in out
    saved = load(catalog)
    states = {fx["branch"]: fx["ci_state"] for fx in saved["fixtures"]}
    assert states["foxy"] == "no_runs"
    assert states["main"] == "dark"


def test_list_and_export_surface_no_runs(tmp_path, capsys):
    catalog = tmp_path / "catalog.yaml"
    data = load(catalog)
    upsert(
        data,
        {
            "id": "octo__armbot__foxy",
            "repo": "octo/armbot",
            "branch": "foxy",
            "default_branch": "main",
            "ci_state": "no_runs",
            "last_run": None,
            "head_sha": "ccc333d",
            "failure_class": None,
        },
    )
    upsert(
        data,
        {
            "id": "octo__armbot",
            "repo": "octo/armbot",
            "branch": "main",
            "default_branch": "main",
            "ci_state": "dark",
            "last_run": {"conclusion": "failure", "html_url": "https://example/run/21"},
            "head_sha": "aaa111b",
            "failure_class": "unknown",
        },
    )
    save(catalog, data)
    assert main(["--catalog", str(catalog), "list"]) == 0
    out = capsys.readouterr().out
    assert "[no_runs]" in out
    assert "[dark/unknown]" in out
    assert "foxy@" in out

    payload = export_instances(load(catalog))
    by_id = {i["instance_id"]: i for i in payload["instances"]}
    assert by_id["octo__armbot__foxy"]["ci_state"] == "no_runs"
    assert by_id["octo__armbot__foxy"]["branch"] == "foxy"
    assert "state=no_runs" in by_id["octo__armbot__foxy"]["problem_statement"]
    assert "branch main is dark" in by_id["octo__armbot"]["problem_statement"]


def test_try_base_branch_is_dry_run(armbot_api):
    plan = plan_try(armbot_api.client(), "octo/armbot", base_branch="humble")
    assert plan["base_branch"] == "humble"
    assert plan["base_sha"].startswith("bbb222")
    assert plan["default_branch"] == "main"
    assert plan["execute"] is False
    assert plan["will_open_upstream_pr"] is False
    text = format_plan(plan)
    assert "dry run" in text
    assert "base branch: humble" in text
    assert "humble @" in text
    mutating = [c for c in armbot_api.calls if c[0] in {"POST", "PUT", "PATCH", "DELETE"}]
    assert mutating == []


def test_try_base_branch_cli(armbot_api, monkeypatch, capsys):
    import darkrig.cli as cli

    monkeypatch.setattr(cli, "_gh", lambda required=True: armbot_api.client())
    code = main(["try", "octo/armbot", "--base-branch", "humble", "--topic", "ci"])
    assert code == 0
    out = capsys.readouterr().out
    assert "dry run" in out
    assert "humble" in out
    assert not any(m in {"POST", "PUT", "PATCH"} for m, _p, _b in armbot_api.calls)


def test_snapshot_branch_records_success_state(armbot_api):
    fx = snapshot_branch(armbot_api.client(), "octo", "armbot", "humble", with_logs=False)
    assert fx["ci_state"] == "success"
    assert fx["id"] == "octo__armbot__humble"
