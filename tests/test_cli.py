import pytest

import json

from darkrig.cli import main
from darkrig.catalog import load, upsert, save


def test_help_and_version():
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0


def test_list_and_export_offline(tmp_path, capsys, monkeypatch):
    catalog = tmp_path / "catalog.yaml"
    data = load(catalog)
    upsert(data, {"id": "octo__darkbot", "repo": "octo/darkbot", "last_run": {"conclusion": "failure", "html_url": "http://run"}, "failure_class": "test_failure", "is_bot": True, "default_branch": "main", "head_sha": "aaa1111"})
    save(catalog, data)
    assert main(["--catalog", str(catalog), "list"]) == 0
    out = capsys.readouterr().out
    assert "octo/darkbot" in out
    out_file = tmp_path / "eval.json"
    assert main(["--catalog", str(catalog), "export", "--out", str(out_file)]) == 0
    payload = json.loads(out_file.read_text())
    assert payload["instances"][0]["gold_patch"] is None


def test_discover_uses_injected_client(tmp_path, seed_api, monkeypatch, capsys):
    import darkrig.cli as cli

    monkeypatch.setattr(cli, "_gh", lambda required=True: seed_api.client())
    catalog = tmp_path / "c.yaml"
    code = main(["--catalog", str(catalog), "discover", "--query", "anything", "--write"])
    assert code == 0
    out = capsys.readouterr().out
    assert "octo/darkbot" in out
    assert "octo/greenie" not in out
    saved = load(catalog)
    assert any(f["repo"] == "octo/darkbot" for f in saved["fixtures"])


def test_try_without_execute_does_not_mutate(seed_api, monkeypatch, capsys):
    import darkrig.cli as cli

    monkeypatch.setattr(cli, "_gh", lambda required=True: seed_api.client())
    code = main(["try", "octo/darkbot"])
    assert code == 0
    captured = capsys.readouterr()
    assert "dry run" in (captured.out + captured.err)
    assert not any(m in {"POST", "PUT", "PATCH"} for m, _p, _b in seed_api.calls)


def test_judge_cli_exit_codes(api, monkeypatch, capsys):
    import darkrig.cli as cli
    from tests.test_judge import _fork_api

    _fork_api(api, "runs_fork_success.json")
    monkeypatch.setattr(cli, "_gh", lambda required=True: api.client())

    def runner(*_a, **_k):
        from types import SimpleNamespace
        return SimpleNamespace(returncode=0, stdout="clean", stderr="")

    monkeypatch.setattr("darkrig.judge.subprocess.run", runner)
    monkeypatch.setattr("darkrig.judge.shutil.which", lambda _n: "/usr/bin/npx")
    assert main(["judge", "fitzyracing1/darkbot", "--branch", "try/fix-ci"]) == 0
