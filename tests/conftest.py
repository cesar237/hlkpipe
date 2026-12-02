"""Test helpers: a throwaway config repo and campaign built from small dicts."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from hlkpipe.config import ConfigRepo, resolve_campaign

FLAVOR = {
    "schema": 1, "id": "ws2025-core-uefi", "revision": 1,
    "description": "test flavor",
    "base_image": {"source": "autotest", "name": "ws2025-core", "version": "2026.11",
                   "os": "windows-server-2025", "edition": "core"},
    "vm": {"firmware": "uefi", "vcpus": 4, "memory_gib": 8},
    "steps": [{"id": "set-time", "version": 1}, {"id": "hlk-client-install", "version": 1}],
    "profiles": ["whql", "devtest"],
}
CONTROLLER = {
    "schema": 1, "id": "hlk-24h2", "revision": 1,
    "xcpng": {"template_name": "hlk-24h2-v1"},
    "hlk": {"version": "24H2", "certifies": ["windows-server-2025"]},
}
PROFILES = {
    "whql": {"schema": 1, "id": "whql", "allow_extras": False, "require_release_signing": True,
             "manual_tests": "wait", "allow_keep_for_debug": False},
    "devtest": {"schema": 1, "id": "devtest", "allow_extras": True, "require_release_signing": False,
                "manual_tests": "skip", "allow_keep_for_debug": True},
}
EXTRA = {"schema": 1, "id": "ndprotfix", "revision": 1, "install": {"step": {"id": "install-ndprotfix", "version": 1}}}

CAMPAIGN = {
    "schema": 1,
    "campaign": {"id": "t", "kind": "devtest", "profile": "devtest"},
    "drivers": {"xentools": {"version": "9.4.0.1", "source": "nfs://nas/x.msi", "sha256": "ab" * 32,
                             "signing": "testsign"},
                "install": "per-driver", "verifier": "off"},
    "infrastructure": {"archive": {"base": "nfs://nas/runs"}},
    "pools": [{"id": "ws2025", "controller": "hlk-24h2@1", "playlist": "p.xml", "filters": "f.sql",
               "targets": [{"hwid": "XEN\\TEST"}],
               "clients": [{"flavor": "ws2025-core-uefi@1", "role": "test"},
                           {"flavor": "ws2025-core-uefi@1", "role": "support"}]}],
    "extras": [],
    "run": {"reuse_environments": True, "timeouts": {"stale_lock": "24h", "tests": "12h"},
            "manual_tests": "skip"},
}


def write_yaml(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


@pytest.fixture
def repo(tmp_path) -> ConfigRepo:
    root = tmp_path / "config-repo"
    write_yaml(root / "flavors" / "ws2025-core-uefi.yaml", FLAVOR)
    write_yaml(root / "controllers" / "hlk-24h2.yaml", CONTROLLER)
    write_yaml(root / "extras" / "ndprotfix.yaml", EXTRA)
    for name, p in PROFILES.items():
        write_yaml(root / "profiles" / f"{name}.yaml", p)
    return ConfigRepo(root)


@pytest.fixture
def make_campaign(tmp_path, repo):
    """make_campaign(**changes) -> resolved Campaign; changes are applied with set_path."""
    def _make(changes: dict | None = None, raw: dict | None = None):
        data = copy.deepcopy(raw if raw is not None else CAMPAIGN)
        for dotted, value in (changes or {}).items():
            set_path(data, dotted, value)
        path = write_yaml(tmp_path / "campaign.yaml", data)
        return resolve_campaign(path, repo)
    return _make


def set_path(d: dict, dotted: str, value):
    parts = dotted.split(".")
    for p in parts[:-1]:
        d = d[int(p)] if isinstance(d, list) else d.setdefault(p, {})
    last = parts[-1]
    if isinstance(d, list):
        d[int(last)] = value
    else:
        d[last] = value
