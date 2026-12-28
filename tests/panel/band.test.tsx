import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

import * as f from './fixtures'
import { panel, startSession, worldOf, worldUnder, writeRun } from './world'

const BAND = {
  plugin: 'fire',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    maxRows: 10,
    bodyColumns: 100,
    scroll: { offset: 0, bodyRows: 9 },
    view: {},
  },
} as const

const SURFACES = ['terminal', 'desktop'] as const

const DIR = '/fire/PROJ-123/20261113T140000Z'
const OTHER = '/fire/PROJ-200/20261113T150000Z'
const ticket = f.ticketMd('PROJ-123', 'Pending attachment counter')

const during = {
  'run.md': f.run,
  'pilot.md': f.journalPane,
  'review-01.md': f.review1,
  'pilot-02.md': f.answer2,
  'ticket.md': ticket,
}
const atFinalGate = { 'run.md': f.runFinal, 'pilot.md': f.journalFinal, 'ticket.md': ticket }
const early = { 'run.md': f.run, 'pilot.md': f.journal, 'ticket.md': ticket }

/** The run in `DIR` with `files`, bound by the write of `run.md`. */
async function bind($: Engine, on: On, files: Record<string, string>) {
  mock.clock(on, { now: Date.parse('2026-11-13T15:12:00Z') })
  worldUnder(on, worldOf(DIR, files))
  await writeRun($, DIR)
}

/** The text of the band, or `undefined` when the panel draws none. */
async function band($: Engine, surface: (typeof SURFACES)[number] = 'terminal') {
  const ui = await $.ui.mount({ ...BAND, surface })
  const text = (await ui.find({ type: 'Text', text: /🔥/ }))?.text
  await ui.unmount()
  return text
}

test('the band shows the ticket, the bar, the stage, the round and the findings in progress', async ($, on) => {
  await bind($, on, during)
  for (const surface of SURFACES) {
    expect(await band($, surface)).toBe(
      `🔥 PROJ-123  ${'▰'.repeat(11)}${'▱'.repeat(2)} 6/7  review · round 3 · ⧗ 3 findings`,
    )
  }
})

test('at the final gate the bar is full and it says whose turn it is', async ($, on) => {
  await bind($, on, atFinalGate)
  expect(await band($)).toBe(`🔥 PROJ-123  ${'▰'.repeat(13)} 7/7  final · round 4 · ⏸ your turn`)
})

test('the band of a normal run follows the phase', async ($, on) => {
  await bind($, on, { 'run.md': f.runNormal, 'ticket.md': ticket })
  expect(await band($)).toBe(`🔥 PROJ-123  ${'▰'.repeat(7)}${'▱'.repeat(6)} 4/7  build · round 2`)
})

test('without a bound run there is no band of the plugin', async ($, on) => {
  // Nothing beneath the panel: what the engine would draw in the band.
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>engine</Text>
  })
  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect(await ui.find({ type: 'Text', text: /🔥/ })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: 'engine' })).toBeDefined()
    await ui.unmount()
  }
})

test('the band yields to a survey', async ($, on) => {
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>survey</Text>
  })
  await bind($, on, during)
  const ui = await $.ui.mount({ ...BAND, props: { ...BAND.props, hasSurvey: true }, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /🔥/ })).toBeUndefined()
  await ui.unmount()
})

/** The session with a stopped clock and the run in `DIR` bound; `write` replaces a file with the next `mtime`. */
async function session($: Engine, on: On, files: Record<string, string>) {
  const world = worldOf(DIR, files)
  const { toasts } = worldUnder(on, world)
  const clock = await startSession($, on, '2026-11-13T15:12:00Z')
  await writeRun($, DIR)

  let mtimeMs = 1000
  const write = (name: string, text: string) => world.set(`${DIR}/${name}`, { text, mtimeMs: ++mtimeMs })
  return { toasts, write, tick: () => clock.advance(2000), world }
}

test('binding a run with rows gives no toast, nor does the next tick', async ($, on) => {
  const { toasts, tick } = await session($, on, early)
  await tick()
  expect(toasts).toEqual([])
})

test('a new QA row in pilot.md becomes a toast at the next tick, only once', async ($, on) => {
  const { toasts, write, tick } = await session($, on, early)
  const pass = `${f.journal}| 2026-11-13T15:10:00Z | qa | report | PASS | 16 tests | round-04-qa.md |\n`

  write('pilot.md', pass)
  await tick()
  await tick()
  expect(toasts).toEqual(['Fire PROJ-123: QA r04 PASS'])

  write('pilot.md', `${pass}| 2026-11-13T15:20:00Z | qa | report | FAIL | E1 offline | round-05-qa-reask.md |\n`)
  await tick()
  expect(toasts).toEqual(['Fire PROJ-123: QA r04 PASS', 'Fire PROJ-123: QA r05 FAIL'])
})

test('contract approved and review approved without fixes become toasts; the other gates do not', async ($, on) => {
  const { toasts, write, tick } = await session($, on, early)

  write(
    'pilot.md',
    `${f.journal}| 2026-11-13T15:30:00Z | contract | gate | Adjust | 1 minor | pilot-03.md |\n| 2026-11-13T15:31:00Z | review | gate | Fix a selection | F9 | pilot-04.md |\n`,
  )
  await tick()
  expect(toasts).toEqual([])

  const contract = '- 2026-11-13T15:35:00Z approval contract-r3 [contract] (pilot): "Approve"\n'
  const contractRow = '| 2026-11-13T15:35:00Z | contract | gate | Approve | 0 findings | pilot-05.md |\n'
  write('run.md', f.run + contract)
  write('pilot.md', f.journal + contractRow)
  await tick()
  expect(toasts).toEqual(['Fire PROJ-123: contract r3 approved'])

  write('run.md', `${f.run}${contract}- 2026-11-13T15:50:00Z approval review-02 (pilot): "Approve without fixes"\n`)
  write(
    'pilot.md',
    `${f.journal}${contractRow}| 2026-11-13T15:50:00Z | review | gate | Approve without fixes | 0 findings | pilot-06.md |\n`,
  )
  await tick()
  expect(toasts).toEqual(['Fire PROJ-123: contract r3 approved', 'Fire PROJ-123: review-02 approved'])
})

test('entering the final gate becomes one toast; leaving and entering again announces it again', async ($, on) => {
  const { toasts, write, tick } = await session($, on, early)
  const waiting = f.withFields(f.run, { phase: 'awaiting-decision', 'next action': 'gate final autodrive' })

  write('run.md', waiting)
  await tick()
  expect(toasts).toEqual(['Fire PROJ-123: your turn · final gate'])

  // Another reading with the run still waiting for the human: it does not repeat.
  write('pilot.md', `${f.journal}| 2026-11-13T15:40:00Z | build | stage-start | - | fixing | - |\n`)
  await tick()
  expect(toasts.length).toBe(1)

  write('run.md', f.run)
  await tick()
  write('run.md', waiting)
  await tick()
  expect(toasts.length).toBe(2)
})

test('in a normal run, each question to the human becomes a toast with the next action', async ($, on) => {
  const { toasts, write, tick } = await session($, on, { 'run.md': f.runNormal, 'ticket.md': ticket })

  write('run.md', f.withFields(f.runNormal, { phase: 'awaiting-contract', 'next action': 'approval of contract-r3' }))
  await tick()
  write('run.md', f.withFields(f.runNormal, { phase: 'awaiting-decision', 'next action': 'limit of 5 rounds reached' }))
  await tick()
  await tick()
  expect(toasts).toEqual([
    'Fire PROJ-123: your turn · approval of contract-r3',
    'Fire PROJ-123: your turn · limit of 5 rounds reached',
  ])
})

test('the paused phase becomes one toast and the band shows the pause', async ($, on) => {
  const { toasts, write, tick } = await session($, on, early)

  write('run.md', f.withFields(f.run, { phase: 'paused', 'next action': "check the Pilot's sonnet preset" }))
  await tick()
  await tick()
  expect(toasts).toEqual(["Fire PROJ-123: paused · check the Pilot's sonnet preset"])
  expect(await band($)).toMatch(/ · ⏸ paused$/)
})

test('binding a run that is already at the final gate gives no toast', async ($, on) => {
  const { toasts, tick } = await session($, on, atFinalGate)
  await tick()
  expect(toasts).toEqual([])
})

test('changing the run with /fire-panel only announces the rows that arrive later', async ($, on) => {
  const { toasts, world, tick } = await session($, on, early)
  for (const [path, file] of worldOf(OTHER, { ...early, 'pilot.md': f.journalPane })) world.set(path, file)

  await panel($, OTHER)
  await tick()
  expect(toasts).toEqual([])

  world.set(`${OTHER}/pilot.md`, {
    text: `${f.journalPane}| 2026-11-13T16:00:00Z | qa | report | FAIL | E9 | round-03-qa.md |\n`,
    mtimeMs: 5000,
  })
  await tick()
  expect(toasts).toEqual(['Fire PROJ-123: QA r03 FAIL'])
})
