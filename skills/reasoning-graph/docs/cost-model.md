# Reasoning Graph Cost Model

Priors, likelihood ratios, defaults, and the belief the rendered view computes from them. Read the first section to author weights; the rest explains what a reader sees.

## Priors, likelihood ratios, and defaults

Write direct probabilities (`prior`) on claims and Bayesian likelihood ratios (`likelihood_ratio`) on evidence edges. Omit them unless the default is wrong.

| object | field | domain | default |
| --- | --- | --- | --- |
| `observation` | `prior` | `(0, 1)` | `0.95` |
| `hypothesis` (without premises) | `prior` | `(0, 1)` | `0.5` |
| `supports` edge | `likelihood_ratio` | `> 1` | `2` (`×2`) |
| `contradicts` edge | `likelihood_ratio` | `(0, 1)` | `0.5` (`÷2`) |

The likelihood ratio `P(E|H) / P(E|¬H)` is defined in `../SKILL.md`. An edge drawn from an observation that every rival explains lifts every claim it touches: a default `supports` edge (`2`) to each of two rivals shows both at 67%, where no edge leaves both at 50%.

- A claim with no `prior` takes its default, unless it is deduced: it has premises (`premise_of` edges) or a premise group (choosing the edge, `../SKILL.md`). A deduced claim takes their joint belief and adds nothing of its own: a hypothesis at `prior: 0.7` that is a candidate's only premise gives the candidate belief `0.7`, not `0.35`. `record` rejects a `prior` on a deduced claim.
- Goals, constraints, and tests carry no `prior`. Neither do `premise_of`, `yields`, `requires`, `prompts`, `answers`, and `rules_out` edges carry a `likelihood_ratio`; a test has no belief, so `yields` moves none.
- Certainty (`1`) and impossibility (`0`) are rejected because they produce infinite log-odds that freeze updates. An observation that settles a claim as false takes a `rules_out` edge instead (below).
- The removed fields `score`, `confidence`, `probability`, and `posterior` on nodes and `score` and `likelihood` on edges are rejected, not converted.

Belief is computed only when the graph is rendered, for the reader. The state stores none, a state or patch carrying `belief` is rejected, and the workflow commands (`record`, `refresh`, `audit`) print none: an agent that sees a belief tunes weights until the number moves. `html` and `mermaid` render it for readers, including the pre-claim reviewer (`review.md`), who never edits the graph.

Beliefs of rival claims are not normalised: a rival list is rarely complete, so normalising would let the last one standing win by elimination. List rivals that cannot both hold in an exclusive set (`../SKILL.md`). Each member keeps its own belief; the page flags a set with two members above 50%, which exclusive claims cannot both be, whether or not the set is complete. A `test` is a procedure, not a claim: record its outcome as a separate `observation` node.

### Notes on edges

An edge takes an optional `note`, the same field nodes have. Nothing forces one: most links are plain from the two node texts. Write a note when `likelihood_ratio` departs from the default, so a reader can check the weight, or when the link is not obvious.

```json
{"from": "O1", "to": "H1", "type": "supports", "likelihood_ratio": 5, "note": "Only the token server writes this log line."}
```

The removed `reasoning` field is rejected.

### Belief computation

Belief is computed in cost space, where a probability `P` has cost `-ln(P)`:

```txt
local_probability = prior or default for a claim without premises, or 1 for a deduced claim, which takes no prior
base_truth_cost(target) = -ln(local_probability) + sum(effective_truth_cost(ungrouped premises via premise_of)) + sum(-ln(premise group joint_probability))
base_odds = P_base / (1 - P_base)
updated_odds = base_odds * product(ungrouped supports/contradicts likelihood_ratios) * product(supports/contradicts group likelihood_ratios)
effective_truth_cost = -ln(updated_odds / (1 + updated_odds))
belief = exp(-effective_truth_cost)
```

Belief accumulates through the claim graph: premises multiply into the target node's belief, so premises `0.7` and `0.9` give `0.63`.

Graph labels show effective belief; node details show the authored prior beside it. See [belief display](rendering.md#belief-display).

### Evidence edges

- Every `supports` and `contradicts` edge updates its target, at its `likelihood_ratio` or at the default (`2` for `supports`, `0.5` for `contradicts`).
- Multiple evidence edges multiply in odds space: a default hypothesis (`0.5`) with two default supports (`2`, `2`) has odds `1 * 2 * 2` and belief `0.8`.
- The edge `likelihood_ratio` already includes how reliable the source is. An observation's own `prior` contributes through `premise_of`; it does not dampen the observation's `supports`/`contradicts` edges.
- Evidence from a claim (a `hypothesis`) is only as strong as the claim: with source belief `b`, ratio `r` acts as `(1 - b) + b·r`, treating a false source as uninformative. A group with claim sources uses the product of their beliefs. `supports` from a claim that is not evidence-grounded (`SKILL.md`, answer checks) has no effect; `contradicts` always applies, scaled. Claim-sourced evidence is a truth dependency, so cycles through it are invalid.
- Correlated or overlapping evidence should be merged into one node or grouped (`schema/factors.md`), so it counts once. A group's `likelihood_ratio` replaces its members' updates: two grouped supports at `likelihood_ratio: 2` double the odds once, not twice.
- Premises that share a cause or overlap, so they hold or fail together, are grouped the same way; the group's `joint_probability` replaces their product.

`premise_of` and `supports` move belief in opposite ways as inputs pile up. Premises multiply: the first premise replaces the claim's default with the premise's belief; each further premise can only lower it. Evidence multiplies odds, so each added support raises it. Which one a link takes is the question under choosing the edge in `../SKILL.md`. The wrong one cuts a combined claim loose from its parts, above weak ones and below strong ones, or lowers a claim with every observation that confirms it.

Belief flows one way, from sources to targets: evidence on a claim never reaches its premises, so evidence into a claim with premises lifts it above them. That is right for a claim a test result proves and independent clues also support, since a misread result leaves the claim unproven, not false. It is wrong for a claim that entails its premises, such as a combined claim above one of its parts, so evidence goes on the part it bears on (`../SKILL.md`, choosing the edge); a restatement is merged into one node (`../SKILL.md`, one node per claim).

### Ruled-out claims

A `rules_out` edge from an observation caps its target's belief at `0.001`, rendered `<1%`, after premises and evidence are applied. It is a status, not a weight: the cap also covers every claim resting on the target as a premise, grouped or not, and applies after their own evidence, so neither stacked support nor a premise group lifts a ruled-out claim back. Its `supports` toward other claims count for almost nothing, since claim-sourced evidence is scaled by the source's belief. A ruled-out claim is never evidence-grounded, so `audit` fails an answer that names it; that reads the edge, not a belief. Only an observation can rule a claim out, so one wrong inference cannot veto another claim, and changing the edge to `contradicts` undoes a wrong rule-out.

`premise_of` is not an evidence update. It forms the target's base belief from the ungrouped premises and any premise groups. `supports`/`contradicts` then update that base belief.
