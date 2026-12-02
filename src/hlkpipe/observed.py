"""What exists on XCP-ng, as the planner sees it.

The planner never talks to XAPI. In planner-only mode the observed state comes
from a JSON file; later, the executor side fills the same structures from XAPI
(the keys HLKPipe records on each VM's other-config).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

STATES = {"building", "ready", "in_use", "broken"}


@dataclass(frozen=True)
class Lock:
    run: str
    since: datetime


@dataclass(frozen=True)
class ObservedEnv:
    id: str
    pool: str
    key: str
    profile: str
    state: str
    lock: Lock | None = None


@dataclass
class Observed:
    environments: list[ObservedEnv]

    @classmethod
    def empty(cls) -> "Observed":
        return cls([])

    @classmethod
    def from_dict(cls, data: dict) -> "Observed":
        envs = []
        for e in data.get("environments", []):
            if e["state"] not in STATES:
                raise ValueError(f"environment {e['id']}: unknown state {e['state']!r}")
            lock = e.get("lock")
            envs.append(ObservedEnv(
                id=e["id"], pool=e["pool"], key=e["key"], profile=e.get("profile", ""),
                state=e["state"],
                lock=Lock(lock["run"], datetime.fromisoformat(lock["since"])) if lock else None,
            ))
        return cls(envs)

    @classmethod
    def from_file(cls, path: Path | str) -> "Observed":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
