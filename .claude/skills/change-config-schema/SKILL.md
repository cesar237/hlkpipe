---
name: change-config-schema
description: Add or change fields in HLKPipe campaign, flavor, controller, profile or extra files, with validation, schema versioning, examples and tests.
---

# Change the config schema

Files: campaign (`examples/campaigns/*.yaml`), and in the config repo
flavors, controllers, profiles, extras. All carry `schema: 1`. Loading and
validation are in `src/hlkpipe/config.py`.

## Steps

1. Decide whether the change is **compatible** (new optional field with a
   default) or **breaking** (renamed/removed field, new required field,
   changed meaning).
   - Compatible: keep `SCHEMA = 1`.
   - Breaking: ask the user before doing it; then bump `SCHEMA`, and make the
     loader refuse the old schema with a clear message.
2. Add validation in `resolve_campaign` (or the relevant loader): append
   readable messages to `problems` with the dotted path (`pools[0].clients[1].flavor: ...`);
   never raise on the first problem.
3. Secrets: only `env:NAME` references. Never accept an inline password field.
4. Update every example file under `examples/` so they still validate.
5. Update `docs/design.md` if the field is user-visible.
6. Tests in `tests/test_config.py`: one for the valid case, one per new
   error message. Use `make_campaign({"dotted.path": value})`.
7. If the field changes what an environment is (VM shape, image, steps),
   it must be part of the cache key: see CLAUDE.md rule 3 and
   `tests/test_cachekey.py`.
8. `pytest -q` and `hlkpipe validate` on the examples.

## YAML gotcha

YAML 1.1 turns bare `on/off/yes/no` into booleans. Accept both spellings in
code (see `planner.on_off`) and quote them in examples.
