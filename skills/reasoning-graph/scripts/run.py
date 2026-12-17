# /// script
# requires-python = ">=3.11"
# dependencies = ["reasoning-graph"]
#
# [tool.uv.sources]
# reasoning-graph = { path = "../cli", editable = true }
# ///
"""Run the reasoning-graph CLI shipped in this skill: `uv run <skill-dir>/scripts/run.py <command>`.

The CLI ships beside the skill docs so the two never drift apart. uv keeps the
environment in its own cache; the editable source points it at this skill's
`cli/`, so an updated skill runs its new code on the next call. Script mode also
ignores any uv project, `.python-version`, or venv around the caller's cwd.
"""

import sys

# `npx skills` owns the installed skill dir and rewrites it on update, so the CLI
# must not leave `__pycache__` beside the source.
sys.dont_write_bytecode = True

from reasoning_graph.cli import main  # noqa: E402

sys.exit(main())
