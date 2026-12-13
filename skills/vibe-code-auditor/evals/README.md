# Tests

```bash
python3 evals/run_checks.py        # 320 checks, about a minute, no network needed
python3 evals/run_checks.py -v     # also prints every finding per project
```

- `projects/p_*.py`: the sample apps as Python dicts (file path → contents), with `EXPECT` (rule + file that must be found), `NOT_EXPECT` (rules that must stay silent), the audience and the expected verdict. `p_clean.py` holds three clean apps (no 🔴/🟡 allowed); `p_traps.py` holds code that looks risky but isn't.
- `fake_registry.py`: a local stand-in for PyPI and npm. Every name exists except the planted fakes; a few planted names are brand new.
- `runs/`: an example reply (`next-saas.md`) and the review that produced it.

Rules for changing the checks: a fix must work for other code too, not just the case that failed. Add the failing pattern to a sample app (or a new one) so it stays covered.
