import os

import pytest

from darkrig.errors import AuthError, DarkrigError, UPSTREAM_PR_FORBIDDEN
from darkrig.github import GitHub, parse_repo, quote_segment, redact, token_from_env


def test_parse_repo():
    assert parse_repo("octo/darkbot") == ("octo", "darkbot")
    assert parse_repo("https://github.com/octo/darkbot.git") == ("octo", "darkbot")
    with pytest.raises(DarkrigError):
        parse_repo("not-a-repo")


def test_missing_token(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    with pytest.raises(AuthError, match="GITHUB_TOKEN"):
        token_from_env(required=True)


def test_redact_never_prints_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "secret-value-xyz")
    assert "secret-value-xyz" not in redact("token=secret-value-xyz")
    assert "[redacted]" in redact("token=secret-value-xyz")


def test_client_refuses_to_post_pulls():
    def transport(method, url, headers, body):
        raise AssertionError("should not reach the network")

    gh = GitHub("dummy", transport=transport, sleep=lambda _s: None)
    with pytest.raises(DarkrigError, match="never open an upstream pull request"):
        gh.post("/repos/octo/darkbot/pulls", body={"title": "nope"})
    assert "pull request" in UPSTREAM_PR_FORBIDDEN.lower()
    # token must not appear in the error
    err = DarkrigError.__new__(DarkrigError)
    assert "dummy" not in UPSTREAM_PR_FORBIDDEN


def test_quote_segment_encodes_slashes():
    assert quote_segment("release/kilted") == "release%2Fkilted"
    assert quote_segment("main") == "main"
