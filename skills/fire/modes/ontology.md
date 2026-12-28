# Ontology: profile with `ontology: yes`

For repositories with `ontologia.json` at the root and the `ontology-diff` target in the `Makefile`. Adds these rules to the skill's stages.

## Stage 2: contract

- The ontology only applies when the base has it, never through the checkout: `git -C <repo> cat-file -e <SHA>:ontologia.json` works and `git -C <repo> show <SHA>:Makefile` has the line `ontology-diff:`. Without that, record in `## Notes` the line `- <ISO> ontology: unavailable at base`: the contract carries `- unavailable at base` in `## Ontology` and the stage 4 check is off.
- `## Ontology` carries `- creates: <id>`, `- changes: <id>`, `- retires: <id>`, `- terms: <Name>`, `- unavailable at base` or `-`. The list of `## Design` triggers gains `ontology` (rule conflict or gap not yet resolved).
- When checking the contract: with `creates`, `changes` or `retires`, `## Files` covers the base's index (the `indice` field of `ontologia.json` at the SHA; plus `_docs/ddd/state/ontology-retirements.json` with `retires`). With the unavailable note, these three operations are a check failure.
- Present `## Ontology` at the `contract` gate. Changing it after the approval is a change of behavior or scope.

## Stage 4: build

- `make -s ontology-diff BASE=<base SHA>` in the worktree exits with 0 and returns JSON in which each set equals what the matching operation declares (`creates` with `created`, `changes` with `changed`, `retires` with `retired`, `terms` with `terms_changed` as `term_<Name>`; empty when `## Ontology` is `-`; the same ID in a different operation is a divergence).
- A divergence is an invalid report: the retry cites each ID outside what was declared, or declared and not delivered, with the operation and the expected set.
- With `fingerprints_in_base: false`, the check does not hold: record in `## Notes` the line `- <ISO> ontology rNN: check off: fingerprints_in_base false` and go on without treating the delivery as invalid.

## Stage 6: completion

- The summary carries the declared `## Ontology`.
