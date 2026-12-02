"""Planner decisions, one test per rule in planner.py's docstring."""

from datetime import datetime, timedelta, timezone

import pytest

from hlkpipe.cachekey import environment_key
from hlkpipe.observed import Lock, Observed, ObservedEnv
from hlkpipe.planner import plan_campaign

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def campaign(make_campaign):
    return make_campaign()


def k(c):
    return environment_key(c.pools[0], c.profile["id"])


def env(c, state="ready", lock=None, key=None, ident="ws2025-existing"):
    return ObservedEnv(ident, "ws2025", key or k(c), "devtest", state, lock)


def plan(c, *envs, **kw):
    return plan_campaign(c, Observed(list(envs)), NOW, run_id="run-1", **kw).pools[0]


def kinds(pool_plan):
    return [a.kind for a in pool_plan.actions]


def test_nothing_exists_builds(campaign):
    p = plan(campaign)
    assert p.decision == "build"
    assert kinds(p)[0] == "LockEnv"
    assert "SnapshotEnv" in kinds(p) and "MarkReady" in kinds(p)


def test_ready_matching_env_is_reused(campaign):
    p = plan(campaign, env(campaign))
    assert p.decision == "reuse"
    assert p.env_id == "ws2025-existing"
    assert kinds(p)[:2] == ["LockEnv", "RevertEnv"]
    assert "CloneController" not in kinds(p)


def test_env_with_other_key_is_ignored(campaign):
    p = plan(campaign, env(campaign, key="f" * 64))
    assert p.decision == "build"


def test_fresh_lock_blocks(campaign):
    p = plan(campaign, env(campaign, "in_use", Lock("other-run", NOW - timedelta(hours=1))))
    assert p.decision == "blocked"
    assert p.actions == []


def test_stale_lock_is_broken_and_reused(campaign):
    p = plan(campaign, env(campaign, "in_use", Lock("dead-run", NOW - timedelta(hours=30))))
    assert p.decision == "reuse"
    assert kinds(p)[:3] == ["BreakLock", "LockEnv", "RevertEnv"]


def test_ready_env_preferred_over_locked_one(campaign):
    locked = env(campaign, "in_use", Lock("other", NOW), ident="ws2025-busy")
    free = env(campaign, "ready", ident="ws2025-free")
    p = plan(campaign, locked, free)
    assert p.decision == "reuse" and p.env_id == "ws2025-free"


@pytest.mark.parametrize("state", ["broken", "building"])
def test_unusable_matching_env_is_rebuilt(campaign, state):
    p = plan(campaign, env(campaign, state))
    assert p.decision == "rebuild"
    assert kinds(p)[0] == "DestroyEnv"
    assert "CloneController" in kinds(p)


def test_reuse_disabled_always_builds(make_campaign):
    c = make_campaign({"run.reuse_environments": False})
    p = plan(c, env(c))
    assert p.decision == "build"


def test_ensure_only_stops_after_environment(campaign):
    p = plan(campaign, ensure_only=True)
    assert "DeployDrivers" not in kinds(p)


def test_campaign_stages_in_order(campaign):
    ks = kinds(plan(campaign, env(campaign)))
    order = ["DeployDrivers", "Preflight", "CreateProject", "RunTests", "ManualTests", "ExportResults", "UnlockEnv"]
    assert [x for x in ks if x in order] == order


def test_export_before_reset(campaign):
    ks = kinds(plan(campaign, env(campaign)))
    assert ks.index("ExportResults") < len(ks) - 1 - ks[::-1].index("RevertEnv")


def test_extras_only_when_listed(make_campaign):
    assert "InstallExtras" not in kinds(plan(make_campaign()))
    c = make_campaign({"extras": [{"id": "ndprotfix@1"}]})
    assert "InstallExtras" in kinds(plan(c))


def test_keep_for_debug_skips_revert(make_campaign):
    c = make_campaign({"run.on_failure": "keep_for_debug"})
    ks = kinds(plan(c, env(c)))
    assert ks.count("RevertEnv") == 1          # only the revert at reuse time


def test_yaml_off_is_normalised(make_campaign):
    c = make_campaign({"drivers.verifier": False})
    deploy = next(a for a in plan(c).actions if a.kind == "DeployDrivers")
    assert deploy.params["verifier"] == "off"


def test_every_client_gets_its_flavor_steps(campaign):
    steps = [(a.params["vm"], a.params["step"]) for a in plan(campaign).actions if a.kind == "RunStep"]
    assert steps == [("test-1", "set-time"), ("test-1", "hlk-client-install"),
                     ("support-1", "set-time"), ("support-1", "hlk-client-install")]
