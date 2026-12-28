import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

import * as f from './fixtures'
import { merge, panel, startSession, worldOf, worldUnder, writeRun } from './world'

const PANE = {
  plugin: 'fire',
  component: 'Pane',
  requestId: 'fire',
  props: {
    title: 'Fire',
    isFocused: false,
    bodyColumns: 100,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 40 },
    view: {},
  },
} as const

const SURFACES = ['terminal', 'desktop'] as const

type Node = { type?: string; children?: (Node | string)[] }
const textOf = (node: Node | string): string =>
  typeof node === 'string' ? node : (node.children ?? []).map(textOf).join('')

/** Each option of the final gate, `1  Submit for review`, with ` *` on the one that carries `(recommended)`. */
async function options(ui: { findAll: (query: { type: string }) => Promise<readonly { children: unknown[] }[]> }) {
  const boxes = (await ui.findAll({ type: 'Box' })).map(box => box.children as (Node | string)[])
  return boxes
    .filter(children => /^\d {2}/.test(textOf(children[0] ?? '')))
    .map(children => textOf(children[0] ?? '') + (children.slice(1).some(c => textOf(c).includes('(recommended)')) ? ' *' : ''))
}
const SUBMIT = ['1  Submit for review *', '2  Fix', '3  Close']
const FIX = ['1  Submit for review', '2  Fix *', '3  Close']

const DIR = '/fire/PROJ-123/20261113T140000Z'
const OTHER = '/fire/PROJ-200/20261113T150000Z'

const ticket = f.ticketMd('PROJ-123', 'Pending attachment counter')
const during = {
  'run.md': f.run,
  'pilot.md': f.journalPane,
  'contract-r1-critique.md': f.critique1,
  'contract-r2-critique.md': f.critique2,
  'review-01.md': f.review1,
  'pilot-01.md': f.answer1,
  'pilot-02.md': f.answer2,
  'ticket.md': ticket,
}
const atFinalGate = {
  'run.md': f.runFinal,
  'pilot.md': f.journalFinal,
  'review-01.md': f.review1,
  'review-02.md': f.review2,
  'pilot-02.md': f.answer2,
  'ticket.md': ticket,
}

/** The run in `DIR` with `files`, bound by the write of `run.md`, at the time `now`. */
async function bind($: Engine, on: On, files: Record<string, string>, now = '2026-11-13T15:48:00Z') {
  mock.clock(on, { now: Date.parse(now) })
  worldUnder(on, worldOf(DIR, files, Date.parse('2026-11-13T15:46:00Z')))
  await writeRun($, DIR)
}

type Ui = { find: (query: { type: string; text: string | RegExp }) => Promise<{ text: string } | undefined> }
/** The text of the first `Text` that matches. */
const text = async (ui: Ui, pattern: string | RegExp) => (await ui.find({ type: 'Text', text: pattern }))?.text

test('pane during the run: header, stages, decisions and findings', async ($, on) => {
  await bind($, on, during, '2026-11-13T15:12:00Z')

  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })

    expect(await text(ui, /^🔥/)).toBe('🔥 PROJ-123 · Pending attachment counter')
    expect(await text(ui, /^⏱/)).toBe('⏱ 1h12')
    expect(await text(ui, /^repo · /)).toBe('repo · feat/PROJ-123-attachment-counter')
    expect(await text(ui, /◉/)).toMatch(/^(?:●━+){5}◉$/)
    expect(await text(ui, /^collect +contract +worktree +build +QA +review +final$/)).toBeDefined()
    expect(await text(ui, /6\/7/)).toBe(`${'▰'.repeat(24)}${'▱'.repeat(4)}   6/7`)
    expect(await text(ui, /^contract ▮/)).toBe('contract ▮▮▯ 2/3     round ▮▮▮▯▯ 3/5     review ▮▯▯ 1/3')
    expect(await text(ui, /^⧗ fix/)).toBe('⧗ fix the findings of review-01')

    expect(await text(ui, 'DECISIONS')).toBeDefined()
    expect(await text(ui, /execution +approval +I approve the execution/)).toBeDefined()
    expect(await text(ui, /contract r1 +adjust +2 minor: C1 edge, C2 ontology/)).toBeDefined()
    expect(await text(ui, /contract r2 +approve +0 findings/)).toBeDefined()
    expect(await text(ui, /QA r01 +fail +E3 offline attachment/)).toBeDefined()
    expect(await text(ui, /review-01 +fix a selection +F1 F2 F3 · rejected F4/)).toBeDefined()
    // The line of run.md paired with a gate row by the ISO does not appear twice.
    expect(await text(ui, /adjustment/)).toBeUndefined()

    expect(await text(ui, 'FINDINGS')).toBeDefined()
    expect(await text(ui, /resolved$/)).toBe('▰▰▱▱▱▱ 2/6 resolved')
    expect(await Promise.all([/^● \d+ open/, /^⧗ \d+ in progress/, /^✓ \d+ fixed/, /^⊘ \d+ rejected/].map(p => text(ui, p)))).toEqual(
      ['● 1 open', '⧗ 3 in progress', '✓ 1 fixed', '⊘ 1 rejected'],
    )
    expect(await text(ui, /^● OPEN/)).toBe('● OPEN (1)')
    expect(await text(ui, /^⧗ IN PROGRESS/)).toBe('⧗ IN PROGRESS (3)')
    expect(await text(ui, /RESOLVED/)).toBe('✓ RESOLVED (2)')
    expect(await text(ui, /^BLOCK/)).toBe('BLOCK')
    expect(await text(ui, /^F4 /)).toMatch(/^F4 +yagni +Badge\.swift:10$/)
    await ui.unmount()
  }
})

test('pane of a normal run: stages, round, the decisions of run.md and the findings, without the caps', async ($, on) => {
  await bind($, on, {
    'run.md': f.runNormal,
    'contract-r1-critique.md': f.critique1,
    'contract-r2-critique.md': f.critique2,
    'review-01.md': f.review1,
    'ticket.md': ticket,
  })

  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })

    expect(await text(ui, /4\/7/)).toBe(`${'▰'.repeat(16)}${'▱'.repeat(12)}   4/7`)
    expect(await text(ui, /round ▮/)).toBe('contract r2     round ▮▮▯▯▯ 2/5     1 review')
    expect(await text(ui, /^⧗ wait/)).toBe('⧗ wait for the Developer of round 02')
    expect(await text(ui, /contract r1 +adjustment +handle the empty list/)).toBeDefined()
    expect(await text(ui, /contract r2 +approval +Approve/)).toBeDefined()
    expect(await text(ui, /review-01 +adjustment +fix F2 and all blocking/)).toBeDefined()
    expect(await text(ui, /^⧗ IN PROGRESS/)).toBe('⧗ IN PROGRESS (2)')
    expect(await text(ui, /^● OPEN/)).toBe('● OPEN (3)')
    await ui.unmount()
  }
})

test('a question to the human in a normal run shows whose turn it is, without the final gate', async ($, on) => {
  const waiting = f.withFields(f.runNormal, { phase: 'awaiting-contract', 'next action': 'approval of contract-r2' })
  await bind($, on, { 'run.md': waiting, 'ticket.md': ticket })
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await text(ui, /your turn/)).toBe('⏸ your turn · approval of contract-r2')
  expect(await options(ui)).toEqual([])
  await ui.unmount()
})

test('a completed normal run shows the outcome and stops the clock at the last write of run.md', async ($, on) => {
  const done = f.withFields(f.runNormal, { phase: 'completed', 'next action': 'none' })
  await bind($, on, { 'run.md': done, 'ticket.md': ticket }, '2026-11-14T10:00:00Z')
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await text(ui, /^✔ completed/)).toBe('✔ completed')
  expect(await text(ui, /^⏱/)).toBe('⏱ 1h46')
  expect(await text(ui, /^⧗ none/)).toBeUndefined()
  await ui.unmount()
})

test('colors: blocking red, minor yellow, and the icons of the decisions', async ($, on) => {
  const guided = `${f.journalPane}| 2026-11-13T15:08:00Z | build | gate | Guide | try with X | pilot-04.md |\n`
  await bind($, on, { ...during, 'pilot.md': guided })
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })

  const color = async (key: string, part: string) => {
    const row = await ui.find({ key })
    const children = (row?.children ?? []) as { props?: { color?: string }; children?: unknown[] }[]
    return children.find(c => JSON.stringify(c.children).includes(part))?.props?.color
  }

  expect(await color('finding:F1:AttachmentBadge:42', 'BLOCK')).toBe('red')
  expect(await color('finding:F2:CountFormatter', 'minor')).toBe('yellow')
  expect(await color('decision:2026-11-13T14:01:00Z:execution', '✔')).toBe('green')
  expect(await color('decision:2026-11-13T14:09:00Z:pilot-03.md', '✔')).toBe('green')
  expect(await color('decision:2026-11-13T14:02:10Z:pilot-01.md', '✎')).toBe('#ffb000')
  expect(await color('decision:2026-11-13T14:31:00Z:round-01-qa.md', '✘')).toBe('red')
  expect(await color('decision:2026-11-13T15:08:00Z:pilot-04.md', '↻')).toBe('blue')
  await ui.unmount()
})

test('Enter opens the detail: rationale of the Pilot, suggestion and reason of the finding', async ($, on) => {
  await bind($, on, during)

  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })
    const rationale = /two minor findings call for a contract adjustment/

    expect(await text(ui, rationale)).toBeUndefined()
    await ui.press({ key: 'decision:2026-11-13T14:02:10Z:pilot-01.md' })
    expect(await text(ui, rationale)).toBeDefined()
    await ui.press({ key: 'decision:2026-11-13T14:02:10Z:pilot-01.md' })
    expect(await text(ui, rationale)).toBeUndefined()

    await ui.press({ key: 'finding:F1:AttachmentBadge:42' })
    expect(await text(ui, 'Suggestion: use guard let')).toBeDefined()
    expect(await text(ui, /^F1 · blocking · AttachmentBadge:42$/)).toBeDefined()

    await ui.press({ key: 'finding:F4:Badge.swift:10' })
    expect(await text(ui, 'Suggestion: use guard let')).toBeUndefined()
    expect(await text(ui, 'Reason: outside the contract')).toBeDefined()
    await ui.press({ key: 'finding:F4:Badge.swift:10' })
    await ui.unmount()
  }
})

test('final gate on success: your turn, ready for review and the options', async ($, on) => {
  await bind($, on, atFinalGate)

  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })

    expect(await text(ui, /your turn/)).toBeDefined()
    expect(await text(ui, /READY FOR REVIEW/)).toBeDefined()
    expect(await text(ui, /FAILURE/)).toBeUndefined()
    expect(await text(ui, /7\/7/)).toBe(`${'▰'.repeat(28)}   7/7`)
    expect(await text(ui, /◉$/)).toMatch(/^(?:●━+){6}◉$/)
    expect(await text(ui, /^commit /)).toBe('commit 9f3c2e1a · QA r04 pass · review-02 approve')
    expect(await text(ui, /contracts/)).toBe('2 contracts · 4 rounds · 2 reviews')
    expect(await Promise.all([/^✓ \d+ fixed/, /^⊘ \d+ rejected/, /^● \d+ open/].map(p => text(ui, p)))).toEqual(
      ['✓ 3 fixed', '⊘ 1 rejected', '● 0 open'],
    )
    expect(await text(ui, '⊘ F4 yagni · outside the contract')).toBeDefined()
    expect(await options(ui)).toEqual(SUBMIT)
    expect(await text(ui, 'DECISIONS')).toBeUndefined()
    expect(await text(ui, /^collect +contract/)).toBeUndefined()
    await ui.unmount()
  }
})

test('the final gate waits for the guidance after a Fix without text', async ($, on) => {
  await bind($, on, { ...atFinalGate, 'run.md': f.withFields(f.runFinal, { 'next action': 'guide the final adjustment' }) })
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await text(ui, /your turn/)).toBeDefined()
  expect(await text(ui, 'Describe what to fix in the Fire conversation.')).toBeDefined()
  expect(await options(ui)).toEqual([])
  await ui.unmount()
})

const pilot02 = (...rows: string[]) => `# Pilot 02
- run: 20261113T140000Z
- gate: review-01
- option: Fix a selection
- answer: fix F1 F3
- rationale: the rest does not need a round

## Findings
| Id | Severity | Action | Reason |
|---|---|---|---|
| F1 | blocking | fix | crash in production |
${rows.join('\n')}
| F3 | minor | fix | less code |
| F4 | minor | reject | outside the contract |
`
const HISTORY = pilot02('| F2 | minor | deferred | rewrites-history |')
const reviewWithF3 = f.review2.replace(
  '|---|---|---|---|---|\n',
  '|---|---|---|---|---|\n| F3 | minor | Badge.body | shrink | simplify the body |\n',
)

/** What the final gate says about the open findings: the count, the options and whether each text appears. */
const FINAL_GATES: { name: string; files: Record<string, string>; open: string; options: string[]; shows: string[] }[] = [
  {
    name: 'with open findings recommends Fix',
    files: { 'pilot-02.md': '', 'review-02.md': '' },
    open: '● 4 open',
    options: FIX,
    shows: ['F1 force unwrap · AttachmentBadge:42', '1 blocking and 3 minor need a fix'],
  },
  {
    name: 'with only a history item recommends Submit, with the reason in place of the location',
    files: { 'pilot-02.md': HISTORY },
    open: '● 1 open',
    options: SUBMIT,
    shows: ['F2 reuse · rewrites-history'],
  },
  {
    name: 'with only a docs-only item in the last review recommends Submit, like final.py',
    files: { 'pilot-02.md': pilot02('| F2 | minor | deferred | docs-only |'), 'review-02.md': '' },
    open: '● 3 open',
    options: SUBMIT,
    shows: ['F2 reuse · docs-only', 'nothing needs a fix'],
  },
  {
    name: 'with minor deferred (the round with only minor already used) recommends Submit',
    files: {
      'pilot-02.md': HISTORY,
      'review-02.md': reviewWithF3,
      'pilot.md': f.journalFinal.replace('| final | stage-start | - |', '| final | stage-start | minor deferred |'),
    },
    open: '● 2 open',
    options: SUBMIT,
    shows: ['F3 shrink · Badge.body'],
  },
  {
    name: 'with a history item and another open one recommends Fix',
    files: { 'pilot-02.md': HISTORY, 'review-02.md': reviewWithF3 },
    open: '● 2 open',
    options: FIX,
    shows: ['F3 shrink · Badge.body', 'F2 reuse · rewrites-history'],
  },
  {
    name: 'with a minor of the contract cap recommends Fix',
    files: {
      'contract-r2-critique.md': f.critique2,
      'pilot-03.md':
        '# Pilot 03\n- gate: contract\n- option: Approve\n- answer: -\n\n## Findings\n| Id | Severity | Action | Reason |\n|---|---|---|---|\n| C2 | minor | deferred | cap |\n',
    },
    open: '● 1 open',
    options: FIX,
    shows: ['C2 ontology · cap'],
  },
  {
    name: 'with a critique finding the human accepted recommends Submit, like final.py',
    files: { 'contract-r2-critique.md': f.critique2 },
    open: '● 1 open',
    options: SUBMIT,
    shows: ['C2 ontology · contract-r1'],
  },
]

for (const { name, files, open, options: expected, shows } of FINAL_GATES) {
  test(`final gate ${name}`, async ($, on) => {
    const all = Object.entries({ ...atFinalGate, ...files }).filter(([, content]) => content)
    await bind($, on, Object.fromEntries(all))
    const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
    expect(await text(ui, /^● \d+ open/)).toBe(open)
    expect(await options(ui)).toEqual(expected)
    for (const shown of shows) expect(await text(ui, shown)).toBe(shown)
    await ui.unmount()
  })
}

test('after Submit for review: the pane shows the outcome and the final decision', async ($, on) => {
  await bind($, on, {
    ...atFinalGate,
    'run.md':
      f.withFields(f.runFinal, { phase: 'completed', 'next action': 'none' }) +
      '- 2026-11-13T15:48:00Z approval final: "Submit for review"\n',
    'pilot.md': `${f.journalFinal}| 2026-11-13T15:48:00Z | final | end | Submit for review | human answer | - |\n`,
  })
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await text(ui, /^✔ completed/)).toBe('✔ completed · Submit for review')
  expect(await text(ui, /^⧗ none/)).toBeUndefined()
  expect(await text(ui, /final +submit for review +human answer/)).toBeDefined()
  await ui.unmount()
})

test('final gate after an adjustment final: the totals count the whole run', async ($, on) => {
  await bind($, on, {
    ...atFinalGate,
    'run.md': `${f.runFinal}- 2026-11-13T15:47:00Z adjustment final: "one more adjustment"\n`,
    'pilot.md': `${f.journalFinal}| 2026-11-13T16:10:00Z | review | report | APPROVE | 0 findings | review-03.md |\n| 2026-11-13T16:11:00Z | final | stage-start | - | ready for review | - |\n`,
  })
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await text(ui, /contracts/)).toBe('2 contracts · 4 rounds · 3 reviews')
  await ui.unmount()
})

test('final gate on failure: FAILURE with the reason and the options of the failure', async ($, on) => {
  await bind($, on, { 'run.md': f.runFailure, 'pilot.md': f.journalFailure, 'ticket.md': ticket })

  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await text(ui, /your turn/)).toBeDefined()
    expect(await text(ui, /FAILURE/)).toBe('✘ FAILURE · two failed attempts at the same fix')
    expect(await text(ui, /READY FOR REVIEW/)).toBeUndefined()
    expect(await options(ui)).toEqual(['1  Fix', '2  Revise the contract', '3  Close'])
    await ui.unmount()
  }
})

// run.md is already at the final gate, but the journal does not have the result yet: the pane does not presume success.
const WITHOUT_RESULT = [
  ['without a final row in the journal', f.journalFinal.replace(/^.*\| final \| stage-start \|.*\n/m, '')],
  ['with only the end of an earlier final gate', `${f.journalFinal}| 2026-11-13T15:48:00Z | final | end | Fix | human answer | - |\n`],
] as const

for (const [name, journal] of WITHOUT_RESULT) {
  test(`final gate ${name}: waits for the result, without READY, FAILURE or options`, async ($, on) => {
    await bind($, on, { ...atFinalGate, 'pilot.md': journal })
    const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
    expect(await text(ui, /your turn/)).toBeDefined()
    expect(await text(ui, /waiting for the result/)).toBe('⧗ waiting for the result in the journal')
    expect(await text(ui, /READY FOR REVIEW|FAILURE/)).toBeUndefined()
    expect(await options(ui)).toEqual([])
    await ui.unmount()
  })
}

test('without a bound run the pane says how to bind one', async $ => {
  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect((await ui.find({ type: 'Text' }))?.text).toBe('No run bound · /fire-panel <RUN_ID>')
    await ui.unmount()
  }
})

const two = () => merge(worldOf(DIR, during), worldOf(OTHER, { ...during, 'ticket.md': f.ticketMd('PROJ-123', 'Another title') }))

test('with the run changed and not read yet, the pane shows loading and not the previous run', async ($, on) => {
  const clock = mock.clock(on, { now: Date.parse('2026-11-13T15:12:00Z') })
  let slow = false
  worldUnder(on, two(), {
    beforeList: async dir => {
      if (slow && dir === OTHER) await clock.sleep(1000)
    },
  })
  await writeRun($, DIR)

  slow = true
  const change = panel($, OTHER)
  await clock.settle()
  const loading = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await loading.find({ type: 'Text' }))?.text).toBe('Loading the run…')
  expect(await text(loading, /Pending attachment/)).toBeUndefined()
  await loading.unmount()

  await clock.advance(1000)
  await change
  const loaded = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await text(loaded, /Another title/)).toBeDefined()
  await loaded.unmount()
})

test('a reading of the previous run that ends after the change is discarded', async ($, on) => {
  let slow = false
  let wait = async () => {}
  worldUnder(on, two(), {
    beforeList: async dir => {
      if (slow && dir === DIR) await wait()
    },
  })
  const clock = await startSession($, on, '2026-11-13T15:12:00Z')
  wait = () => clock.sleep(1000)
  await writeRun($, DIR)

  slow = true
  await clock.advance(2000) // the periodic reading of DIR waits on the listing
  await panel($, OTHER)
  await clock.advance(1500) // the old listing ends, with the bound run already changed
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await text(ui, /Another title/)).toBeDefined()
  expect(await text(ui, /Pending attachment/)).toBeUndefined()
  await ui.unmount()
})
