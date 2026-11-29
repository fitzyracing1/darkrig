from darkrig.ingest import ingest


def test_ingest_snapshots_run_and_workflows(seed_api):
    fx = ingest(seed_api.client(), "octo/darkbot", with_logs=True)
    assert fx["repo"] == "octo/darkbot"
    assert fx["head_sha"].startswith("aaa111")
    assert fx["last_run"]["conclusion"] == "failure"
    assert fx["last_run"]["id"] == 11  # gone.yml success is ignored
    assert fx["failure_class"] == "test_failure"
    assert "publish.yml" in " ".join(fx["workflows"])
