# Correlation groups

`factors` holds correlation groups: edges into one target that share a source, an observation, a latent cause, or a logical overlap. A group counts its edges once, at one combined probability or likelihood ratio, instead of multiplying them as independent evidence.

## Shape

For `supports` or `contradicts` groups:

```json
{"id": "F1", "edges": ["O1-H1", "O2-H1"], "likelihood_ratio": 3, "note": "Two log lines of the same failed request."}
```

For `premise_of` groups:

```json
{"id": "F2", "edges": ["O1-H1", "O2-H1"], "joint_probability": 0.85, "note": "Both readings come from one sensor."}
```

- `id` — unique group id.
- `edges` — two or more edges, each named by its ends as `from-to`. All share one type (`premise_of`, `supports`, or `contradicts`) and one target.
- `likelihood_ratio` — required for `supports`/`contradicts` groups (disallowed on `premise_of`): the combined likelihood ratio of the whole group (`> 1` for `supports`, in `(0, 1)` for `contradicts`).
- `joint_probability` — required for `premise_of` groups (disallowed on `supports`/`contradicts`): the joint probability in `(0, 1)` that all grouped premises hold.
- `note` — optional: why the edges depend on each other.

The edges carry the relation, the target, and the sources, so a group names none of them. A grouped edge carries no `likelihood_ratio` of its own; the group's weight is the one number.

## Example

Two log lines of one failed request support `H1`. Ungrouped, two default edges would double the odds twice. Grouped at `likelihood_ratio: 3`, they triple them once.

```json
{
  "edges": [
    {"from": "O1", "to": "H1", "type": "supports", "note": "A timeout at the gateway is more likely if the pool is exhausted."},
    {"from": "O2", "to": "H1", "type": "supports", "note": "The retry of that request timing out is the same signal again."}
  ],
  "factors": [
    {"id": "F1", "edges": ["O1-H1", "O2-H1"], "likelihood_ratio": 3, "note": "One request, logged twice."}
  ]
}
```

## Changing a group

A patch adds or replaces a group by `id`: to add an edge, send the whole group again with the longer `edges` list and the combined weight you now hold. `remove_factors` removes groups by id.

A group is never removed implicitly. Removing an edge or a node that a group still names fails validation, so remove or replace the group in the same patch.

## Validation

- `edges` lists at least two different ids, each of an existing edge.
- The edges share one type, which is `premise_of`, `supports`, or `contradicts`, and one target.
- An edge belongs to at most one group.
- A grouped edge has no `likelihood_ratio`.
- A `premise_of` group sets `joint_probability` in `(0, 1)` and not `likelihood_ratio`.
- A `supports`/`contradicts` group sets `likelihood_ratio` matching the edge direction (`> 1` or `(0, 1)`) and not `joint_probability`.
- The removed fields `score`, `relation`, `target`, `inputs`, `aggregation`, `reason`, and `effective_truth_cost` are rejected.
