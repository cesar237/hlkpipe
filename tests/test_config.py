import pytest

from hlkpipe.config import ConfigError, Ref, parse_duration


def problems_of(make_campaign, changes):
    with pytest.raises(ConfigError) as e:
        make_campaign(changes)
    return "\n".join(e.value.problems)


def test_valid_campaign_resolves(make_campaign):
    c = make_campaign()
    assert c.id == "t"
    assert [cl.name for cl in c.pools[0].clients] == ["test-1", "support-1"]


def test_ref_parsing():
    assert Ref.parse("ws2025-core-uefi@3") == Ref("ws2025-core-uefi", 3)
    with pytest.raises(ValueError):
        Ref.parse("ws2025-core-uefi")


@pytest.mark.parametrize("text,seconds", [("30m", 1800), ("3h", 10800), ("2d", 172800)])
def test_durations(text, seconds):
    assert parse_duration(text).total_seconds() == seconds


def test_unknown_flavor(make_campaign):
    assert "not found" in problems_of(make_campaign, {"pools.0.clients.0.flavor": "nope@1"})


def test_revision_mismatch(make_campaign):
    assert "revision 1" in problems_of(make_campaign, {"pools.0.clients.0.flavor": "ws2025-core-uefi@2"})


def test_pool_needs_a_test_client(make_campaign):
    msg = problems_of(make_campaign, {"pools.0.clients": [{"flavor": "ws2025-core-uefi@1", "role": "support"}]})
    assert "role 'test'" in msg


def test_whql_refuses_extras(make_campaign):
    msg = problems_of(make_campaign, {"campaign.profile": "whql", "drivers.xentools.signing": "release",
                                      "run.manual_tests": "wait",
                                      "extras": [{"id": "ndprotfix@1"}]})
    assert "allows no extras" in msg


def test_whql_requires_release_signing(make_campaign):
    msg = problems_of(make_campaign, {"campaign.profile": "whql", "run.manual_tests": "wait"})
    assert "requires 'release'" in msg


def test_whql_requires_waiting_for_manual_tests(make_campaign):
    msg = problems_of(make_campaign, {"campaign.profile": "whql", "drivers.xentools.signing": "release"})
    assert "run.manual_tests" in msg


def test_controller_must_certify_client_os(make_campaign, repo):
    import yaml
    path = repo.root / "controllers" / "hlk-24h2.yaml"
    data = yaml.safe_load(path.read_text())
    data["hlk"]["certifies"] = ["windows-server-2022"]
    path.write_text(yaml.safe_dump(data))
    assert "does not certify" in problems_of(make_campaign, {})


def test_all_problems_reported_together(make_campaign):
    msg = problems_of(make_campaign, {"pools.0.controller": "missing@1",
                                      "pools.0.clients.0.flavor": "missing@1",
                                      "drivers.xentools.sha256": ""})
    assert msg.count("\n") >= 2


def test_extras_attached_to_their_pools(make_campaign):
    c = make_campaign({"extras": [{"id": "ndprotfix@1", "pools": ["ws2025"]}]})
    assert [e["id"] for e in c.pools[0].extras] == ["ndprotfix"]


def test_placeholders_are_warnings(make_campaign):
    c = make_campaign({"drivers.xentools.sha256": "<sha256>"})
    assert any("drivers.xentools.sha256" in w for w in c.warnings)
