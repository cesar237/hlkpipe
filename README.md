# HLKPipe

Build, check and reuse HLK test environments on XCP-ng, and run HLK campaigns
on them, for devtest and WHQL release testing.

**Status: planner-only bootstrap.** HLKPipe reads a campaign, validates it
against the config repo, computes environment cache keys and prints the plan a
run would carry out. It does not touch any infrastructure yet.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q

.venv/bin/hlkpipe validate      examples/campaigns/devtest-ws2025.yaml --config-repo examples/config-repo
.venv/bin/hlkpipe campaign show examples/campaigns/devtest-ws2025.yaml --config-repo examples/config-repo
.venv/bin/hlkpipe plan          examples/campaigns/devtest-ws2025.yaml --config-repo examples/config-repo
```

To see a reuse plan, copy the environment key printed by `campaign show` into
`examples/observed/one-ready-env.json`, then:

```bash
.venv/bin/hlkpipe plan examples/campaigns/devtest-ws2025.yaml --config-repo examples/config-repo \
    --observed examples/observed/one-ready-env.json
```

All data commands accept `--json`.

## Repository

| Path | What |
|---|---|
| `src/hlkpipe/` | config loading and validation, cache key, planner, CLI |
| `tests/` | pytest suite |
| `examples/config-repo/` | sample `hlkpipe-config`: flavors, controllers, profiles, extras |
| `examples/campaigns/` | sample campaign files |
| `scripts/vhlk-provider/` | standalone script that puts VHLK disks on an SR, run in a Debian VM |
| `docs/design.md` | condensed design and decisions |
| `CLAUDE.md`, `.claude/skills/` | instructions and task guides for Claude Code |

## Working with Claude Code

Open the repo with Claude Code; it reads `CLAUDE.md` automatically. Task
guides live in `.claude/skills/` (`add-flavor`, `change-planner`,
`change-config-schema`, `add-executor-action`, `review-change`).
