"""Command line. Planner-only for now: nothing here changes any infrastructure.

  hlkpipe validate      CAMPAIGN --config-repo DIR
  hlkpipe campaign show CAMPAIGN --config-repo DIR [--json]
  hlkpipe plan          CAMPAIGN --config-repo DIR [--observed FILE] [--ensure-only] [--now ISO] [--json]

Exit codes: 0 ok, 1 plan has blocked pools, 2 invalid campaign or input.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from . import __version__
from .cachekey import environment_id, environment_key
from .config import ConfigError, ConfigRepo, resolve_campaign
from .observed import Observed
from .planner import plan_campaign


def _load(args):
    return resolve_campaign(args.campaign, ConfigRepo(args.config_repo))


def _print_warnings(warnings):
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)


def cmd_validate(args) -> int:
    c = _load(args)
    _print_warnings(c.warnings)
    print(f"ok: campaign {c.id}, profile {c.profile.get('id')}, {len(c.pools)} pool(s)")
    return 0


def cmd_campaign_show(args) -> int:
    c = _load(args)
    profile_id = c.profile.get("id", "")
    pools = []
    for p in c.pools:
        key = environment_key(p, profile_id)
        pools.append({
            "id": p.id,
            "controller": f"{p.controller['id']}@{p.controller['revision']}",
            "environment_key": key,
            "environment_id": environment_id(p.id, key),
            "playlist": p.playlist,
            "filters": p.filters,
            "clients": [{"name": cl.name, "role": cl.role,
                         "flavor": f"{cl.flavor['id']}@{cl.flavor['revision']}",
                         "base_image": cl.flavor.get("base_image", {})} for cl in p.clients],
            "extras": [f"{e['id']}@{e['revision']}" for e in p.extras],
        })
    out = {"campaign": c.raw["campaign"], "drivers": c.raw.get("drivers", {}), "pools": pools,
           "warnings": c.warnings}
    if args.json:
        print(json.dumps(out, indent=2, default=str))
        return 0
    _print_warnings(c.warnings)
    print(f"campaign {c.id}  ({c.raw['campaign'].get('kind', '?')}, profile {profile_id})")
    x = c.raw.get("drivers", {}).get("xentools", {})
    print(f"drivers  xentools {x.get('version')}  sha256 {str(x.get('sha256'))[:16]}  from {x.get('source')}")
    for p in pools:
        print(f"\npool {p['id']}  controller {p['controller']}")
        print(f"  environment {p['environment_id']}  key {p['environment_key'][:16]}…")
        for cl in p["clients"]:
            print(f"  {cl['name']:<10} {cl['role']:<8} {cl['flavor']}")
        if p["extras"]:
            print(f"  extras   {', '.join(p['extras'])}")
    return 0


def cmd_plan(args) -> int:
    c = _load(args)
    observed = Observed.from_file(args.observed) if args.observed else Observed.empty()
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    plan = plan_campaign(c, observed, now, run_id=args.run_id, ensure_only=args.ensure_only)
    if args.json:
        print(json.dumps(plan.to_dict(), indent=2, default=str))
    else:
        _print_warnings(plan.warnings)
        print(f"plan for {plan.campaign} (profile {plan.profile}) — dry run, nothing is executed")
        for p in plan.pools:
            print(f"\npool {p.pool}: {p.decision.upper()}  env {p.env_id}")
            print(f"  why: {p.reason}")
            for i, a in enumerate(p.actions, 1):
                print(f"  {i:>3}. {a.summary()}")
    return 1 if plan.blocked else 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="hlkpipe", description="HLKPipe (planner-only bootstrap)")
    ap.add_argument("--version", action="version", version=f"hlkpipe {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("campaign", help="campaign YAML file")
        p.add_argument("--config-repo", required=True, help="checkout of hlkpipe-config")

    p = sub.add_parser("validate", help="check a campaign against the config repo")
    common(p)
    p.set_defaults(func=cmd_validate)

    camp = sub.add_parser("campaign", help="campaign commands").add_subparsers(dest="sub", required=True)
    p = camp.add_parser("show", help="show a campaign fully resolved")
    common(p)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_campaign_show)

    p = sub.add_parser("plan", help="print the actions a run would take (dry run)")
    common(p)
    p.add_argument("--observed", help="JSON file describing existing environments")
    p.add_argument("--ensure-only", action="store_true", help="environment actions only")
    p.add_argument("--now", help="ISO timestamp to plan at (default: now, UTC)")
    p.add_argument("--run-id", help="run ID to use in lock actions")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_plan)
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as e:
        print("invalid campaign:", file=sys.stderr)
        for problem in e.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
