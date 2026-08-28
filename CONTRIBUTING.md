# Contributing

1. Keep code, public law packs, and private matters separate.
2. Add or update tests for every behavior change.
3. Validate packs, run routing evaluations, and inspect drift.
4. Do not refresh a baseline to hide an unexplained failure.
5. Prefer official primary sources and exact effective dates.
6. Mark incomplete branches as `scaffold` or `orientation`.
7. Keep generated indexes out of Git.

Run:

```bash
python -m unittest discover -s tests -v
lexctx --pack packs/czech validate
lexctx --pack packs/czech eval --file packs/czech/evals/routing.jsonl
lexctx --pack packs/czech drift --baseline packs/czech/baselines/current.json
```
