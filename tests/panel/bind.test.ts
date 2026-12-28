import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

import { read } from '../../hooks/reading'
import * as f from './fixtures'
import { bound, merge, panel, readerOf, startSession, worldOf, worldUnder, writeRun } from './world'
import type { World } from './world'

const A = '/fire/PROJ-1/20261113T140000Z'
const B = '/fire/PROJ-2/20261113T150000Z'

/** Files of a full run, with the names Fire writes. */
const fullRun = (dir: string, text = f.run): World =>
  worldOf(dir, {
    'run.md': text,
    'pilot.md': f.journal,
    'ticket.md': f.ticketMd('PROJ-123', 'Pending attachment counter'),
    'contract-r1-critique.md': f.critique1,
    'contract-r2-critique.md': f.critique2,
    'review-01.md': f.review1,
    'pilot-01.md': f.answer1,
    'pilot-02.md': f.answer2,
    'not-read.md': 'outside the list',
  })

for (const [name, text] of [['auto drive', f.run], ['normal', f.runNormal]] as const) {
  test(`writing the run.md of a run binds it: ${name}`, async ($, on) => {
    const { opened } = worldUnder(on, fullRun(A, text))
    await writeRun($, A)
    expect(await bound($)).toBe(A)
    expect(opened).toEqual(['fire'])
  })
}

test('editing the run.md binds the run', async ($, on) => {
  const { opened } = worldUnder(on, fullRun(A))
  await $.tool.call({ tool: 'Edit', file_path: `${A}/run.md`, old_string: 'a', new_string: 'b' })
  expect(await bound($)).toBe(A)
  expect(opened).toEqual(['fire'])
})

test('a key without a number and a folder with spaces bind too', async ($, on) => {
  const dir = '/home/some one/fire out/count-attachments/20261113T140000Z'
  worldUnder(on, fullRun(dir, f.runNormal))
  await writeRun($, dir)
  expect(await bound($)).toBe(dir)
})

test('a run.md of another protocol does not bind', async ($, on) => {
  const { opened } = worldUnder(on, fullRun(A, f.withFields(f.run, { protocol: 'fire-multiharness/1' })))
  await writeRun($, A)
  expect(await bound($)).toBe(null)
  expect(opened).toEqual([])
})

test('a write that is not of run.md is ignored', async ($, on) => {
  const { opened, readPaths } = worldUnder(on, fullRun(A))
  await $.tool.call({ tool: 'Write', file_path: `${A}/contract-r1.md`, content: f.run })
  await $.tool.call({ tool: 'Write', file_path: `${A}/run.md.bak`, content: f.run })
  await $.tool.call({ tool: 'Write', file_path: '/repo/docs/run.md', content: f.run })
  await $.tool.call({ tool: 'Bash', command: 'ls /fire/PROJ-1' })
  expect(await bound($)).toBe(null)
  expect(opened).toEqual([])
  expect(readPaths).toEqual([])
})

test('a live run does not lose the panel to another one', async ($, on) => {
  const { opened } = worldUnder(on, merge(fullRun(A), fullRun(B)))
  await writeRun($, A)
  await writeRun($, B)
  expect(await bound($)).toBe(A)
  expect(opened).toEqual(['fire'])
})

for (const phase of ['completed', 'closed']) {
  test(`a new run takes the panel of the ${phase} one`, async ($, on) => {
    const { opened } = worldUnder(on, merge(fullRun(A, f.withFields(f.run, { phase })), fullRun(B)))
    await writeRun($, A)
    await writeRun($, B)
    expect(await bound($)).toBe(B)
    expect(opened).toEqual(['fire', 'fire'])
  })
}

test('a new run takes the panel of the one that vanished', async ($, on) => {
  const world = merge(fullRun(A), fullRun(B))
  worldUnder(on, world)
  await writeRun($, A)
  for (const path of [...world.keys()]) if (path.startsWith(`${A}/`)) world.delete(path)
  await writeRun($, B)
  expect(await bound($)).toBe(B)
})

test('off unbinds; the same run does not come back on its own, another one does', async ($, on) => {
  mock.env(on, { FIRE_OUT: '/fire' })
  worldUnder(on, merge(fullRun(A), fullRun(B)))
  await writeRun($, A)

  expect((await panel($, 'off')).text).toBe(`Panel unbound from ${A}`)
  expect((await panel($, 'off')).text).toBe('No run bound.')
  await writeRun($, A)
  expect(await bound($)).toBe(null)

  await writeRun($, B)
  expect(await bound($)).toBe(B)
  await panel($, 'off')

  await panel($, A)
  expect(await bound($)).toBe(A)
})

test('the command changes the bound run by RUN_ID', async ($, on) => {
  mock.env(on, { FIRE_OUT: '/fire' })
  const { opened } = worldUnder(on, merge(fullRun(A), fullRun(B)))
  await writeRun($, A)

  const ran = await panel($, '20261113T150000Z')

  expect(ran.text).toBe(`Panel bound to ${B}`)
  expect(await bound($)).toBe(B)
  expect(opened).toEqual(['fire', 'fire'])
})

test('the command refuses a RUN_ID in more than one ticket', async ($, on) => {
  mock.env(on, { FIRE_OUT: '/fire' })
  const twin = '/fire/PROJ-9/20261113T140000Z'
  worldUnder(on, merge(fullRun(A), fullRun(twin)))
  expect((await panel($, '20261113T140000Z')).text).toBe(
    `More than one run with the RUN_ID 20261113T140000Z: ${A}, ${twin}. Use the run_dir.`,
  )
  expect(await bound($)).toBe(null)
})

test('the command refuses a run of another protocol and keeps the bound one', async ($, on) => {
  mock.env(on, { FIRE_OUT: '/fire' })
  worldUnder(on, merge(fullRun(A), fullRun(B, f.withFields(f.run, { protocol: 'fire-multiharness/1' }))))
  await writeRun($, A)
  expect((await panel($, '20261113T150000Z')).text).toBe(`${B} is not a fire/2 run; the panel cannot read it.`)
  expect(await bound($)).toBe(A)
})

test('the command accepts an absolute run_dir', async ($, on) => {
  mock.env(on, {})
  worldUnder(on, fullRun(B))
  await panel($, `${B}/`)
  expect(await bound($)).toBe(B)
})

test('the command uses the default FIRE_OUT', async ($, on) => {
  const dir = '/home/user/.fire-out/PROJ-2/20261113T150000Z'
  mock.env(on, { HOME: '/home/user' })
  worldUnder(on, fullRun(dir))
  await panel($, '20261113T150000Z')
  expect(await bound($)).toBe(dir)
})

test('the command refuses a run that does not exist and keeps the bound one', async ($, on) => {
  mock.env(on, { FIRE_OUT: '/fire' })
  worldUnder(on, fullRun(A))
  await writeRun($, A)
  for (const args of ['20261113T999999Z', 'anything', '/fire/PROJ-9/20261113T000000Z']) {
    expect((await panel($, args)).text).toContain('No run found')
  }
  expect(await bound($)).toBe(A)
})

test('the command without an argument shows the bound run', async ($, on) => {
  worldUnder(on, fullRun(A))
  expect((await panel($)).text).toContain('No run bound')
  await writeRun($, A)
  expect((await panel($)).text).toContain(A)
})

test('the bound run survives a reload', async ($, on) => {
  // What the session kept from before the reload: run A already bound.
  const writes: unknown[] = []
  on('state.get', () => ({ value: { value: A, version: 1 } }))
  on('state.set', (_, e) => {
    writes.push(e.value)
    return { value: { isSet: true, version: 2 } }
  })
  const { opened } = worldUnder(on, merge(fullRun(A), fullRun(B)))
  await writeRun($, B)
  expect(writes).toEqual([])
  expect(opened).toEqual([])
  expect((await panel($)).text).toContain(A)
})

test('the periodic reading only rereads what changed', async ($, on) => {
  const world = fullRun(A)
  const { readPaths } = worldUnder(on, world)
  const clock = await startSession($, on, '2026-11-13T13:00:00Z')
  await writeRun($, A)
  const start = readPaths.length

  await clock.advance(2000)
  expect(readPaths.length).toBe(start)

  world.set(`${A}/pilot.md`, { text: f.journal, mtimeMs: 2000 })
  await clock.advance(2000)
  expect(readPaths.slice(start)).toEqual([`${A}/pilot.md`])

  await clock.advance(2000)
  expect(readPaths.length).toBe(start + 1)
})

test('read assembles the snapshot from the fixtures', async () => {
  const snapshot = (await read(readerOf(fullRun(A)), A, null))?.snapshot
  const status = (id: string) => snapshot?.findings.find(a => a.id === id)?.status

  expect(snapshot?.run.phase).toBe('review')
  expect(snapshot?.title).toBe('Pending attachment counter')
  expect(snapshot?.events.length).toBe(6)
  expect(snapshot?.progress).toMatchObject({ stage: 'review', index: 6, yourTurn: false })
  expect(snapshot?.counters).toEqual({ contract: [2, 3], round: [3, 5], review: [1, 3] })
  expect(snapshot?.isPiloted).toBe(true)
  expect(['F1', 'F4', 'C1', 'C2'].map(status)).toEqual(['in-progress', 'rejected', 'resolved', 'open'])
  expect(Object.keys(snapshot?.mtimes ?? {}).sort()).toEqual([
    'contract-r1-critique.md',
    'contract-r2-critique.md',
    'pilot-01.md',
    'pilot-02.md',
    'pilot.md',
    'review-01.md',
    'run.md',
    'ticket.md',
  ])
})

test('read prefers the -retry of the critique and of the review to the invalid report', async () => {
  const world = merge(
    fullRun(A),
    worldOf(A, {
      'contract-r2-critique.md': '# Critique contract-r2\ngarbage\n',
      'contract-r2-critique-retry.md': f.critique2,
      'review-01.md': '# Review 01\ngarbage\n',
      'review-01-retry.md': f.review1,
    }),
  )
  const snapshot = (await read(readerOf(world), A, null))?.snapshot
  expect(snapshot?.reviews).toBe(1)
  expect(snapshot?.findings.find(a => a.id === 'C2')?.origin).toBe('critique')
  expect(snapshot?.findings.find(a => a.id === 'F1')).toMatchObject({ origin: 'review', status: 'in-progress' })
})

test('read returns the same reading without a change and redoes it with a new mtime or a removed file', async () => {
  const world = fullRun(A)
  const reader = readerOf(world)
  const first = await read(reader, A, null)
  expect(await read(reader, A, first)).toBe(first)

  world.set(`${A}/run.md`, { text: f.withFields(f.run, { round: '04' }), mtimeMs: 2000 })
  const second = await read(reader, A, first)
  expect(second?.snapshot.run.round).toBe('04')
  expect(second?.snapshot.counters.round).toEqual([4, 5])

  world.delete(`${A}/review-01.md`)
  const third = await read(reader, A, second)
  expect(third?.snapshot.mtimes['review-01.md']).toBeUndefined()
  expect(third?.snapshot.findings.some(a => a.id === 'F1')).toBe(false)

  // Another run takes nothing from the previous one.
  for (const [path, file] of fullRun(B, f.runNormal)) world.set(path, file)
  const other = await read(reader, B, third)
  expect(other?.dir).toBe(B)
  expect(other?.snapshot.run.autodrive).toBe(false)
})

test('read keeps the previous reading when the folder vanishes, only for the same run', async () => {
  const world = fullRun(A)
  const reader = readerOf(world)
  const first = await read(reader, A, null)
  world.clear()
  expect(await read(reader, A, first)).toBe(first)
  expect(await read(reader, B, first)).toBe(null)
})

// In Bash, only the command that writes the run.md binds.
const writing = [
  `printf x >> "${A}/run.md" && echo ok`,
  `echo x > ${A}/run.md`,
  `cat new.md | tee -a ${A}/run.md`,
  `sed -i '' 's/a/b/' ${A}/run.md`,
  `sed -i.bak -e 's/a/b/' "${A}/run.md"`,
  `mv ${A}/run.md.tmp ${A}/run.md`,
  `cp /tmp/new.md "${A}/run.md" && echo ok`,
  `sed -i '' 's|phase: .*|phase: qa|' ${A}/run.md`,
  `sed -i '' 's/a/b/;s/c/d/' ${A}/run.md`,
  `echo "a; b" > "${A}/run.md"`,
]
const reading = [
  `cat ${A}/run.md`,
  `grep phase ${A}/run.md`,
  `sed -n 1p ${A}/run.md`,
  `cat ${A}/run.md > /tmp/copy.md`,
  `cp ${A}/run.md ${A}/run.md.bak`,
  `mv ${A}/run.md /tmp/old.md`,
  `tee /tmp/copy.md < ${A}/run.md`,
  `echo ${A}/run.md`,
  `echo "note > ${A}/run.md"`,
  `echo 'a | tee ${A}/run.md'`,
]

for (const command of writing) {
  test(`bash that writes binds: ${command}`, async ($, on) => {
    worldUnder(on, fullRun(A))
    await $.tool.call({ tool: 'Bash', command })
    expect(await bound($)).toBe(A)
  })
}

for (const command of reading) {
  test(`bash that only reads does not bind: ${command}`, async ($, on) => {
    const { opened, readPaths } = worldUnder(on, fullRun(A))
    await $.tool.call({ tool: 'Bash', command })
    expect(await bound($)).toBe(null)
    expect(opened).toEqual([])
    expect(readPaths).toEqual([])
  })
}

const failures = {
  denied: { deny: 'denied by policy' },
  'with an error': { isError: true, result: 'failed' },
} as const

for (const [name, call] of Object.entries(failures)) {
  for (const input of [
    { tool: 'Write', file_path: `${A}/run.md`, content: f.run },
    { tool: 'Edit', file_path: `${A}/run.md`, old_string: 'a', new_string: 'b' },
    { tool: 'Bash', command: `echo x >> ${A}/run.md` },
  ] as const) {
    test(`${input.tool} ${name} does not bind`, async ($, on) => {
      const { opened } = worldUnder(on, fullRun(A), { call })
      await $.tool.call(input)
      expect(await bound($)).toBe(null)
      expect(opened).toEqual([])
    })
  }
}

/** The session started at 13:00 UTC over `world`, with `FIRE_OUT=/fire`; `tick` advances the scan interval. */
async function scanningSession($: Engine, on: On, world: World, call?: { result: { stdout: string; stderr: string } }) {
  mock.env(on, { FIRE_OUT: '/fire' })
  const { opened } = worldUnder(on, world, call ? { call } : {})
  const clock = await startSession($, on, '2026-11-13T13:00:00Z')
  return { opened, tick: () => clock.advance(10000) }
}

test('the scan binds a run this session created, cited in a command', async ($, on) => {
  const { opened, tick } = await scanningSession($, on, fullRun(A, f.runNormal))
  await $.tool.call({ tool: 'Bash', command: 'python3 collect.py text --run-id 20261113T140000Z --fire-out "$OUT"' })
  await tick()
  expect(await bound($)).toBe(A)
  expect(opened).toEqual(['fire'])
})

test('the scan binds a run whose RUN_ID only appeared in the output of a command', async ($, on) => {
  const { tick } = await scanningSession($, on, fullRun(A, f.runNormal), {
    result: { stdout: `run_dir: ${A}\n`, stderr: '' },
  })
  await $.tool.call({ tool: 'Bash', command: 'RUN_ID=$(date -u +%Y%m%dT%H%M%SZ) sh start.sh' })
  await tick()
  expect(await bound($)).toBe(A)
})

test('the scan leaves alone the run of another session', async ($, on) => {
  const { opened, tick } = await scanningSession($, on, fullRun(A, f.runNormal))
  await $.tool.call({ tool: 'Bash', command: 'npm test' })
  await tick()
  expect(await bound($)).toBe(null)
  expect(opened).toEqual([])
})

test('the scan ignores a run older than the session or already finished', async ($, on) => {
  const old = '/fire/PROJ-3/20261113T120000Z'
  const finished = '/fire/PROJ-4/20261113T140000Z'
  const world = merge(fullRun(old), fullRun(finished, f.withFields(f.run, { phase: 'completed' })))
  const { opened, tick } = await scanningSession($, on, world)
  await $.tool.call({ tool: 'Bash', command: `cat ${old}/ticket.md ${finished}/ticket.md` })
  await tick()
  expect(await bound($)).toBe(null)
  expect(opened).toEqual([])
})

test('the scan does not take back the run unbound by off', async ($, on) => {
  const { tick } = await scanningSession($, on, fullRun(A))
  await $.tool.call({ tool: 'Bash', command: `ls ${A}` })
  await tick()
  expect(await bound($)).toBe(A)
  await panel($, 'off')
  await tick()
  expect(await bound($)).toBe(null)
})
