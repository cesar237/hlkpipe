# HLKPipe — condensed design

Full design document (with rationale and diagrams): "HLKPipe — Full design" on
claude.ai. Decision record: "HLKPipe — Design choices for HLK test environments".
This file is the working summary for the repo; keep it in sync when a decision
changes.

## Scope

- Devtest and WHQL release campaigns on XCP-ng.
- In scope: controller templates (consumed, built outside), test environments,
  driver deployment, preflight, test runs, result export, traceability.
- Out of scope: combining/signing/submitting HLKX, building drivers, non-HLK
  guest tests (xcp-ng-tests).

## Inputs

- **Config repo (`hlkpipe-config`)**, reviewed like code:
  `flavors/`, `controllers/`, `profiles/`, `extras/`, `steps/<id>/<version>/`,
  `playlists/`, `filters/`. Objects carry a `revision`; campaigns reference
  them as `id@revision` and the file at the pinned commit must match.
- **Campaign file**, outside the config repo (devtest: local, edited freely;
  release: stored with the release). Pins the repo commit, drivers (version,
  source, sha256, build, signing, install method), pools (controller,
  playlist, filters, targets, clients as flavor@rev + role), extras, run
  options. Every run archives the campaign file as run.

## Profiles

| | whql | devtest |
|---|---|---|
| Extras | refused | allowed |
| Driver signing | release only | any |
| Manual tests | wait | skip allowed |
| keep_for_debug | refused | allowed |

## Environment lifecycle (option A)

- Environment = one controller + its clients, on private networks, built,
  snapshotted (`ready`), locked and reverted as one unit.
- Cache key = sha256 over: key scheme, profile, controller definition, each
  client's name/role/flavor definition (description/changelog excluded).
  Drivers, extras, playlists and filters are NOT in the key.
- States: building → ready → in_use → (revert) → ready; broken → destroyed.
- Planner rules:

| Situation | Decision |
|---|---|
| reuse disabled | build |
| matching key, ready, unlocked | reuse (lock, revert) |
| matching key, locked, lock older than `timeouts.stale_lock` | reuse (break lock, lock, revert) |
| matching key, locked, fresh lock | blocked |
| matching key, only building/broken | rebuild (destroy, build) |
| no matching key | build |

## Campaign stages (after the environment is ensured)

DeployDrivers → InstallExtras (devtest, if listed) → Preflight → CreateProject
→ RunTests → ManualTests → ExportResults → RevertEnv (unless keep_for_debug)
→ UnlockEnv. Export always happens before the revert: reverting the controller
reverts its HLK database.

## Preflight (to implement with the executor)

Identity matches config; driver build/hash; same driver path on all targets;
Verifier off; no unexpected extras (whql: fail); clients registered, in pool,
Ready; telemetry prompt passed; network layout; controller reachable; time.

## Traceability

- On each VM: structured keys in XAPI other-config (and xenstore_data):
  environment id and key, role, flavor@rev, image version, controller@rev,
  profile, steps with versions, extras, last driver build.
- Each run: manifest (campaign as run, repo commit, HLKPipe version, env
  identities, driver hash, playlists/filters, preflight report, stage
  outcomes, HLKX + logs with hashes) and `events.jsonl`.

## Roadmap

1. **Now:** planner-only (this repo state).
2. **v1:** executor for one pool, `ws2025-core-uefi` test + support:
   env ensure (build + reuse), drivers, minimal preflight, one short playlist,
   HLKX export, events.jsonl, `run show --json`.
3. **Later, only if needed:** more flavors (Desktop, XSTDVGA, 2016 Core),
   full-screen TUI (Textual), `run diff`, AI skills over `--json`,
   notifications, controller build automation.

## Open decisions (deferred to the executor)

- Test runner: HLK Automation Tool (likely) vs own PowerShell on the HLK API.
- WHQL driver install: `driver.ps1` approach (likely) vs full xentools.msi.
- Exact keys recorded on VMs; config schema details for secrets.
