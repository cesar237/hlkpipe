"""Environment cache key.

Two environments are interchangeable exactly when their keys match. The key
covers everything that shapes an environment before any campaign step runs:
the controller definition, each client's flavor (base image, VM settings,
setup steps), the profile, and the key scheme itself. Driver builds, extras,
playlists and filters are applied per campaign after a revert, so they are
deliberately NOT in the key.
"""

from __future__ import annotations

import hashlib
import json

from .config import Pool, functional

KEY_SCHEME = 1


def environment_key(pool: Pool, profile_id: str) -> str:
    material = {
        "scheme": KEY_SCHEME,
        "profile": profile_id,
        "controller": functional(pool.controller),
        "clients": sorted(
            ({"name": c.name, "role": c.role, "flavor": functional(c.flavor)} for c in pool.clients),
            key=lambda c: c["name"],
        ),
    }
    canonical = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def environment_id(pool_id: str, key: str) -> str:
    return f"{pool_id}-{key[:10]}"
