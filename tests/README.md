# reasoning-graph tests

- `cli/` — executable CLI contract tests, run through the root dev project (`uv run reasoning-graph ...`).
- `integration/` — broader driver, cost, and invariant tests.
- `fixtures/` — reusable JSON states, patches, and golden outputs.
- `scenarios/` — human/eval prompt packets for skill evaluation, not package tests.

The package itself lives in `skills/reasoning-graph/cli/` and ships with the skill; tests stay here so the installed skill carries none of them. From the repository root:

```bash
uv run --group dev pytest -q
uv run reasoning-graph audit tests/fixtures/valid/reasoning-graph-strict-good.json
```

## Prior and likelihood-ratio fixtures

Claims take an optional `prior` in `(0, 1)` (default `0.95` for observations, `0.5` for hypotheses) and evidence edges take an optional Bayesian `likelihood_ratio` (`> 1` for `supports`, default `2`; in `(0, 1)` for `contradicts`, default `0.5`). Correlation groups take `joint_probability` for `premise_of` and `likelihood_ratio` for `supports`/`contradicts`. Belief is computed from the graph when it is rendered and is never stored. Goal, constraint, and test nodes carry no prior, and deduced claims (`premise_of` targets) carry no prior. The removed `score`, `confidence`, `probability`, `posterior`, `likelihood`, and `belief` fields appear only in rejection tests.

A claim without a prior takes its type default unless premises give it a belief; fixtures write weights only where the default is wrong. Tests cover the defaults, domain validation, recalculation without writeback, and atomic rejection of invalid inputs.
