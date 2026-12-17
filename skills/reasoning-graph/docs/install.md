# Reasoning Graph CLI Setup

The CLI ships inside this skill (`cli/`), so the commands always match these docs. Nothing to install beyond `uv` 0.9 or newer:

```bash
uv run "$REASONING_GRAPH_SKILL/scripts/run.py" --help
```

`REASONING_GRAPH_SKILL` is the absolute directory containing `SKILL.md`. uv builds the environment in its own cache and leaves the skill directory untouched; it fetches Python 3.11+ if none is installed.

Troubleshooting:

- The first run downloads `jsonschema`, so it needs network access once. Later runs work offline until the uv cache is cleaned.
- `UV_PYTHON` overrides the script's Python requirement. If it names a version below 3.11, the run fails to resolve; unset it for this command.
- Run the script by its real path inside the skill. A symlink to `run.py` alone breaks the relative path to `cli/`; a symlink to the whole skill directory is fine.

In a repository checkout, developers can run `uv run reasoning-graph ...` from the repository root instead.
