# HLKPipe — instructions for Claude Code

HLKPipe builds, checks and reuses HLK test environments on XCP-ng and runs HLK
campaigns on them (devtest and WHQL release testing). Read `docs/design.md`
before any non-trivial change; it is the condensed design and the source of
truth for decisions already made.

## Current stage: planner-only bootstrap

- Implemented: config loading and validation, environment cache key, the
  planner, and a CLI that prints plans (`validate`, `campaign show`, `plan`).
- NOT implemented: the executor (XAPI, SSH, HLK API). Nothing in this repo may
  touch real infrastructure yet. Do not add code that does, unless the user
  explicitly asks to start the executor; then follow the
  `add-executor-action` skill.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'   # once
.venv/bin/pytest -q                                           # all tests, must stay green
.venv/bin/hlkpipe validate examples/campaigns/devtest-ws2025.yaml --config-repo examples/config-repo
.venv/bin/hlkpipe plan     examples/campaigns/devtest-ws2025.yaml --config-repo examples/config-repo
.venv/bin/hlkpipe plan ... --observed examples/observed/one-ready-env.json --json
```

Run `pytest -q` after every change and before saying a task is done.

## Layout

```
src/hlkpipe/config.py     campaign + config-repo loading, id@revision resolution, validation (all problems at once)
src/hlkpipe/cachekey.py   environment cache key (what makes two environments interchangeable)
src/hlkpipe/observed.py   what exists on XCP-ng, as the planner sees it (JSON file for now)
src/hlkpipe/planner.py    pure decisions: campaign + observed state + now -> actions
src/hlkpipe/cli.py        argparse CLI; every command has --json where it outputs data
tests/                    pytest; conftest.py builds a throwaway config repo from dicts
examples/config-repo/     sample hlkpipe-config (flavors, controllers, profiles, extras)
examples/campaigns/       sample campaign files (campaigns do NOT live in the config repo)
scripts/vhlk-provider/    standalone script run in the mhc-vhlk-provider VM; not part of the package
docs/design.md            condensed design and decisions
```

## Rules

1. **The planner stays pure.** No I/O, no clock, no XAPI/SSH in `planner.py`,
   `cachekey.py` or `config.py` validation logic. Time comes in as `now`.
   Anything that touches infrastructure belongs to the future executor, behind
   an interface, and receives actions from the planner.
2. **Tests first for decisions.** A new or changed planner rule gets a test in
   `tests/test_planner.py` named after the rule, written before the code.
3. **The cache key is a contract.** Changing what goes into
   `environment_key` invalidates every existing environment. Only do it on
   purpose, bump `KEY_SCHEME`, and say so in the change summary.
4. **Validation reports every problem at once** (append to `problems`, raise
   `ConfigError` at the end). Placeholders (`<...>`) are warnings, not errors.
5. **Profiles are the safety net for WHQL.** Never relax a `whql` rule (no
   extras, release signing, wait for manual tests, no keep_for_debug) without
   the user asking explicitly.
6. **Everything that outputs data has `--json`.** Humans get readable text,
   tools and AI skills get JSON. Keep JSON field names stable; if one must
   change, say so.
7. **Keep the scope small.** v1 is one pool, flavor `ws2025-core-uefi`
   (autotest images are Server Core). No TUI, no AI-facing features, no
   notifications until v1 runs end to end. Suggest, don't build, extras.
8. **Dependencies:** standard library + PyYAML. XAPI access will use xapy
   bindings (generated, vendored) when the executor starts; do not add other
   runtime dependencies without asking.
9. **Never commit secrets.** Credentials are references (`env:NAME`) in
   campaign files.

## Decisions already made (do not reopen without the user)

- Controller: VHLK per HLK version + one MDT task sequence (OpenSSH, accounts);
  exported once as an XCP-ng template `hlk-<version>-v<rev>`. VHLK disks come
  from `scripts/vhlk-provider` running in a Debian VM.
- Clients: clones of autotest images (OpenSSH and the usual work login are
  already there), configured by versioned scripts over SSH. MDT is not used
  for clients.
- Environment reuse (option A): controller + clients prepared ahead,
  snapshotted as a set ("ready"), reverted for each campaign. Drivers and
  extras are installed per campaign, after the revert.
- HLK client installed from the running controller's HLKInstall share; no
  saved copy of the installer.
- Pool control through XAPI only (no `xe` over SSH). Library: xapy for now.
- Tests: HLK Automation Tool is the likely runner; driver install: likely the
  `driver.ps1` approach. Both are deferred until the executor.
- Campaign files live outside the config repo; each run archives the campaign
  file as run.

## Skills in this repo

`.claude/skills/` holds task guides: `add-flavor`, `change-planner`,
`change-config-schema`, `add-executor-action`, `review-change`. Use the one that
matches the task before starting it.
