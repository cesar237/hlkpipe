import json
from pathlib import Path

from hlkpipe.cli import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ["examples/campaigns/devtest-ws2025.yaml", "--config-repo", "examples/config-repo"]


def run(capsys, monkeypatch, *args):
    monkeypatch.chdir(ROOT)
    code = main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_example_validates(capsys, monkeypatch):
    code, out, _ = run(capsys, monkeypatch, "validate", *EXAMPLE)
    assert code == 0 and out.startswith("ok:")


def test_example_plan_json(capsys, monkeypatch):
    code, out, _ = run(capsys, monkeypatch, "plan", *EXAMPLE, "--json", "--now", "2026-12-02T12:00:00+00:00")
    assert code == 0
    plan = json.loads(out)
    assert plan["pools"][0]["decision"] == "build"


def test_campaign_show_json(capsys, monkeypatch):
    code, out, _ = run(capsys, monkeypatch, "campaign", "show", *EXAMPLE, "--json")
    data = json.loads(out)
    assert code == 0 and len(data["pools"][0]["environment_key"]) == 64


def test_invalid_campaign_exits_2(capsys, monkeypatch, tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema: 1\ncampaign: {id: x, profile: devtest}\npools: []\n")
    code, _, err = run(capsys, monkeypatch, "validate", str(bad), "--config-repo", "examples/config-repo")
    assert code == 2 and "invalid campaign" in err
