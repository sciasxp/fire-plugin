// Synthetic run files in the format Fire writes (the test runner only loads code).

export const critique1 = `# Critique contract-r1
- run: 20261113T140000Z
- contract: contract-r1.md
- verdict: REVISE

## Understanding
The contract counts pending attachments and shows the total in the badge.

## Findings
| Id | Type | Severity | Where | Source |
|---|---|---|---|---|
| C1 | edge-case | minor | contract-r1 | empty list without a defined behavior |
| C2 | ontology | minor | contract-r1 | term attachment without a definition |

## Readiness
-
`

export const critique2 = `# Critique contract-r2
- run: 20261113T140000Z
- contract: contract-r2.md
- verdict: READY

## Understanding
The contract counts pending attachments, handles the empty list and shows the total in the badge.

## Findings
| Id | Type | Severity | Where | Source |
|---|---|---|---|---|
| C2 | ontology | minor | contract-r1 | term attachment without a definition |

## Readiness
-
`

export const answer1 = `# Pilot 01
- run: 20261113T140000Z
- gate: contract
- option: Adjust
- answer: handle the empty list and declare the ontology
- rationale: two minor findings call for a contract adjustment

## Findings
| Id | Severity | Action | Reason |
|---|---|---|---|
| C1 | minor | fix | edge without behavior |
| C2 | minor | fix | declare the ontology |
`

export const answer2 = `# Pilot 02
- run: 20261113T140000Z
- gate: review-01
- option: Fix a selection
- answer: fix F1 F2 F3
- rationale: fixes all, rejects what changes the scope

## Findings
| Id | Severity | Action | Reason |
|---|---|---|---|
| F1 | blocking | fix | crash in production |
| F2 | minor | fix | simple reuse |
| F3 | minor | fix | less code |
| F4 | minor | reject | outside the contract |
`

export const review1 = `# Review 01
- run: 20261113T140000Z
- review: 01
- commit: 9f3c2e1a0b4d5e6f708192a3b4c5d6e7f8091a2b
- verdict: REQUEST-CHANGES

| Id | Severity | Location | Finding | Suggestion |
|---|---|---|---|---|
| F1 | blocking | AttachmentBadge:42 | force unwrap | use guard let |
| F2 | minor | CountFormatter | reuse | reuse the existing formatter |
| F3 | minor | Badge.body | shrink | simplify the body |
| F4 | minor | Badge.swift:10 | yagni | remove the extra parameter |

## Observations
- Read the whole diff; the tests were left out.
`

export const review2 = `# Review 02
- run: 20261113T140000Z
- review: 02
- commit: 9f3c2e1a0b4d5e6f708192a3b4c5d6e7f8091a2b
- verdict: APPROVE

| Id | Severity | Location | Finding | Suggestion |
|---|---|---|---|---|

## Observations
- Read the whole diff; the tests were left out.
`

const JOURNAL = `# Pilot PROJ-123 20261113T140000Z

| ISO | stage | event | decision | detail | ref |
|---|---|---|---|---|---|
`

/** In review, with a row of a stage that does not exist. */
export const journal = `${JOURNAL}| 2026-11-13T14:02:10Z | contract | gate | Adjust | 2 minor: C1 edge, C2 ontology | pilot-01.md |
| 2026-11-13T14:31:00Z | qa | report | FAIL | E3 offline attachment | round-01-qa.md |
| 2026-11-13T14:40:00Z | qa | report | FAIL | E5 counter at zero | round-02-qa.md |
| 2026-11-13T14:52:00Z | qa | report | PASS | 14 tests | round-03-qa.md |
| 2026-11-13T14:55:00Z | deploy | stage-start | - | stage that does not exist | - |
| 2026-11-13T14:56:00Z | review | stage-start | - | review of the range since the base | - |
| 2026-11-13T15:05:00Z | review | gate | Fix a selection | F1 F2 F3 · rejected F4 | pilot-02.md |
`

/** In review, with both contract gates. */
export const journalPane = `${JOURNAL}| 2026-11-13T14:00:05Z | collect | stage-start | - | ticket collected | - |
| 2026-11-13T14:02:10Z | contract | gate | Adjust | 2 minor: C1 edge, C2 ontology | pilot-01.md |
| 2026-11-13T14:09:00Z | contract | gate | Approve | 0 findings | pilot-03.md |
| 2026-11-13T14:31:00Z | qa | report | FAIL | E3 offline attachment | round-01-qa.md |
| 2026-11-13T14:52:00Z | qa | report | PASS | 14 tests | round-02-qa.md |
| 2026-11-13T14:56:00Z | review | stage-start | - | review of the range since the base | - |
| 2026-11-13T15:05:00Z | review | gate | Fix a selection | F1 F2 F3 · rejected F4 | pilot-02.md |
`

/** At the final gate, on success. */
export const journalFinal = `${JOURNAL}| 2026-11-13T14:00:05Z | collect | stage-start | - | ticket collected | - |
| 2026-11-13T14:02:10Z | contract | gate | Adjust | 2 minor: C1 edge, C2 ontology | pilot-01.md |
| 2026-11-13T14:09:00Z | contract | gate | Approve | 0 findings | pilot-03.md |
| 2026-11-13T14:52:00Z | qa | report | PASS | 14 tests | round-02-qa.md |
| 2026-11-13T14:56:00Z | review | stage-start | - | review of the range since the base | - |
| 2026-11-13T15:03:00Z | review | report | REQUEST-CHANGES | 4 findings | review-01.md |
| 2026-11-13T15:05:00Z | review | gate | Fix a selection | F1 F2 F3 · rejected F4 | pilot-02.md |
| 2026-11-13T15:40:00Z | qa | report | PASS | 16 tests | round-04-qa.md |
| 2026-11-13T15:45:00Z | review | report | APPROVE | 0 findings | review-02.md |
| 2026-11-13T15:46:00Z | final | stage-start | - | ready for review | - |
`

/** At the final gate, on failure. */
export const journalFailure = `${JOURNAL}| 2026-11-13T14:00:05Z | collect | stage-start | - | ticket collected | - |
| 2026-11-13T14:09:00Z | contract | gate | Approve | 0 findings | pilot-03.md |
| 2026-11-13T14:20:00Z | build | stage-start | - | build of round 05 | - |
| 2026-11-13T14:31:00Z | qa | report | FAIL | E3 offline attachment | round-05-qa.md |
| 2026-11-13T14:35:00Z | final | failure | - | two failed attempts at the same fix | - |
`

/** Auto drive run in review, round 03. */
export const run = `# Fire PROJ-123
- protocol: fire/2
- host: claude-code
- environment: macos:00000000-0000-0000-0000-000000000000:user
- ticket: PROJ-123
- run: 20261113T140000Z
- repository: /absolute/path/of/the/repo
- remote: origin
- base: main @ 0123456789abcdef0123456789abcdef01234567
- branch: feat/PROJ-123-attachment-counter
- worktree: /absolute/path/repo-PROJ-123
- proposed branch: feat/PROJ-123-attachment-counter
- proposed worktree: /absolute/path/repo-PROJ-123
- contract: contract-r2.md
- phase: review
- round: 03
- agents: Planner=fire-20261113T140000Z-planner;Developer-r03=fire-20261113T140000Z-developer-r03
- last validated commit: \`9f3c2e1a0b4d5e6f708192a3b4c5d6e7f8091a2b\`
- next action: **fix the findings of review-01**
- plugin: 0.1.0
- autodrive: yes

## Notes
- 2026-11-13T14:00:00Z worktree: /absolute/path/repo-PROJ-123

## Decisions
- 2026-11-13T14:01:00Z approval execution: "I approve the execution"
- 2026-11-13T14:02:10Z adjustment contract-r1 [contract] (pilot): "2 minor: C1 edge, C2 ontology"
- 2026-11-13T14:09:00Z approval contract-r2 [contract] (pilot): "Approve"
- 2026-11-13T15:05:00Z adjustment review-01 (pilot): "fix F1 F2 F3"
`

export const runFinal = run
  .replace('- phase: review', '- phase: awaiting-decision')
  .replace('- round: 03', '- round: 04')
  .replace('**fix the findings of review-01**', 'gate final autodrive')

export const runFailure = runFinal.replace('- round: 04', '- round: 05')

/** A normal run (without the Pilot) in the build of round 02, opened by the human's answer to review-01. */
export const runNormal = `# Fire PROJ-123
- protocol: fire/2
- host: claude-code
- ticket: PROJ-123
- run: 20261113T140000Z
- repository: /absolute/path/of/the/repo
- branch: feat/PROJ-123-attachment-counter
- worktree: /absolute/path/repo-PROJ-123
- contract: contract-r2.md
- phase: build
- round: 02
- last validated commit: 9f3c2e1a0b4d5e6f708192a3b4c5d6e7f8091a2b
- next action: wait for the Developer of round 02
- plugin: 0.1.0

## Notes
- 2026-11-13T14:20:00Z build r01: rounds.py 0
- 2026-11-13T14:30:00Z qa r01: rounds.py formal PASS

## Decisions
- 2026-11-13T14:02:10Z adjustment contract-r1 [contract]: "handle the empty list"
- 2026-11-13T14:09:00Z approval contract-r2 [contract]: "Approve"
- 2026-11-13T15:05:00Z adjustment review-01: "fix F2 and all blocking"
`

/** `text` with the header fields of `run.md` replaced. */
export const withFields = (text: string, fields: Record<string, string>) =>
  Object.entries(fields).reduce(
    (t, [name, value]) => t.replace(new RegExp(`^- ${name}: .*$`, 'm'), () => `- ${name}: ${value}`),
    text,
  )

/** The `ticket.md` of a ticket: the title comes from the heading. */
export const ticketMd = (key: string, name: string) =>
  `- source: text\n- collected: 2026-11-13T13:59:00Z\n- type: Task\n# ${key} ${name}\n\n## Description\nText of the ticket.\n`
