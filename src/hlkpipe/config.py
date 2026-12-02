"""Load a campaign file, resolve its references in the config repo, and validate it.

A campaign names flavors and controllers as `id@revision`. The config repo holds
one file per flavor/controller/profile/extra, at its current revision; the
campaign pins the repo commit, so the file at that commit must carry the
revision the campaign asks for.

All problems are collected and reported together (ConfigError.problems), so a
person fixes a campaign in one pass instead of one error at a time.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml

SCHEMA = 1
ROLES = {"test", "support"}
# Fields that describe an object for people but do not change what gets built.
NON_FUNCTIONAL_FIELDS = {"description", "changelog"}


class ConfigError(Exception):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


@dataclass(frozen=True)
class Ref:
    id: str
    revision: int

    @classmethod
    def parse(cls, text: str) -> "Ref":
        m = re.fullmatch(r"([a-z0-9][a-z0-9._-]*)@(\d+)", str(text))
        if not m:
            raise ValueError(f"'{text}' is not an id@revision reference")
        return cls(m.group(1), int(m.group(2)))

    def __str__(self) -> str:
        return f"{self.id}@{self.revision}"


@dataclass
class Client:
    name: str          # unique in its pool: test-1, support-1, ...
    role: str
    flavor: dict


@dataclass
class Pool:
    id: str
    controller: dict
    playlist: str
    filters: str
    targets: list[dict]
    clients: list[Client]
    extras: list[dict] = field(default_factory=list)


@dataclass
class Campaign:
    raw: dict
    profile: dict
    pools: list[Pool]
    warnings: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.raw["campaign"]["id"]

    @property
    def run(self) -> dict:
        return self.raw.get("run", {})


# --------------------------------------------------------------------------- helpers

def load_yaml(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def parse_duration(text: str) -> timedelta:
    m = re.fullmatch(r"(\d+)\s*([smhd])", str(text).strip())
    if not m:
        raise ValueError(f"'{text}' is not a duration like 30m, 3h or 2d")
    n, unit = int(m.group(1)), m.group(2)
    units = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}
    return timedelta(**{units[unit]: n})


def get(d: dict, dotted: str, default=None):
    cur: Any = d
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def functional(obj: dict) -> dict:
    """The parts of a definition that affect what gets built."""
    return {k: v for k, v in obj.items() if k not in NON_FUNCTIONAL_FIELDS}


def find_placeholders(obj: Any, path: str = "") -> list[str]:
    """Paths whose value is still a <placeholder>."""
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            found += find_placeholders(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            found += find_placeholders(v, f"{path}[{i}]")
    elif isinstance(obj, str) and re.search(r"<[^<>]+>", obj):
        found.append(path)
    return found


# --------------------------------------------------------------------------- config repo

class ConfigRepo:
    KINDS = {"flavor": "flavors", "controller": "controllers", "profile": "profiles", "extra": "extras"}

    def __init__(self, root: Path | str):
        self.root = Path(root)

    def load(self, kind: str, ident: str) -> dict | None:
        path = self.root / self.KINDS[kind] / f"{ident}.yaml"
        if not path.exists():
            return None
        data = load_yaml(path) or {}
        data.setdefault("id", ident)
        return data

    def resolve(self, kind: str, ref_text: str, problems: list[str], where: str) -> dict | None:
        try:
            ref = Ref.parse(ref_text)
        except ValueError as e:
            problems.append(f"{where}: {e}")
            return None
        obj = self.load(kind, ref.id)
        if obj is None:
            problems.append(f"{where}: {kind} '{ref.id}' not found in {self.root / self.KINDS[kind]}")
            return None
        if obj.get("revision") != ref.revision:
            problems.append(f"{where}: {kind} '{ref.id}' is at revision {obj.get('revision')} "
                            f"in the config repo, the campaign asks for {ref.revision}")
            return None
        return obj

    def head(self) -> str | None:
        try:
            out = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"],
                                 capture_output=True, text=True, check=True)
            return out.stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None


# --------------------------------------------------------------------------- resolve + validate

def resolve_campaign(campaign_path: Path | str, repo: ConfigRepo) -> Campaign:
    raw = load_yaml(Path(campaign_path)) or {}
    problems: list[str] = []
    warnings: list[str] = []

    if raw.get("schema") != SCHEMA:
        problems.append(f"schema: expected {SCHEMA}, got {raw.get('schema')!r}")
    for key in ("campaign.id", "campaign.profile", "drivers.xentools.version",
                "drivers.xentools.source", "drivers.xentools.sha256"):
        if get(raw, key) in (None, ""):
            problems.append(f"{key}: required")

    profile = None
    if get(raw, "campaign.profile"):
        profile = repo.load("profile", raw["campaign"]["profile"])
        if profile is None:
            problems.append(f"campaign.profile: profile '{raw['campaign']['profile']}' not found")

    pools_raw = raw.get("pools") or []
    if not pools_raw:
        problems.append("pools: at least one pool is required")
    pool_ids = [p.get("id") for p in pools_raw]
    for dup in {i for i in pool_ids if pool_ids.count(i) > 1}:
        problems.append(f"pools: id '{dup}' is used more than once")

    pools: list[Pool] = []
    for i, p in enumerate(pools_raw):
        where = f"pools[{i}] ({p.get('id', '?')})"
        controller = repo.resolve("controller", p.get("controller", ""), problems, f"{where}.controller")
        clients: list[Client] = []
        counts: dict[str, int] = {}
        for j, c in enumerate(p.get("clients") or []):
            cw = f"{where}.clients[{j}]"
            role = c.get("role")
            if role not in ROLES:
                problems.append(f"{cw}.role: '{role}' is not one of {sorted(ROLES)}")
                continue
            flavor = repo.resolve("flavor", c.get("flavor", ""), problems, f"{cw}.flavor")
            if flavor is None:
                continue
            if profile and profile.get("id") not in (flavor.get("profiles") or []):
                problems.append(f"{cw}.flavor: '{flavor['id']}' is not allowed for profile '{profile['id']}'")
            os_name = get(flavor, "base_image.os")
            certifies = get(controller or {}, "hlk.certifies", []) or []
            if controller and os_name not in certifies:
                problems.append(f"{cw}.flavor: '{flavor['id']}' runs {os_name}, which controller "
                                f"'{controller['id']}' does not certify ({', '.join(certifies)})")
            counts[role] = counts.get(role, 0) + 1
            clients.append(Client(f"{role}-{counts[role]}", role, flavor))
        if not any(c.role == "test" for c in clients):
            problems.append(f"{where}.clients: at least one client with role 'test' is required")
        for key in ("playlist", "filters"):
            if not p.get(key):
                problems.append(f"{where}.{key}: required")
        if controller is not None:
            pools.append(Pool(p.get("id"), controller, p.get("playlist", ""), p.get("filters", ""),
                              p.get("targets") or [], clients))

    # Extras: only where the profile allows them; each resolves and names real pools.
    extras_raw = raw.get("extras") or []
    if extras_raw and profile and not profile.get("allow_extras"):
        problems.append(f"extras: profile '{profile['id']}' allows no extras, the campaign lists {len(extras_raw)}")
    for k, e in enumerate(extras_raw):
        extra = repo.resolve("extra", e.get("id", ""), problems, f"extras[{k}].id")
        targets = e.get("pools") or [p.id for p in pools]
        for pid in targets:
            if pid not in pool_ids:
                problems.append(f"extras[{k}].pools: no pool '{pid}'")
        if extra:
            for pool in pools:
                if pool.id in targets:
                    pool.extras.append(extra)

    # Profile rules.
    run = raw.get("run") or {}
    if profile:
        signing = get(raw, "drivers.xentools.signing")
        if profile.get("require_release_signing") and signing != "release":
            problems.append(f"drivers.xentools.signing: profile '{profile['id']}' requires 'release', got {signing!r}")
        if profile.get("manual_tests") == "wait" and run.get("manual_tests", "wait") != "wait":
            problems.append(f"run.manual_tests: profile '{profile['id']}' requires 'wait'")
        if run.get("on_failure") == "keep_for_debug" and not profile.get("allow_keep_for_debug"):
            problems.append(f"run.on_failure: profile '{profile['id']}' does not allow keep_for_debug")

    for name, value in (run.get("timeouts") or {}).items():
        try:
            parse_duration(value)
        except ValueError as e:
            problems.append(f"run.timeouts.{name}: {e}")

    # Pinned repo commit vs the checkout we read.
    ref = get(raw, "config_repo.ref")
    head = repo.head()
    if ref and head and not find_placeholders(ref) and not head.startswith(str(ref)):
        warnings.append(f"config_repo.ref is {ref} but {repo.root} is at {head[:12]}")
    for path in find_placeholders(raw):
        warnings.append(f"{path}: still a placeholder")

    if problems:
        raise ConfigError(problems)
    return Campaign(raw, profile or {}, pools, warnings)
