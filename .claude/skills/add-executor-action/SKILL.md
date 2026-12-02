---
name: add-executor-action
description: Implement how HLKPipe carries out a planner action on real infrastructure (XAPI via xapy, SSH, HLK API), behind interfaces, with fakes and tests. Only when the user has started the executor.
---

# Implement an executor action

Only do this when the user has explicitly started executor work. Until then
HLKPipe is planner-only.

## Architecture to follow

```
src/hlkpipe/executor/
  interfaces.py   Protocols: Hypervisor (XAPI), Guest (SSH), Hlk (HLK API on the controller)
  xapi.py         Hypervisor implemented with xapy bindings (vendored under src/hlkpipe/xapi_bindings/)
  ssh.py          Guest over SSH (Paramiko or AsyncSSH: ask the user before adding the dependency)
  hlk.py          Hlk: PowerShell sent over SSH to the controller
  fakes.py        In-memory fakes of the three interfaces, used by tests
  run.py          executes a Plan action by action, writes events.jsonl
```

- One handler per action kind: `handle_<ActionKind>(action, ctx)`. The
  handler only does what the action says; it never decides (that is the
  planner's job).
- Every handler is **idempotent**: running it twice leaves the same state
  (check before create, detach before destroy, etc.).
- Every handler emits events: `start`, `done` or `failed` with the action
  params, into `events.jsonl` (one JSON object per line: time, run, pool,
  stage, level, message, data).
- Pool and VM operations go through XAPI only. Never `xe` over SSH.
- Record identity keys on VMs in `other-config` with the `hlkpipe.` prefix.
- Credentials come from `env:NAME` references; never log them.

## Tests

1. Write the handler test against `fakes.py` first: given fake state, the
   handler produces the expected fake state and events; running it twice
   changes nothing more.
2. Add a crash test where relevant: the handler fails midway, a rerun
   finishes cleanly.
3. Real-infrastructure tests are integration tests, marked
   `@pytest.mark.integration`, skipped by default, run only when the user
   points them at a test pool.

## Do not

- Do not import executor code from `planner.py`, `cachekey.py` or `config.py`.
- Do not run anything against a real pool from a unit test.
