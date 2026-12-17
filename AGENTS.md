# AGENTS.md

## Scope

This repo contains the `reasoning-graph` skill and helper package.

## Layout

- Skill instructions and reference docs live under `skills/reasoning-graph/`.
- The Python package (source, schemas, CLI) lives under `skills/reasoning-graph/cli/` and ships with the skill; agents run it through `skills/reasoning-graph/scripts/run.py` (`uv run <skill-dir>/scripts/run.py <command>`).
- The installed skill dir is rewritten by `npx skills` on update, so nothing may write into it at runtime: keep the `uv_build` backend (setuptools writes egg-info into `src/`), and keep tests, lockfiles, and venvs out of `skills/reasoning-graph/`.
- The repo root is a dev-only uv project (`pyproject.toml`, `uv.lock`, `.venv`) that installs the skill's package editable.

## Tests

- Put CLI command tests under `tests/cli/` and broader driver/invariant tests under `tests/integration/`.
- Keep reusable JSON fixtures under `tests/fixtures/` when possible; keep human/eval prompt packets under `tests/scenarios/`.
- Run package checks with `uv run --group dev pytest -q` from the repo root.
- Do not add generated reports, HTML, Mermaid, or benchmark outputs to git; keep those under ignored `test-results/` or `/tmp`.
