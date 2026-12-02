from hlkpipe.cachekey import environment_key


def key(campaign):
    return environment_key(campaign.pools[0], campaign.profile["id"])


def test_key_is_stable(make_campaign):
    assert key(make_campaign()) == key(make_campaign())


def test_profile_changes_key(make_campaign):
    a = make_campaign()
    b = make_campaign({"campaign.profile": "whql", "drivers.xentools.signing": "release",
                       "run.manual_tests": "wait"})
    assert key(a) != key(b)


def test_flavor_content_changes_key(make_campaign, repo):
    import yaml
    before = key(make_campaign())
    path = repo.root / "flavors" / "ws2025-core-uefi.yaml"
    data = yaml.safe_load(path.read_text())
    data["base_image"]["version"] = "2026.12"
    path.write_text(yaml.safe_dump(data))
    assert key(make_campaign()) != before


def test_description_does_not_change_key(make_campaign, repo):
    import yaml
    before = key(make_campaign())
    path = repo.root / "flavors" / "ws2025-core-uefi.yaml"
    data = yaml.safe_load(path.read_text())
    data["description"] = "reworded"
    path.write_text(yaml.safe_dump(data))
    assert key(make_campaign()) == before


def test_drivers_and_playlist_do_not_change_key(make_campaign):
    a = make_campaign()
    b = make_campaign({"drivers.xentools.version": "9.9.9.9", "pools.0.playlist": "other.xml"})
    assert key(a) == key(b)


def test_client_set_changes_key(make_campaign):
    a = make_campaign()
    b = make_campaign({"pools.0.clients": [{"flavor": "ws2025-core-uefi@1", "role": "test"}]})
    assert key(a) != key(b)
