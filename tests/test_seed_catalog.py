from pathlib import Path

from darkrig.catalog import load
from darkrig.export import export_instances

SEED = Path(__file__).resolve().parents[1] / "examples" / "seed-catalog.yaml"


def test_seed_catalog_is_real_verified_failures():
    data = load(SEED)
    fixtures = data["fixtures"]
    assert len(fixtures) == 20
    repos = [fx["repo"] for fx in fixtures]
    assert len(set(repos)) == 20
    assert any(fx.get("is_bot") for fx in fixtures)
    assert any(not fx.get("is_bot") for fx in fixtures)
    required = {"id", "repo", "html_url", "default_branch", "head_sha", "last_run", "failure_class", "workflows"}
    for fx in fixtures:
        missing = required - set(fx)
        assert not missing, (fx.get("repo"), missing)
        assert fx["last_run"]["conclusion"] == "failure"
        assert fx["last_run"].get("id")
        assert fx["last_run"].get("html_url", "").startswith("https://github.com/")
    payload = export_instances(data)
    assert all(inst["gold_patch"] is None for inst in payload["instances"])
    assert len(payload["instances"]) == 20
