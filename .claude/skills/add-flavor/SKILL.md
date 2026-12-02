---
name: add-flavor
description: Add a new HLKPipe client flavor or change an existing one (base image, VM settings, setup steps), including revision bumps, cache-key impact and tests.
---

# Add or change a client flavor

A flavor = base autotest image + VM settings + ordered setup steps. It lives
in the config repo as `flavors/<id>.yaml` (in this repo: `examples/config-repo/flavors/`).

## Adding a flavor

1. Copy `examples/config-repo/flavors/ws2025-core-uefi.yaml` to
   `flavors/<id>.yaml`. Id pattern: `<os>-<edition>-<firmware>`, e.g.
   `ws2016-core-bios`, `ws2025-desktop-uefi`.
2. Set `revision: 1`, `base_image` (`os` must be listed in the target
   controller's `hlk.certifies`, or validation fails), `vm`, `steps`, and
   `profiles` (which profiles may use it).
3. Each step is `{id, version}`. If a step id is new, it needs a script under
   `steps/<id>/<version>/` in the config repo; ask the user for its content
   rather than inventing one.
4. Run `hlkpipe validate` with a campaign that references `<id>@1`.

## Changing a flavor

- Any functional change (base image, vm, steps, profiles) = **bump
  `revision`** and add a `changelog` entry. Campaigns referencing the old
  revision will fail validation until updated; that is intended.
- Functional changes change the environment cache key, so existing
  environments for that flavor will be rebuilt on next use. Mention this in
  your summary.
- `description` and `changelog` do NOT change the key.

## Tests

- If you change how flavors are validated or keyed, add tests in
  `tests/test_config.py` / `tests/test_cachekey.py`.
- `pytest -q` must pass.

## Do not

- Do not put driver installation or extras in a flavor: those are campaign
  steps applied after the revert.
- Do not make a flavor usable by `whql` if it installs test hacks.
