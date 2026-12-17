# reasoning-graph

Python library and CLI for building, auditing, and rendering reasoning graphs.

The CLI ships inside the `reasoning-graph` skill. Agents run it through the skill's runner, `uv run <skill-dir>/scripts/run.py <command>`; see `../docs/install.md`.

## Common commands

```bash
run.py init --goal "Diagnose outage" -o state.json
run.py record state.json --patch patch.json
run.py audit state.json
run.py html state.json -o graph.html
run.py schema state
run.py schema patch
```

## Development

The test suite and dev environment live at the repository root, outside the shipped skill. From the root:

```bash
uv run --group dev pytest -q
```

Schemas are packaged with the CLI and exposed through the `schema` command. Emitted schemas are standalone; the patch schema bundles the state definitions it references.
