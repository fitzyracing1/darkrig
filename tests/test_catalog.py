from darkrig.catalog import fixture_id, get, load, save, upsert


def test_upsert_and_get(tmp_path):
    path = tmp_path / "catalog.yaml"
    data = load(path)
    assert data["fixtures"] == []
    upsert(data, {"id": "octo__darkbot", "repo": "octo/darkbot", "failure_class": "test_failure"})
    upsert(data, {"id": "octo__greenie", "repo": "octo/greenie"})
    upsert(data, {"id": "octo__darkbot", "repo": "octo/darkbot", "failure_class": "lint"})
    save(path, data)
    loaded = load(path)
    assert len(loaded["fixtures"]) == 2
    fx = get(loaded, "octo/darkbot")
    assert fx["failure_class"] == "lint"
    assert fixture_id("octo/darkbot") == "octo__darkbot"


def test_json_catalog(tmp_path):
    path = tmp_path / "catalog.json"
    data = load(path)
    upsert(data, {"id": "a__b", "repo": "a/b"})
    save(path, data)
    assert get(load(path), "a/b")["repo"] == "a/b"
