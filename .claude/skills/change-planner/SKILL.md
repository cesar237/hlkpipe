---
name: change-planner
description: Change or add an HLKPipe planner rule (environment reuse, rebuild, locking, campaign stage order) safely, tests first, keeping the planner pure.
---

# Change a planner rule

`src/hlkpipe/planner.py` decides everything; it must stay pure (no I/O, no
clock, no XAPI/SSH). Its module docstring lists the environment rules, and
`docs/design.md` has the same table. All three must agree.

## Steps

1. **State the rule** in one line: situation → decision → actions. Check it
   against `docs/design.md`; if it changes a recorded decision, confirm with
   the user first.
2. **Write the test first** in `tests/test_planner.py`, named after the rule
   (`test_<situation>_<decision>`). Build observed state with the `env(...)`
   helper and plan with `plan(...)`. Assert the decision, the env id and the
   action kinds in order.
3. Run `pytest -q` and see the new test fail for the right reason.
4. Change `plan_environment` or `_campaign_stages`. Keep decisions in the
   order of the docstring table: first match wins.
5. Update the docstring table and the table in `docs/design.md`.
6. Run `pytest -q`; also run `hlkpipe plan` on the example, with and without
   `--observed examples/observed/one-ready-env.json`, and look at the output.

## Invariants to preserve

- A blocked pool has no actions.
- ExportResults always comes before the final RevertEnv.
- LockEnv is the first action on any environment the run will use; UnlockEnv
  the last.
- Drivers and extras come after the environment is ready/reverted, never in
  the build sequence.
- New action kinds: CamelCase verb + object, parameters JSON-serialisable,
  `env` always present. Add them to the action list in `docs/design.md` if
  user-visible.

## Do not

- Do not read the clock (`datetime.now`) in the planner; use `now`.
- Do not change `environment_key` from here; see the cache-key rule in CLAUDE.md.
