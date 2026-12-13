# Tests

```bash
python3 evals/run_checks.py        # 281 checks, offline, a few seconds
python3 evals/run_checks.py -v     # also prints each sample's detection and plan
```

- `projects/p_samples.py`: sample projects as dicts (path → contents) with what detection must find and what the plan must satisfy (hosts allowed or ruled out, budget, database, host-specific blockers, config files).
- `prices-test.json`: prices looked up on 13 Dec 2026, used only by the tests (dated to "today" at run time). Real runs look prices up live.
- `runs/dailydiff.md`: an example reply.

Fixes must work for other projects too, not just the case that failed. Add the failing pattern as a sample so it stays covered.
