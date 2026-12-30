import { expect, test } from 'claude-code/testing'

import {
  counters,
  decisions,
  findings,
  isPiloted,
  localTime,
  parseJournal,
  parseRun,
  progress,
  rationale,
  title,
} from '../../hooks/parse'
import * as f from './fixtures'

const critiques = [
  { name: 'contract-r1-critique.md', text: f.critique1 },
  { name: 'contract-r2-critique.md', text: f.critique2 },
]
const answers = [
  { name: 'pilot-01.md', text: f.answer1 },
  { name: 'pilot-02.md', text: f.answer2 },
]

/** Context with one `gate` row of `pilot.md` per answer: only the one the journal cites was applied. */
const citing = (...names: string[]) => ({
  events: parseJournal(names.map(n => `| 2026-11-13T15:05:00Z | review | gate | - | - | ${n} |\n`).join('')),
})
const by = (list: ReturnType<typeof findings>, id: string) => list.find(a => a.id === id)

/** A `pilot-NN.md` for `gate` with the given rows of `## Findings`. */
const pilotAnswer = (gate: string, option: string, ...rows: string[]) =>
  [
    '# Pilot 01',
    '- run: 20261113T140000Z',
    `- gate: ${gate}`,
    `- option: ${option}`,
    '- answer: -',
    '',
    '## Findings',
    '| Id | Severity | Action | Reason |',
    '|---|---|---|---|',
    ...rows,
    '',
  ].join('\n')
const without = (text: string, ...ids: string[]) =>
  text
    .split('\n')
    .filter(l => !ids.some(id => l.startsWith(`| ${id} `)))
    .join('\n')
const ALL = ['F1', 'F2', 'F3', 'F4']
const numbered = (n: string, scope?: string) =>
  f.review1.replace('- review: 01', `- review: ${n}${scope ? `\n- scope: fix ${scope}` : ''}`)

test('parseJournal accepts the pause row', () => {
  const [ev] = parseJournal('| 2026-11-13T15:05:00Z | worktree | pause | - | trust /tmp/x or close | - |\n')
  expect(ev?.event).toBe('pause')
  expect(ev?.detail).toBe('trust /tmp/x or close')
})

test('parseJournal gives back the | that record.py escapes in a cell', () => {
  const [ev] = parseJournal('| 2026-11-13T15:05:00Z | qa | report | FAIL | a &#124; b | round-01-qa.md |\n')
  expect(ev?.detail).toBe('a | b')
})

test('parseRun reads the fields', () => {
  expect(parseRun(f.run)).toEqual({
    protocol: 'fire/2',
    ticket: 'PROJ-123',
    phase: 'review',
    round: '03',
    branch: 'feat/PROJ-123-attachment-counter',
    worktree: '/absolute/path/repo-PROJ-123',
    contract: 'contract-r2.md',
    repository: '/absolute/path/of/the/repo',
    autodrive: true,
    light: false,
    lastCommit: '9f3c2e1a0b4d5e6f708192a3b4c5d6e7f8091a2b',
    nextAction: 'fix the findings of review-01',
  })
})

test('parseRun treats - as an empty field', () => {
  const run = parseRun(f.withFields(f.run, { branch: '-', 'last validated commit': '-', repository: '-' }))
  expect([run.branch, run.lastCommit, run.repository]).toEqual(['', '', ''])
})

test('parseRun without autodrive is a normal run', () => {
  expect(parseRun(f.runNormal).autodrive).toBe(false)
})

test('parseRun ignores lines of Decisions that look like fields', () => {
  expect(parseRun(f.run + '- phase: completed\n').phase).toBe('review')
})

test('parseJournal returns 6 events and drops the deploy stage', () => {
  const events = parseJournal(f.journal)
  expect(events.length).toBe(6)
  expect(events.some(e => (e.stage as string) === 'deploy')).toBe(false)
  expect(events[0]).toEqual({
    iso: '2026-11-13T14:02:10Z',
    stage: 'contract',
    event: 'gate',
    decision: 'Adjust',
    detail: '2 minor: C1 edge, C2 ontology',
    ref: 'pilot-01.md',
  })
})

test('findings: F1 in progress in r03, F4 rejected, C1 resolved, C2 open', () => {
  const list = findings(critiques, [f.review1], answers, {
    run: parseRun(f.run),
    events: parseJournal(f.journal),
    runText: f.run,
  })

  expect(by(list, 'F1')).toMatchObject({
    severity: 'blocking',
    where: 'AttachmentBadge:42',
    summary: 'force unwrap',
    status: 'in-progress',
    round: 'r03',
  })
  expect(by(list, 'F2')?.status).toBe('in-progress')
  expect(by(list, 'F4')).toMatchObject({ status: 'rejected', reason: 'outside the contract' })
  expect(by(list, 'C1')).toMatchObject({ severity: 'minor', status: 'resolved' })
  expect(by(list, 'C2')?.status).toBe('open')
  expect(by(list, 'C1')?.round).toBeUndefined()
})

test('findings without an answer stay open, without a round', () => {
  const list = findings([], [f.review1], [])
  expect(list.map(a => a.status)).toEqual(['open', 'open', 'open', 'open'])
  expect(list[0]?.round).toBeUndefined()
})

test('a finding repeated in the next review stays open', () => {
  const list = findings([], [f.review1, numbered('02')], [])
  expect(list.length).toBe(4)
  expect(list.every(a => a.status === 'open')).toBe(true)
})

test('a finding the next review does not repeat becomes resolved', () => {
  const list = findings([], [f.review1, without(numbered('02'), 'F1', 'F2')], [])
  expect([by(list, 'F1')?.status, by(list, 'F2')?.status, by(list, 'F3')?.status]).toEqual(['resolved', 'resolved', 'open'])
})

const answerReview1 = pilotAnswer(
  'review-01',
  'Fix a selection',
  '| F1 | blocking | fix | x |',
  '| F2 | minor | deferred | docs-only |',
)

test('the next fix review only resolves the finding the Pilot sent to fix', () => {
  const review = without(numbered('02', 'review-01'), 'F1', 'F2')
  const list = findings([], [f.review1, review], [{ name: 'pilot-01.md', text: answerReview1 }], citing('pilot-01.md'))
  expect(by(list, 'F1')?.status).toBe('resolved')
  expect(by(list, 'F2')?.status).toBe('open')
})

test('a full review after the fix one proves the finding the fix review did not', () => {
  const reviews = [f.review1, without(numbered('02', 'review-01'), ...ALL), without(numbered('03'), ...ALL)]
  const list = findings([], reviews, [{ name: 'pilot-01.md', text: answerReview1 }], citing('pilot-01.md'))
  expect(by(list, 'F1')?.status).toBe('resolved')
  expect(by(list, 'F2')?.status).toBe('resolved')
})

test('a finding to fix that the fix review repeats does not become resolved', () => {
  const review = without(numbered('02', 'review-01'), 'F2', 'F3')
  const list = findings([], [f.review1, review], [{ name: 'pilot-01.md', text: answerReview1 }], citing('pilot-01.md'))
  // The data of the latest appearance stays (review-02, without an answer): the finding was not resolved.
  expect(by(list, 'F1')?.status).toBe('open')
})

test('chained fixes: repeated in the fix review and absent in the following one becomes resolved', () => {
  const reviews = [
    f.review1,
    without(numbered('02', 'review-01'), 'F2', 'F3'),
    without(numbered('03', 'review-02'), ...ALL),
  ]
  const second = without(answerReview1.replace('- gate: review-01', '- gate: review-02'), 'F2')
  const list = findings(
    [],
    reviews,
    [
      { name: 'pilot-01.md', text: answerReview1 },
      { name: 'pilot-02.md', text: second },
    ],
    citing('pilot-01.md', 'pilot-02.md'),
  )
  expect(by(list, 'F1')?.status).toBe('resolved')
})

test('findings: two critiques and one answer, which answers r2', () => {
  const list = findings(
    [critiques[0]!, { name: 'contract-r2-critique.md', text: f.critique1.replace('| C2 |', '| C9 |') }],
    [],
    [answers[0]!],
    {
      events: parseJournal('| 2026-11-13T14:10:00Z | contract | gate | Adjust | 1 minor | pilot-01.md |\n'),
      runText: '- 2026-11-13T14:10:00Z adjustment contract-r2 [contract] (pilot): "fix C1"\n',
    },
  )
  expect(by(list, 'C1')?.status).toBe('in-progress')
  expect(by(list, 'C2')?.status).toBe('resolved')
  expect(by(list, 'C9')?.status).toBe('open')
})

test('findings: an invalid pilot-NN before the re-ask does not count; the answer the journal cites does', () => {
  const invalid = '# Pilot 03\n- run: 20261113T140000Z\n- gate: review-01\n- option: Close\n- answer: -\n'
  const list = findings(
    [],
    [f.review1],
    [
      { name: 'pilot-03.md', text: invalid },
      { name: 'pilot-04.md', text: f.answer2 },
    ],
    citing('pilot-04.md'),
  )
  expect(by(list, 'F1')?.status).toBe('in-progress')
  expect(by(list, 'F4')?.status).toBe('rejected')
})

test('findings: answers without a gate row, even the last one, do not decide', () => {
  const list = findings([], [f.review1], answers)
  expect(by(list, 'F1')?.status).toBe('open')
  expect(by(list, 'F4')?.status).toBe('open')
})

test('findings: a deferred one stays open, with the keyword of the reason alone or explained', () => {
  const text = pilotAnswer(
    'review-01',
    'Approve without fixes',
    '| F1 | minor | deferred | rewrites-history |',
    '| F2 | minor | deferred | rewrites-history: message of ce2d2d75 |',
    '| F3 | minor | deferred | docs-only (a comment) |',
    '| F4 | minor | deferred | docs-onlyish |',
  )
  const list = findings([], [f.review1], [{ name: 'pilot-01.md', text }], citing('pilot-01.md'))
  expect(by(list, 'F1')).toMatchObject({ status: 'open', reason: 'rewrites-history', deferral: 'rewrites-history' })
  expect(by(list, 'F1')?.round).toBeUndefined()
  expect(by(list, 'F2')?.deferral).toBe('rewrites-history')
  expect(by(list, 'F3')?.deferral).toBe('docs-only')
  expect(by(list, 'F4')?.deferral).toBeUndefined()
})

test('findings: a history item is not proved by the next review', () => {
  const text = pilotAnswer('review-01', 'Approve without fixes', '| F1 | minor | deferred | rewrites-history |')
  const list = findings(
    [],
    [f.review1, without(numbered('02'), ...ALL)],
    [{ name: 'pilot-01.md', text }],
    citing('pilot-01.md'),
  )
  expect(by(list, 'F1')?.status).toBe('open')
  expect(by(list, 'F2')?.status).toBe('resolved')
})

test('findings: a deferred one that the next review does not repeat becomes resolved', () => {
  const text = pilotAnswer('review-01', 'Approve without fixes', '| F2 | minor | deferred | docs-only |')
  const list = findings(
    [],
    [f.review1, without(numbered('02'), ...ALL)],
    [{ name: 'pilot-01.md', text }],
    citing('pilot-01.md'),
  )
  expect(by(list, 'F2')?.status).toBe('resolved')
})

test('findings: the minor deferred by the contract cap stays open with that reason', () => {
  const list = findings(
    [{ name: 'contract-r3-critique.md', text: f.critique1 }],
    [],
    [{ name: 'pilot-03.md', text: pilotAnswer('contract', 'Approve', '| C1 | minor | deferred | cap |') }],
    {
      events: parseJournal('| 2026-11-13T14:20:00Z | contract | gate | Approve | cap of 3 | pilot-03.md |\n'),
      runText: '- 2026-11-13T14:20:00Z approval contract-r3 [contract] (pilot): "Approve"\n',
    },
  )
  expect(by(list, 'C1')).toMatchObject({ status: 'open', reason: 'cap', deferral: 'cap' })
})

test('findings: an answer with the option Fail does not decide the findings', () => {
  const text = pilotAnswer('review-01', 'Fail', '| F1 | blocking | reject | false |')
  const list = findings([], [f.review1], [{ name: 'pilot-01.md', text }], citing('pilot-01.md'))
  expect(by(list, 'F1')?.status).toBe('open')
})

test('findings: backticks, bold and case in the cells and in the gate do not change the reading', () => {
  const review = f.review1.replace('| blocking |', '| **blocking** |').replace('| F2 | minor |', '| `F2` | Minor |')
  const text = pilotAnswer(
    '`review-01.md`',
    'Fix a selection',
    '| `F1` | blocking | **fix** | crash |',
    '| F2 | minor | `Reject` | outside the contract |',
  )
  const list = findings([], [review], [{ name: 'pilot-01.md', text }], citing('`pilot-01.md`'))
  expect(by(list, 'F1')).toMatchObject({ severity: 'blocking', status: 'in-progress' })
  expect(by(list, 'F2')).toMatchObject({ severity: 'minor', status: 'rejected', reason: 'outside the contract' })
})

test('findings: without events or decisions, the contract answer is not tied to a critique', () => {
  expect(by(findings(critiques, [], answers), 'C2')?.status).toBe('open')
})

test('findings: a critique finding in progress carries no round', () => {
  const list = findings(critiques.slice(0, 1), [], [answers[0]!], {
    run: parseRun(f.run),
    events: parseJournal(f.journal),
    runText: f.run,
  })
  expect(by(list, 'C1')?.status).toBe('in-progress')
  expect(by(list, 'C1')?.round).toBeUndefined()
})

test('findings of a normal run: the human answer selects by id and by "blocking"', () => {
  const list = findings(critiques, [f.review1], [], { run: parseRun(f.runNormal), events: [], runText: f.runNormal })
  expect(by(list, 'F1')).toMatchObject({ status: 'in-progress', round: 'r02' })
  expect(by(list, 'F2')?.status).toBe('in-progress')
  expect(by(list, 'F3')?.status).toBe('open')
  expect(by(list, 'C1')?.status).toBe('resolved')
})

test('findings of a normal run: the fix review proves what the human selected', () => {
  const list = findings([], [f.review1, without(numbered('02', 'review-01'), ...ALL)], [], {
    run: parseRun(f.runNormal),
    runText: f.runNormal,
  })
  expect([...ALL].map(id => by(list, id)?.status)).toEqual(['resolved', 'resolved', 'open', 'open'])
})

test('findings: keeps the suggestion of the review and the source of the critique, with the origin', () => {
  const list = findings(critiques.slice(0, 1), [f.review1], [])
  expect(by(list, 'F1')).toMatchObject({ origin: 'review', detail: 'use guard let' })
  expect(by(list, 'C1')).toMatchObject({ origin: 'critique', detail: 'empty list without a defined behavior' })
})

const NOWHERE = { total: 7, finalGate: false, yourTurn: false, paused: false }
const at = (text: string, events = parseJournal('')) => progress(events, text)

test('progress: the stage comes from the phase of run.md', () => {
  const stages = {
    collect: ['collect', 1],
    contract: ['contract', 2],
    critique: ['contract', 2],
    worktree: ['worktree', 3],
    build: ['build', 4],
    qa: ['qa', 5],
    delivery: ['review', 6],
    review: ['review', 6],
    completed: ['final', 7],
  } as const
  for (const [phase, [stage, index]] of Object.entries(stages)) {
    expect(at(f.withFields(f.runNormal, { phase }))).toEqual({ ...NOWHERE, stage, index })
  }
})

test('progress: with the fixtures it is in review, 6/7', () => {
  expect(at(f.run, parseJournal(f.journal))).toEqual({ ...NOWHERE, stage: 'review', index: 6 })
})

test('progress: a decision of the Pilot is not the turn of the human, and the stage comes from the journal', () => {
  const text = f.withFields(f.run, { phase: 'awaiting-decision', 'next action': 'limit of 5 rounds reached' })
  expect(at(text, parseJournal(f.journal))).toEqual({ ...NOWHERE, stage: 'review', index: 6 })
})

test('progress: final gate waiting for the human, also when it asks for the guidance', () => {
  for (const next of ['gate final autodrive', 'guide the final adjustment']) {
    const text = f.withFields(f.runFinal, { 'next action': next })
    expect(at(text, parseJournal(f.journal))).toEqual({ ...NOWHERE, stage: 'final', index: 7, finalGate: true, yourTurn: true })
  }
})

test('progress: in auto drive the contract gate is of the human only when it is sensitive', () => {
  const common = f.withFields(f.run, { phase: 'awaiting-contract', 'next action': 'approval of contract-r2' })
  expect(at(common)).toMatchObject({ stage: 'contract', yourTurn: false })
  const sensitive = f.withFields(common, { 'next action': 'sensitive contract gate: Auth/Login.swift' })
  expect(at(sensitive)).toMatchObject({ stage: 'contract', yourTurn: true, finalGate: false })
})

test('progress: in a normal run every awaiting-* phase is the turn of the human', () => {
  expect(at(f.withFields(f.runNormal, { phase: 'awaiting-contract' }))).toMatchObject({ stage: 'contract', yourTurn: true })
  expect(at(f.withFields(f.runNormal, { phase: 'awaiting-decision' }))).toMatchObject({ yourTurn: true, finalGate: false })
})

test('progress: without a journal, a stopped run is placed by what it already recorded', () => {
  const stopped = (fields: Record<string, string>) =>
    at(f.withFields(f.runNormal, { phase: 'awaiting-decision', ...fields })).stage
  expect(stopped({ 'next action': 'answer review-01' })).toBe('review')
  expect(stopped({ 'next action': 'quick fix r01 exhausted' })).toBe('review')
  expect(stopped({ round: '01', 'next action': 'limit of 5 rounds reached' })).toBe('qa')
  expect(stopped({ round: '02', 'next action': 'invalid build report' })).toBe('build')
  expect(stopped({ round: '00', 'next action': 'free the name and resume, or close' })).toBe('worktree')
  expect(stopped({ round: '00', worktree: '-', 'next action': 'Planner without a contract' })).toBe('contract')
  expect(stopped({ round: '00', worktree: '-', contract: '-', 'next action': 'check the ticket' })).toBe('collect')
})

test('progress: paused', () => {
  expect(at(f.withFields(f.runNormal, { phase: 'paused' }))).toMatchObject({ paused: true, yourTurn: false })
})

const adjusting = f.withFields(f.run, { phase: 'awaiting-contract', 'next action': 'approval of contract-r3' })
  + '- 2026-11-13T17:00:00Z adjustment contract-r2 [adjustment]: "the counter blinks"\n'

test('an adjustment in progress takes the auto drive run away from the Pilot', () => {
  expect(isPiloted(f.run)).toBe(true)
  expect(isPiloted(f.runNormal)).toBe(false)
  expect(isPiloted(adjusting)).toBe(false)
  expect(isPiloted(f.withFields(adjusting, { phase: 'completed' }))).toBe(true)
  expect(at(adjusting, parseJournal(f.journalFinal))).toMatchObject({ stage: 'contract', yourTurn: true, finalGate: false })
})

const events = parseJournal(f.journal)

test('counters: contract 2/3, round 3/5, review 1/3', () => {
  expect(counters(events, f.run)).toEqual({ contract: [2, 3], round: [3, 5], review: [1, 3] })
})

test('counters: a light run has 2 rounds until a limit decision', () => {
  const light = f.run.replace('- autodrive: yes', '- autodrive: yes\n- light: yes')
  expect(counters([], light).round).toEqual([3, 2])
  expect(counters([], light.replace('light: yes', 'light: no')).round).toEqual([3, 5])
  expect(counters([], light + '- 2026-11-13T15:00:00Z limit contract-r1 [limit]: "7"\n').round).toEqual([3, 7])
})

const FINAL = '- 2026-11-13T16:00:00Z adjustment final: "fix the counter"\n'

test('counters: adjustment final resets contract and review, not the round', () => {
  expect(counters(events, f.run + FINAL)).toEqual({ contract: [0, 3], round: [3, 5], review: [0, 3] })
})

test('counters: wholeRun counts everything, also after an adjustment final', () => {
  expect(counters(events, f.run + FINAL, { wholeRun: true })).toEqual({ contract: [2, 3], round: [3, 5], review: [1, 3] })
})

test('counters: counts only what comes after the adjustment final', () => {
  const text = `${f.run}${FINAL}- 2026-11-13T16:20:00Z adjustment review-02 (pilot): "fix F1"\n`
  expect(counters(events, text).review).toEqual([1, 3])
})

test('counters: an adjustment of contract-r2 after the adjustment final is not a new revision', () => {
  const text = `${f.run}${FINAL}- 2026-11-13T16:20:00Z adjustment contract-r2 [decision] (pilot): "guide"\n`
  expect(counters(events, text).contract).toEqual([0, 3])
  const next = `${text}- 2026-11-13T16:30:00Z approval contract-r3 [contract] (pilot): "Approve"\n`
  expect(counters(events, next).contract).toEqual([1, 3])
})

test('counters: the limit is the total of the last limit decision, of any author', () => {
  const pilot = `${f.run}- 2026-11-13T14:50:00Z limit contract-r2 [limit] (pilot): "Raise to 10"\n`
  expect(counters([], pilot).round).toEqual([3, 10])
  const human = `${f.run}- 2026-11-13T14:50:00Z limit contract-r2 [limit]: "8"\n`
  expect(counters([], human).round).toEqual([3, 8])
  // The contract a limit cites is not a new revision.
  expect(counters([], human.replace('limit contract-r2', 'limit contract-r3')).contract).toEqual([2, 3])
  expect(counters([], f.run).round).toEqual([3, 5])
})

test('counters: the round comes from run.md, without a reset', () => {
  expect(counters([], f.withFields(f.run + FINAL, { round: '08' })).round).toEqual([8, 5])
})

test('title returns the heading without the key of the ticket', () => {
  expect(title(f.ticketMd('PROJ-123', 'Pending attachment counter'), 'PROJ-123')).toBe('Pending attachment counter')
  expect(title(f.ticketMd('GH-7', 'Broken UTF-8'), 'GH-7')).toBe('Broken UTF-8')
  expect(title(f.ticketMd('count-attachments', 'Count attachments'), 'count-attachments')).toBe('Count attachments')
  expect(title('# Another heading\n', 'PROJ-123')).toBe('Another heading')
  expect(title('no heading', 'PROJ-123')).toBe('')
})

test('rationale returns the field of pilot-NN.md, empty without it', () => {
  expect(rationale(f.answer1)).toBe('two minor findings call for a contract adjustment')
  expect(rationale('# Pilot 09\n- gate: contract\n')).toBe('')
})

test('decisions lists the lines of Decisions with the author', () => {
  expect(decisions(f.run).map(d => [d.kind, d.ref, d.pilot])).toEqual([
    ['approval', 'execution', false],
    ['adjustment', 'contract-r1', true],
    ['approval', 'contract-r2', true],
    ['adjustment', 'review-01', true],
  ])
})

test('decisions reads the mark of the gate, with and without (pilot), and any ticket key', () => {
  const list = decisions(
    [
      '- 2026-11-13T14:00:00Z approval contract-r1 [contract]: "ok"',
      '- 2026-11-13T14:10:00Z limit contract-r1 [limit] (pilot): "Raise to 10"',
      '- 2026-11-13T14:20:00Z adjustment ticket GH-7 [planner]: "again"',
      '- 2026-11-13T14:30:00Z adjustment review-01 (pilot): "fix F1"',
      '- 2026-11-13T14:35:00Z adjustment contract-r2 [adjustment]: "the \\"counter\\" blinks"',
      '- 2026-11-13T14:40:00Z adjustment contract-r2 [unknown]: "x"',
    ].join('\n') + '\n',
  )
  expect(list.map(d => [d.ref, d.gate, d.pilot, d.text])).toEqual([
    ['contract-r1', 'contract', false, 'ok'],
    ['contract-r1', 'limit', true, 'Raise to 10'],
    ['ticket GH-7', 'planner', false, 'again'],
    ['review-01', undefined, true, 'fix F1'],
    ['contract-r2', 'adjustment', false, 'the \\"counter\\" blinks'],
  ])
})

test('localTime converts the UTC ISO to the local time by the offset', () => {
  expect(localTime('2026-11-13T20:05:00Z', 180)).toBe('17:05')
  expect(localTime('2026-11-14T01:30:00Z', 180)).toBe('22:30')
  expect(localTime('2026-11-13T20:05:00Z', 0)).toBe('20:05')
  expect(localTime('xxxxxxxxxxx20:05')).toBe('20:05')
})
