"""Errors and exit codes. Tokens are never included in messages."""

from __future__ import annotations

from typing import Any, Optional

EXIT_OK, EXIT_FAIL, EXIT_ERROR = 0, 1, 2

# Hard rule: there is no code path that opens a pull request against upstream.
UPSTREAM_PR_FORBIDDEN = "darkrig will never open an upstream pull request"


class DarkrigError(Exception):
    """User-facing error (exit 2)."""


class AuthError(DarkrigError):
    """GITHUB_TOKEN is missing or rejected."""


class GitHubError(DarkrigError):
    def __init__(self, status: int, message: str, path: str) -> None:
        self.status = status
        self.path = path
        super().__init__(f"GitHub API {status} for {path}: {message}")


class JudgeFailed(Exception):
    """Fork CI is dark or fakegreen found a fake-green diff (exit 1)."""

    def __init__(self, message: str, verdict: Optional[dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.verdict = verdict or {}
