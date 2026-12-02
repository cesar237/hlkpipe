---
name: review-change
description: Review a pending HLKPipe change against the project rules before calling it done (purity, cache key, WHQL safety, JSON stability, tests, docs).
---

# Review a change before it is done

Run through this list on the diff (`git diff`), then report findings briefly.

1. `pytest -q` passes. New behaviour has a test; a bug fix has a test that
   failed before the fix.
2. Planner purity: no `datetime.now`, file, network, subprocess or XAPI use in
   `planner.py`, `cachekey.py`, or validation logic in `config.py`.
3. Cache key: did anything that `environment_key` hashes change, or did the
   key material change? If yes: intended, `KEY_SCHEME` bumped, stated in the
   summary.
4. WHQL safety: no `whql` profile rule relaxed; no path where extras or a
   test-signed build reach a whql run.
5. JSON output: field names of `--json` outputs unchanged, or the change is
   called out.
6. Validation: new problems are appended, not raised one by one; messages
   name the dotted path.
7. Examples under `examples/` still validate (`hlkpipe validate`).
8. `docs/design.md` and the planner docstring table agree with the code.
9. Scope: nothing beyond the ask (no new dependency, no TUI/AI features, no
   executor code unless asked).
10. No secrets, no real hostnames or credentials in examples.
