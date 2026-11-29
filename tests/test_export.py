from darkrig.catalog import upsert
from darkrig.export import export_instances


def test_export_has_no_gold_patch_and_states_success_rule():
    catalog = {"version": 1, "fixtures": []}
    upsert(
        catalog,
        {
            "id": "octo__darkbot",
            "repo": "octo/darkbot",
            "html_url": "https://github.com/octo/darkbot",
            "head_sha": "aaa",
            "default_branch": "main",
            "failure_class": "test_failure",
            "last_run": {"conclusion": "failure", "html_url": "https://example/run/11"},
            "is_bot": True,
        },
    )
    payload = export_instances(catalog)
    assert payload["instances"][0]["gold_patch"] is None
    assert "fakegreen" in payload["success_rule"]
    assert "never open an upstream" in payload["note"]
    assert "octo/darkbot" in payload["instances"][0]["problem_statement"]
