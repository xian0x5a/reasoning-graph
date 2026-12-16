---
status: accepted
supersedes:
  - 0009-scores-are-a-five-step-scale-with-defaults.md
amends:
  - 0014-a-ruled-out-claim-is-a-status-not-a-weight.md
  - 0016-a-deduced-claim-carries-no-score.md
---

# Direct priors and likelihood ratios with defaults

## Context

ADR 0009 bundled three changes: omitting defaults (with optional `note`), keeping computed belief out of the state (ADR 0010), and encoding authored numbers as a 1–5 integer `score` mapped through two lookup tables (`0.1..0.9` for claims and `×1.2..×5` for evidence edges).

The first two changes delivered the real gains: defaults eliminated 86% of node weight writes and 54% of edge weight writes across 266 recorded states, and reader-only belief stopped score-tuning. The 1–5 encoding itself added friction without solving calibration:

- **Lookup-table indirection:** one overloaded field name (`score`) stood for two different mathematical units (probability on claims and premise groups, likelihood ratio on evidence edges), and the rendered page immediately translated it back into `%` and `×N`/`÷N` anyway.
- **Artificial tail caps:** the 0.9 ceiling on observations caused multi-observation `premise_of` chains to decay rapidly (`0.9⁴ = 66%`, `0.9⁷ = 48%`), even though agents in earlier decimal runs wrote `0.95` more often than `0.90` (1,583 vs. 1,065). The `0.1` floor blocked rare base rates, and the `×5`/`÷5` ceiling left a wide gap between moderate evidence and permanent `rules_out`.
- **Outdated guardrail assumptions:** stronger models work with probabilities and Bayesian likelihood ratios directly—in 259 pre-ADR-0009 states, agents wrote the right `likelihood_ratio` direction on all 3,463 of 3,463 evidence edges (and never once used the verbose `{if_target_true, if_target_false}` object). The one real failure mode in old runs was `prior: 1.0` (81 candidates), which produced `+∞` log-odds and prevented any `contradicts` edge from moving belief.

## Decision

Drop the 1–5 `score` encoding and accept direct probabilities and Bayesian likelihood ratios, keeping defaults and enforcing only mathematical and semantic invariants:

- **Claim prior (`prior`):** optional finite number strictly in `(0, 1)` on `observation` and `hypothesis` nodes without premises. Defaults when omitted: `observation` `0.95`, `hypothesis` `0.5`. Strictly excluding `0` and `1` prevents infinite log-odds while placing no arbitrary floor or ceiling on strong models.
- **Deduced claims (ADR 0016):** a claim with `premise_of` edges or a `premise_of` group still carries no `prior`; `record`, `refresh`, and `audit` reject one with the same actionable message naming `prior`.
- **Evidence edges (`likelihood_ratio`):** optional finite number on `supports` and `contradicts` edges, using the standard Bayesian likelihood ratio `P(E|H) / P(E|¬H)`:
  - `supports`: strictly `> 1`, default `2.0` (`×2`)
  - `contradicts`: strictly in `(0, 1)`, default `0.5` (`÷2`)
- **Correlation groups (`factors`):** replace `score` with the exact quantity the group represents:
  - `premise_of` groups require `joint_probability` strictly in `(0, 1)`
  - `supports`/`contradicts` groups require `likelihood_ratio` matching the member edges' direction (`> 1` or `(0, 1)`)
  - grouped edges still carry no `likelihood_ratio` of their own
- **Strong-contradiction mark (amending ADR 0014):** observation-sourced `contradicts` edges or groups at `likelihood_ratio <= 0.2` (`÷5` or stronger) are marked on the claim's node label and detail card with the strongest divisor (e.g. `÷5 by O6`, `÷10 by O6`). `rules_out` remains a separate status edge and still takes precedence.
- **Unchanged wins:** reader-only computed belief (ADR 0010), optional `note`, `rules_out` (ADR 0014), `exclusive_sets` (ADR 0015), and rejection of `likelihood` objects, `posterior`, `belief`, `confidence`, `probability`, and now `score` (with messages naming the replacement).
- **Numerical robustness:** claim-sourced evidence scaling (`(1 - b) + b·r`) is evaluated in log space so arbitrary finite ratios and zero source cost never raise domain or overflow errors.

## Consequences

- What the author writes (`prior`, `likelihood_ratio`, `joint_probability`), what the Bayesian walk computes, and what the rendered page shows (`Prior: 5%`, `×10`, `÷20`, `joint 85%`) match directly with no lookup table.
- Rare base rates (`0.001`), high-reliability observations (`0.95`–`0.999`), and strong non-deductive evidence (`×20`, `0.05`) are expressible without hitting artificial caps.
- `state.index.md` displays non-default authored inputs directly: `(prior 0.2)` on nodes, `(lr 5)` / `(lr 0.2)` on evidence edges, and `joint 0.85` / `lr 4` on groups.
- Old states carrying `score` fail validation with a message naming the replacement; historical benchmark states under `test-results/` stay as evidence and are not migrated.

## Considered

- **Bounded direct numbers with training-wheel caps (`prior ∈ [0.01, 0.99]`, `ratio ∈ [1.1, 20]`):** protects against extreme weights from weaker models, but imposes arbitrary ceilings as models improve. Strictly open `(0, 1)` and direction-consistent finite `likelihood_ratio` hold the mathematical invariants without arbitrary caps.
- **Positive-only `ratio > 1` on `contradicts` (with implicit reciprocal):** avoids direction errors, but departs from standard Bayesian `likelihood_ratio` and invites confusion between `0.2` and `5`. Historical data showed 0 direction errors in 3,463 edges, and validation catches any mistake immediately.
- **Keep 1–5 `score` with widened lookup tables:** lower churn, but preserves the overloaded `score` field and lookup-table indirection.
- **Restore `{if_target_true, if_target_false}` `likelihood` objects:** 0 of 3,463 historical edges used them; keeping one numeric field (`likelihood_ratio`) is simpler.
