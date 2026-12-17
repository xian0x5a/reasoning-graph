# reasoning-graph

An agent skill that makes the agent keep its reasoning as a graph: what it saw, what it suspects, what it tested, and which answer it claims.

Use it for tasks where a linear chain of thought drifts: puzzles, root-cause analysis, ambiguous debugging, planning under uncertainty.

![The live state.html view: the claimed answer passes its checks, backed by quoted evidence, with its rivals and weak spots listed](docs/images/state-html-case.png)

## Install

```bash
npx skills add xian0x5a/reasoning-graph
```

Requires [uv](https://docs.astral.sh/uv/) 0.9 or newer on `PATH`. The CLI ships inside the skill, so there is nothing else to install.

## How it works

The graph does three jobs. It does not plan the work; the agent solves the problem its own way and keeps the record.

**1. Memory.** The agent writes what each step produced into `state.json`:

- `observation`: a fact, with its `source` and a verbatim `quote`
- `hypothesis`: a claim not yet established; one with an `answers` edge to the goal is a candidate answer
- `test`: a check that would settle a claim, then its result

Edges say how they relate: `supports`, `contradicts`, `rules_out`, `premise_of`, `yields`, `prompts`, `requires`, `answers`.

After a context reset, the agent rereads `state.index.md`: one line per node and edge, with open work on top.

**2. Answer check.** The agent names its answer, then runs `audit`. The claim passes only when:

- the answer is a recorded candidate, grounded in observations rather than in priors
- every quote appears verbatim in the file its `source` names
- every test has a result, or a reason it was not run

If the user rejects the answer, the agent records the rejection as evidence and keeps working in the same graph.

**3. Progress view.** Every `record` refreshes `state.html`, so a human can follow along live. The agent writes direct probabilities (`prior`) on claims and Bayesian `likelihood_ratio` on evidence edges only where the default is wrong; the page turns them into a belief per claim, so a reader can see why one candidate outranks another and catch a weight that looks off. Belief is computed for the reader only: the state stores none and `audit` ignores it.

The page also draws the full graph. Focusing a candidate highlights the evidence it rests on:

![The audit graph with the answer H2 focused: its supporting observations, test, and hypothesis are highlighted, and the rival branches fade](docs/images/state-html-canvas.png)

## Usage

The agent drives the CLI through the skill's runner, `uv run <skill-dir>/scripts/run.py` (shortened to `run.py` below). A typical run:

```bash
run.py init --goal "Diagnose outage" -o state.json

# once per checkpoint: applies the patch, refreshes state.html and state.index.md
run.py record state.json --patch - <<'JSON'
{
  "nodes": [
    {"id": "O1", "type": "observation", "text": "Pump P2 restarted twice before the outage",
     "source": "maintenance.log line 40", "quote": "P2 restarted 02:10, 02:14"},
    {"id": "T1", "type": "test", "text": "Compare the outage start with the restart times"}
  ],
  "edges": [{"from": "O1", "to": "T1", "type": "prompts"}]
}
JSON

# read-only check of the graph, the quotes, and the claimed answer
run.py audit state.json
```

The full contract lives in [`skills/reasoning-graph/SKILL.md`](skills/reasoning-graph/SKILL.md). JSON Schemas ship with the CLI: `run.py schema state`, `run.py schema patch`.

## Development

Skill instructions live in `skills/reasoning-graph/`, with the Python package and CLI in `skills/reasoning-graph/cli/` so they ship together. Tests and the dev environment live at the repo root. From the repo root:

```bash
uv run reasoning-graph audit tests/fixtures/valid/reasoning-graph-strict-good.json
uv run --group dev pytest -q
```

To rebuild the README screenshots after a page change, run `uv run scripts/readme-images/render.py` (needs Google Chrome).
