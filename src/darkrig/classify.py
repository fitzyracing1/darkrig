"""Heuristic failure classification from GitHub Actions logs.

These labels are best-effort. If logs are missing (they expire after ~90 days)
the class is "unknown".
"""

from __future__ import annotations

import re
from typing import Optional

# First match wins. Patterns are applied to a lowercased log excerpt.
RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "missing_secret",
        (
            "secret not found",
            "secrets are not available",
            "input required and not supplied",
            "missing credentials",
            "unauthorized",
            "403 forbidden: resource not accessible",
            "no credentials",
        ),
    ),
    (
        "dependency",
        (
            "could not find a version that satisfies",
            "error: could not install",
            "package not found",
            "npm err! 404",
            "npm error 404",
            "yarn error",
            "modulenotfounderror",
            "importerror: cannot import",
            "failed to resolve",
            "could not resolve dependencies",
            "error: failed to download",
            "pip install",
        ),
    ),
    (
        "lint",
        (
            "ruff check",
            "eslint",
            "flake8",
            "would reformat",
            "prettier",
            "lint failed",
            "linting failed",
        ),
    ),
    (
        "typecheck",
        (
            "mypy",
            "pyright",
            "tsc --noemit",
            "error ts",
            "type error",
            "typecheck failed",
        ),
    ),
    (
        "timeout",
        (
            "the operation was canceled: . was canceled",
            "exit code 124",
            "timed out",
            "timeout exceeded",
            "job exceeded the maximum time",
        ),
    ),
    (
        "environment",
        (
            "no space left on device",
            "the runner has received a shutdown signal",
            "runner image",
            "deprecated runner",
            "container start failed",
            "docker: command not found",
            "unable to find image",
        ),
    ),
    (
        "test_failure",
        (
            "assertionerror",
            "pytest",
            "tests failed",
            "test failed",
            "failed tests",
            "failures=",
            "===== failures =====",
            "failing tests",
            "jest",
            "error: test failed",
            "go test",
            "process completed with exit code 1",
        ),
    ),
]

UNKNOWN = "unknown"
CLASSES = [name for name, _ in RULES] + [UNKNOWN]


def classify_logs(text: Optional[str]) -> str:
    if not text or not text.strip():
        return UNKNOWN
    lowered = text.lower()
    if re.search(r"secret\b.{0,80}not found", lowered) or re.search(r"not found.{0,80}\bsecret", lowered):
        return "missing_secret"
    for name, needles in RULES:
        for needle in needles:
            if needle in lowered:
                return name
    if re.search(r"\b(fail|failed|failure)\b", lowered):
        return "test_failure"
    return UNKNOWN
