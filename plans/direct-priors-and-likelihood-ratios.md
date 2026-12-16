---
status: done
---

# Direct priors and likelihood ratios

## Goal

Replace the 1–5 `score` tier encoding with direct, minimally restricted probability and likelihood-ratio inputs (`prior`, `likelihood_ratio`, `joint_probability`), while preserving defaults, reader-only computed belief, `rules_out`, `exclusive_sets`, and no authored prior on deduced claims.

## Intention

The 1–5 lookup table in ADR 0009 was a guardrail for weaker models. Stronger models work directly with probabilities and odds natively, and the lookup table adds cognitive indirection (two hidden tables under one overloaded field `score`, immediately converted back to `%` and `×N`/`÷N` on the page) and artificial tail caps (`0.1` floor, `0.9` observation ceiling that decays `premise_of` chains, `×5`/`÷5` evidence cap).

Removing the lookup table while keeping only mathematical and semantic invariants (finite numbers, `0 < prior < 1`, `supports > 1`, `0 < contradicts < 1`) makes the contract simpler, direct, and robust without reintroducing the old failure modes (mandatory per-edge boilerplate, score tuning against stored belief, and `prior = 1.0` infinity locks).

## Scope & Constraints

In scope:

- **Claim prior (`prior`):** optional finite JSON number strictly in `(0, 1)` on `observation` and `hypothesis` nodes that have no `premise_of` premises. Defaults when omitted: `observation` `0.95`, `hypothesis` `0.5`. Disallowed on `goal`, `constraint`, `test`, and deduced claims (ADR 0016).
- **Evidence edge weight (`likelihood_ratio`):** optional finite JSON number on `supports` and `contradicts` edges. Strictly `> 1` for `supports` (default `2.0`) and strictly in `(0, 1)` for `contradicts` (default `0.5`). Disallowed on all other edge types.
- **Correlation groups (`factors`):** `premise_of` groups require `joint_probability` strictly in `(0, 1)` (no `likelihood_ratio`); `supports`/`contradicts` groups require `likelihood_ratio` matching the member edges' direction (`> 1` or `(0, 1)`, no `joint_probability`). Grouped evidence edges carry no `likelihood_ratio` of their own.
- **Removed fields:** reject `score` on nodes, edges, and factors (and keep `confidence`, `probability`, `posterior`, `belief`, `likelihood`, and old factor fields rejected) with messages naming the replacement.
- **Numerical robustness:** reject booleans and non-numeric strings; compute claim-sourced evidence scaling in log space (log-sum-exp) so extreme finite ratios and zero source cost never raise domain/overflow errors.
- **Rendering & index:**
  - Page and Mermaid continue showing whole-percent beliefs (`<1%`, `>99%`), `Prior: <pct>`, and edge weights (`×N`, `÷N`, `joint <pct>`), formatting ratios cleanly without scientific notation for ordinary magnitudes.
  - `strongest_challenges` flags observation-sourced `contradicts` edges/groups at `likelihood_ratio <= 0.2` (`÷5` or stronger), reporting the strongest (minimum `likelihood_ratio`, grouping ties) with its actual divisor (e.g. `÷10 by O6`). `rules_out` still takes precedence.
  - `state.index.md` shows non-default authored values directly: `(prior <n>)` on nodes, `(lr <n>)` on evidence edges, and `lr <n>` / `joint <n>` on factors.
- **Docs & ADRs:** update `SKILL.md`, `skills/reasoning-graph/docs/*`, `README.md`, `scripts/readme-images/example/patch.json`, and add ADR 0020 superseding ADR 0009 and amending ADRs 0014 and 0016.
- **Tests:** mechanical updates to incidental fixtures/tests, followed by an independent test-agent pass for the new contract and an independent peak-rung review.

Out of scope:

- Bringing back stored `belief`, `posterior`, `belief_threshold`, `{if_target_true, if_target_false}` objects, or edge `reasoning`.
- Migrating historical benchmark states under `test-results/`.
- Rebuilding README screenshots (requires Chrome; leave for a follow-up if desired).

## Work Plan

1. **Core math, validation, schema, views, and index (`packages/reasoning-graph/src/`):**
   - `costs.py`: replace 1–5 tables with `DEFAULT_CLAIM_PRIOR` (`observation: 0.95`, `hypothesis: 0.5`), `DEFAULT_EVIDENCE_RATIO` (`supports: 2.0`, `contradicts: 0.5`), `STRONG_CONTRADICTION_RATIO = 0.2`; add `require_probability`, `require_likelihood_ratio`, log-sum-exp claim scaling, clean ratio formatting, updated `EdgeGroup`, `strongest_challenges`, `edge_weight_label`, `node_prior`, `truth_inputs` (deduced-claim `prior` check), and removed-field errors for `score`.
   - `validation.py`: validate `prior` on nodes and `likelihood_ratio` on evidence edges; reject `score` with replacement hints.
   - `schemas/state.schema.json`: replace `score` definitions with `prior` (`(0, 1)`), edge `likelihood_ratio` (`> 1` for `supports`, `(0, 1)` for `contradicts`), and factor `joint_probability` / `likelihood_ratio`; forbid `score`.
   - `case.py`, `case_section.py`, `visual_factors.py`, `index.py`, `policy.py`: thread `weight` (`likelihood_ratio` / `joint_probability`) and `prior` through cleanly.
2. **Docs, examples, and ADR 0020:**
   - Add `docs/adr/0020-direct-priors-and-likelihood-ratios.md`; mark `0009` superseded and add amend notes to `0014` and `0016`.
   - Update `README.md`, `skills/reasoning-graph/SKILL.md`, `skills/reasoning-graph/docs/*.md`, `skills/reasoning-graph/docs/schema/*.md`, and `scripts/readme-images/example/patch.json`.
3. **Mechanical fixture updates & commit production changes:**
   - Update reusable fixtures and incidental `score` uses in existing tests only where mechanical rename/field replacement is needed, then commit production + doc + fixture changes cleanly before the independent test pass.
4. **Independent test agent pass:**
   - Brief a separate test agent (per `~/.agents/docs/verification.md`) to write/update contract, boundary, rendering, CLI, and numerical-robustness tests against the new specification, with proven-red verification.
5. **Independent review & fixes:**
   - Have a separate peak-rung reviewer audit production changes, docs, and tests together; fix any findings and run a single final test pass if gaps exist.
6. **Close plan and run full test suite.**

## Validation

- Full suite: `uv --project packages/reasoning-graph run --group dev pytest packages/reasoning-graph/tests/cli packages/reasoning-graph/tests/integration -q`
- CLI smoke checks: `init`, `record`, `refresh`, `audit`, `mermaid`, `html`, `html --offline`, `schema state`, `schema patch`.

## Progress

- [x] Branch `feat/direct-priors-and-ratios` created from `main` (`3a5826c`); baseline suite passes (503 passed, 141 subtests).
- [x] Core code & schema changes.
- [x] Docs, examples, and ADR 0020.
- [x] Independent test agent pass (570 passed, 141 subtests).
- [x] Independent review & fixes (Claude Fable 5.2 max: 0 blocking, 2 moderate, 5 minor code, 4 minor docs, 5 test gaps — all addressed; pre-existing follow-ups filed as issues #23 and #24).
- [x] Final verification & plan closed (591 passed, 143 subtests).

## Surprises & Discoveries

- Pre-existing `effective_log_likelihood_ratio` in `costs.py` computed `math.log1p(source_belief * math.expm1(log_lr))`, which raises `ValueError: math domain error` when `source_belief` underflows to `1.0` and `log_lr <= -37` (`expm1` rounds to `-1.0`), or overflows for large positive `log_lr`. Rewriting in log space with `log(-expm1(-c))` and `log_lr - c` eliminates both failure modes for arbitrary finite ratios.

## Decisions

| Decision | Reason | Rejected alternative |
|---|---|---|
| Strictly open interval `(0, 1)` for `prior` and `joint_probability` | Pure mathematical invariant: `0` and `1` produce `±∞` log-odds (which froze 81 candidates in historical runs) without imposing arbitrary caps like `[0.01, 0.99]`. | Arbitrary `[0.01, 0.99]` bounds (restricts strong models on rare base rates or verified facts); `(0, 1]` (allows `prior: 1.0` infinity lock). |
| Standard Bayesian `likelihood_ratio` (`> 1` for `supports`, `(0, 1)` for `contradicts`) | Standard math with zero encoding indirection; LLMs wrote the right direction on 3,463 of 3,463 historical edges; direction check catches mistakes fast. | Positive-only `ratio > 1` on `contradicts` (non-standard Bayesian meaning; invites confusion when writing `0.2` vs `5`); `{if_target_true, if_target_false}` (0 of 3,463 historical edges used it). |
| Observation default `0.95`, hypothesis default `0.5`, edge defaults `2.0` / `0.5` | `0.95` was the most written observation prior (1,583 vs. 1,065 for `0.90`) and avoids premature decay on multi-observation `premise_of` chains (`0.95^5 = 77%` vs `0.9^5 = 59%`); `0.5` keeps new `exclusive_sets` quiet. | Keeping `0.9` for observations (decays `premise_of` chains too aggressively). |
| `factors` uses `joint_probability` for `premise_of` and `likelihood_ratio` for `supports`/`contradicts` | Eliminates the overloaded `score` field so the JSON states the exact mathematical quantity. | Keeping a single overloaded field on `factors`. |
| `strongest_challenges` triggers at `likelihood_ratio <= 0.2` (`÷5` or stronger) and displays the strongest divisor | Preserves visibility of strong contradictions (`÷5`, `÷10`, ...) against stacked support without needing a hard ceiling on edge ratios. | Dropping the challenge mark (loses visual conflict alert). |

## Outcomes & Retrospective

- Replaced the 1–5 `score` encoding with direct `prior` in `(0, 1)`, Bayesian `likelihood_ratio` (`> 1` for `supports`, `(0, 1)` for `contradicts`), and explicit `joint_probability` / `likelihood_ratio` on `factors`, keeping defaults (`observation` `0.95`, `hypothesis` `0.5`, `supports` `2`, `contradicts` `0.5`), reader-only computed belief (ADR 0010), `rules_out` (ADR 0014), `exclusive_sets` (ADR 0015), and no authored prior on deduced claims (ADR 0016).
- Documented the decision in `docs/adr/0020-direct-priors-and-likelihood-ratios.md`, superseded ADR 0009, amended ADRs 0014 and 0016, updated all skill docs, README, example patch, and `draft_plants.py`, and bumped package version to `0.5.0`.
- Independent review caught two real regressions before shipping: floating-point log cancellation passing balanced evidence (`supports 10` + `contradicts 0.1`) in `audit`, and `factor` `oneOf` in JSON Schema hiding the clearer `resolve_edge_groups` missing-field error in `record`. Both were fixed and covered in the final test pass.
- Pre-existing out-of-scope bugs noticed during review were filed as GitHub issues #23 (`answer_rank_notes` comparing raw costs instead of displayed percentages) and #24 (`test_commands.py` asserting untracked `.dotman-skip`).
- Final suite: `591 passed, 143 subtests passed` (`uv --project packages/reasoning-graph run --group dev pytest packages/reasoning-graph/tests/cli packages/reasoning-graph/tests/integration -q`).
- Deferred (out of scope): rebuilding README screenshots with Chrome.
