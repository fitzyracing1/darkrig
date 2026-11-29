from darkrig.discover import build_query, discover, looks_like_bot


def test_build_query_bots_and_stale():
    q = build_query(None, stale_days=30, bots=True)
    assert "topic:bot" in q
    assert "pushed:<" in q
    assert "is:public" in q


def test_looks_like_bot():
    assert looks_like_bot({"full_name": "octo/darkbot", "description": "", "topics": ["discord-bot"]})
    assert not looks_like_bot({"full_name": "octo/lib", "description": "a library", "topics": []})


def test_discover_keeps_only_latest_default_branch_failures(seed_api):
    hits = discover(seed_api.client(), query="dark CI", limit=10, with_logs=True, sleep=lambda _s: None)
    repos = [h["repo"] for h in hits]
    assert repos == ["octo/darkbot", "octo/stalebot"]
    dark = hits[0]
    assert dark["last_run"]["id"] == 11
    assert dark["last_run"]["conclusion"] == "failure"
    assert dark["is_bot"] is True
    assert dark["failure_class"] == "test_failure"
    assert dark["logs_available"] is True
    assert ".github/workflows/ci.yml" in dark["workflows"]


def test_discover_stale_and_bots_filters(seed_api):
    hits = discover(seed_api.client(), stale_days=365, bots=True, limit=10, sleep=lambda _s: None)
    assert [h["repo"] for h in hits] == ["octo/stalebot"]
