from darkrig.classify import classify_logs


def test_test_failure_from_pytest_log():
    text = ( __import__("pathlib").Path(__file__).parent / "fixtures/github/logs_darkbot.txt").read_text()
    assert classify_logs(text) == "test_failure"


def test_missing_secret():
    assert classify_logs("Error: Secret FOO not found") == "missing_secret"


def test_dependency():
    assert classify_logs("ERROR: Could not find a version that satisfies the requirement foo") == "dependency"


def test_lint():
    assert classify_logs("ruff check failed\nE501 line too long") == "lint"


def test_unknown_when_empty():
    assert classify_logs("") == "unknown"
    assert classify_logs(None) == "unknown"
