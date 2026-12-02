"""The planner: campaign + observed state -> list of actions. Pure logic.

No I/O, no clock (the caller passes `now`), no XAPI. Every decision HLKPipe
makes about environments lives here, so it can be tested exhaustively without
infrastructure. The executor (not written yet) only carries actions out.

Decisions per pool (see docs/design.md, "Environment lifecycle"):

  reuse disabled                          -> build a new environment
  matching key, ready, unlocked           -> reuse: lock, revert to "ready"
  matching key, locked, lock stale        -> reuse: break lock, lock, revert
  matching key, locked, lock fresh        -> blocked (another run owns it)
  matching key, building/broken only      -> rebuild: destroy it, build
  no matching key                         -> build
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from .cachekey import environment_id, environment_key
from .config import Campaign, Pool, get, parse_duration
from .observed import Observed, ObservedEnv

DEFAULT_STALE_LOCK = timedelta(hours=24)
READY_SNAPSHOT = "ready"


@dataclass
class Action:
    kind: str
    params: dict = field(default_factory=dict)

    def summary(self) -> str:
        args = ", ".join(f"{k}={v}" for k, v in self.params.items() if not isinstance(v, (dict, list)))
        return f"{self.kind}({args})" if args else self.kind


@dataclass
class PoolPlan:
    pool: str
    key: str
    env_id: str | None
    decision: str          # reuse | build | rebuild | blocked
    reason: str
    actions: list[Action]


@dataclass
class Plan:
    campaign: str
    profile: str
    pools: list[PoolPlan]
    warnings: list[str]

    @property
    def blocked(self) -> bool:
        return any(p.decision == "blocked" for p in self.pools)

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- environment part

def _reuse(env: ObservedEnv, run_id: str, break_lock: bool) -> list[Action]:
    actions = []
    if break_lock:
        actions.append(Action("BreakLock", {"env": env.id, "held_by": env.lock.run if env.lock else ""}))
    actions += [
        Action("LockEnv", {"env": env.id, "run": run_id}),
        Action("RevertEnv", {"env": env.id, "snapshot": READY_SNAPSHOT}),
    ]
    return actions


def _build(pool: Pool, env_id: str, key: str, profile_id: str, run_id: str) -> list[Action]:
    actions = [
        Action("LockEnv", {"env": env_id, "run": run_id}),
        Action("CreateNetworks", {"env": env_id, "networks": ["management", "test"]}),
        Action("CloneController", {"env": env_id, "template": get(pool.controller, "xcpng.template_name"),
                                   "controller": f"{pool.controller['id']}@{pool.controller['revision']}"}),
        Action("StartVM", {"env": env_id, "vm": "controller"}),
        Action("WaitSSH", {"env": env_id, "vm": "controller"}),
    ]
    for c in pool.clients:
        flavor_ref = f"{c.flavor['id']}@{c.flavor['revision']}"
        actions += [
            Action("CloneClient", {"env": env_id, "vm": c.name, "role": c.role, "flavor": flavor_ref,
                                   "base_image": c.flavor.get("base_image", {}), "vm_settings": c.flavor.get("vm", {})}),
            Action("StartVM", {"env": env_id, "vm": c.name}),
            Action("WaitSSH", {"env": env_id, "vm": c.name}),
        ]
        for step in c.flavor.get("steps", []):
            actions.append(Action("RunStep", {"env": env_id, "vm": c.name,
                                              "step": step["id"], "version": step["version"]}))
    actions += [
        Action("RegisterClients", {"env": env_id, "hlk_pool": f"hlkpipe-{pool.id}",
                                   "clients": [c.name for c in pool.clients]}),
        Action("RecordIdentity", {"env": env_id, "key": key, "profile": profile_id}),
        Action("SnapshotEnv", {"env": env_id, "snapshot": READY_SNAPSHOT}),
        Action("MarkReady", {"env": env_id}),
    ]
    return actions


def plan_environment(pool: Pool, campaign: Campaign, observed: Observed,
                     now: datetime, run_id: str) -> PoolPlan:
    profile_id = campaign.profile.get("id", "")
    key = environment_key(pool, profile_id)
    new_id = environment_id(pool.id, key)

    if not campaign.run.get("reuse_environments", True):
        return PoolPlan(pool.id, key, new_id, "build", "environment reuse is disabled",
                        _build(pool, new_id, key, profile_id, run_id))

    stale_after = parse_duration(get(campaign.run, "timeouts.stale_lock", "24h"))
    matching = [e for e in observed.environments if e.pool == pool.id and e.key == key]

    for env in matching:
        if env.state == "ready" and env.lock is None:
            return PoolPlan(pool.id, key, env.id, "reuse", f"{env.id} is ready with a matching key",
                            _reuse(env, run_id, break_lock=False))

    for env in matching:
        if env.lock is not None and env.state in ("ready", "in_use"):
            age = now - env.lock.since
            if age > stale_after:
                return PoolPlan(pool.id, key, env.id, "reuse",
                                f"{env.id} has a stale lock from run {env.lock.run} ({age} old)",
                                _reuse(env, run_id, break_lock=True))
            return PoolPlan(pool.id, key, env.id, "blocked",
                            f"{env.id} is locked by run {env.lock.run} since {env.lock.since.isoformat()}", [])

    leftovers = [e for e in matching if e.state in ("building", "broken")]
    if leftovers:
        actions = [Action("DestroyEnv", {"env": e.id, "state": e.state}) for e in leftovers]
        actions += _build(pool, new_id, key, profile_id, run_id)
        return PoolPlan(pool.id, key, new_id, "rebuild",
                        "only unusable environments match: " + ", ".join(f"{e.id} ({e.state})" for e in leftovers),
                        actions)

    return PoolPlan(pool.id, key, new_id, "build", "no environment with a matching key",
                    _build(pool, new_id, key, profile_id, run_id))


# --------------------------------------------------------------------------- campaign part

def on_off(value) -> str:
    """YAML 1.1 reads a bare `off` as False: accept both spellings."""
    if isinstance(value, bool):
        return "on" if value else "off"
    return str(value)


def _campaign_stages(pool: Pool, campaign: Campaign, env_id: str) -> list[Action]:
    raw, run = campaign.raw, campaign.run
    clients = [c.name for c in pool.clients]
    actions = [
        Action("DeployDrivers", {"env": env_id, "clients": clients,
                                 "method": get(raw, "drivers.install", "msi"),
                                 "version": get(raw, "drivers.xentools.version"),
                                 "source": get(raw, "drivers.xentools.source"),
                                 "sha256": get(raw, "drivers.xentools.sha256"),
                                 "verifier": on_off(get(raw, "drivers.verifier", "off"))}),
    ]
    if pool.extras:
        actions.append(Action("InstallExtras", {"env": env_id, "clients": clients,
                                                "extras": [f"{e['id']}@{e['revision']}" for e in pool.extras]}))
    actions += [
        Action("Preflight", {"env": env_id, "profile": campaign.profile.get("id")}),
        Action("CreateProject", {"env": env_id, "playlist": pool.playlist, "filters": pool.filters,
                                 "targets": [t.get("hwid") for t in pool.targets]}),
        Action("RunTests", {"env": env_id, "timeout": get(run, "timeouts.tests", "24h")}),
        Action("ManualTests", {"env": env_id, "policy": run.get("manual_tests", "wait")}),
        Action("ExportResults", {"env": env_id, "archive": get(raw, "infrastructure.archive.base")}),
    ]
    if run.get("on_failure") != "keep_for_debug":
        actions.append(Action("RevertEnv", {"env": env_id, "snapshot": READY_SNAPSHOT}))
    actions.append(Action("UnlockEnv", {"env": env_id}))
    return actions


def plan_campaign(campaign: Campaign, observed: Observed, now: datetime,
                  run_id: str | None = None, ensure_only: bool = False) -> Plan:
    run_id = run_id or f"{campaign.id}-{now.strftime('%Y%m%dT%H%M%S')}"
    pools = []
    for pool in campaign.pools:
        pp = plan_environment(pool, campaign, observed, now, run_id)
        if not ensure_only and pp.decision != "blocked":
            pp.actions += _campaign_stages(pool, campaign, pp.env_id)
        pools.append(pp)
    return Plan(campaign.id, campaign.profile.get("id", ""), pools, list(campaign.warnings))
