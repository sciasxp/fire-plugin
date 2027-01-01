// The live panel of a Fire run: a pane, a band above the prompt and toasts. It only reads the run files, and Fire does
// not depend on it. In auto drive, it also refuses the commands that would stop the run at a permission prompt.

import { atom, read, update } from 'claude-code'
import type { Elements, EngineInterface, Register, RenderElement } from 'claude-code'

import { refusal } from './guard'
import {
  counters,
  decisions,
  GUIDE_FINAL,
  isPiloted,
  isTerminal,
  localTime,
  parseRun,
  progress,
  PROTOCOL,
  rationale,
  STAGES,
} from './parse'
import type { Decision, Finding, JournalEvent, Stage } from './parse'
import { read as readRun } from './reading'
import type { Reading } from './reading'

const PANE = 'fire'
const COMMAND = 'fire-panel'
const READ_MS = 2000
const SCAN_MS = 10000

// The run bound to this session; `null` until the first one.
const runDir = atom({ plugin: 'fire', key: 'runDir' } as const, null as string | null)

const RUN_ID = /^\d{8}T\d{6}Z$/
const RUN_IDS = /\b\d{8}T\d{6}Z\b/g
/** `<anything>/<TICKET>/<RUN_ID>/run.md` as a whole absolute path; group 1 is the `run_dir`. */
const RUN_MD = /^(\/.*\/[A-Za-z0-9][\w.-]*\/\d{8}T\d{6}Z)\/run\.md$/
/** The same path inside a shell command, without spaces. */
const RUN_MD_IN_COMMAND = /(\/[^\s'"=]*\/[A-Za-z0-9][\w.-]*\/\d{8}T\d{6}Z)\/run\.md(?![\w./-])/g

// Only in the memory of the module: after a reload the next reading redoes everything.
let reading: Reading | null = null
// The instant of `session.start` and of the last scan (ms); `0` until the clock answers.
let sessionStart = 0
let lastScan = 0
/** RUN_IDs that appeared in this session's commands: the scan only binds a run of this session. */
const cited = new Set<string>()
/** Runs this session writes: only their driver is guarded, never a session that just cites one. */
const driven = new Set<string>()
/** A `record.py` call that changes the run it names: the other way the orchestrator writes `run.md`. */
const RECORDED_RUN = /\brecord\.py["']?\s+(?:state|write|note)\s+["']?(\/[^\s'"]+?)\/?(?=["'\s]|$)/g
/** Runs the person unbound with `/fire-panel off`: only the command binds them again. */
const ignored = new Set<string>()
/** Commands already refused in auto drive, by agent: the same one again goes to the human. */
const refused = new Set<string>()
/** The row (decision or finding) with the detail open in the pane. */
let openRow: string | null = null
/** What the toasts already saw of the run: the rows of the journal and what the run was waiting for. */
let announced: { dir: string; seen: Set<string>; waiting: string } | null = null

const ticketOf = ({ dir, snapshot }: Reading) => snapshot.run.ticket || dir.split('/').at(-2) || ''

const warn = ($: EngineInterface, error: unknown) =>
  $.ui.log(`fire: ${error instanceof Error ? error.message : String(error)}`)

/** The `run_dir`s an argument names: the absolute path, or the RUN_ID in `<FIRE_OUT>/*`. */
async function findRuns($: EngineInterface, arg: string): Promise<string[]> {
  const exists = (dir: string) => $.fs.exists(`${dir}/run.md`).catch(() => false)
  if (arg.startsWith('/')) {
    const dir = arg.replace(/\/+$/, '')
    return (await exists(dir)) ? [dir] : []
  }
  if (!RUN_ID.test(arg)) return []

  const home = await $.env.get('HOME')
  const root = ((await $.env.get('FIRE_OUT')) || (home ? `${home}/.fire-out` : '')).replace(/\/+$/, '')
  if (!root) return []
  const tickets = await $.fs.list(root).catch(() => [])
  const dirs = tickets.filter(t => t.kind === 'dir').map(t => `${root}/${t.name}/${arg}`)
  const found = await Promise.all(dirs.map(exists))
  return dirs.filter((_, i) => found[i])
}

/** The fields of the `run.md` in `dir`; `undefined` without the file or in another protocol. */
async function runIn($: EngineInterface, dir: string) {
  const text = await $.fs.read(`${dir}/run.md`).catch(() => undefined)
  const run = text === undefined ? undefined : parseRun(text)
  return run?.protocol === PROTOCOL ? run : undefined
}

/** The instant of the `RUN_ID` (`20261113T140000Z`) that names the folder of the run. */
function startOf(dir: string): number | undefined {
  const m = dir.split('/').at(-1)?.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$/)
  const ms = m ? Date.parse(`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6]}Z`) : NaN
  return Number.isNaN(ms) ? undefined : ms
}

/**
 * Without a bound run, binds the newest live one that was created after this session started and that one of its
 * commands cited. This way the panel also opens when `run.md` is written through a shell variable. Runs at most once
 * every `SCAN_MS`.
 */
async function scan($: EngineInterface) {
  const now = await $.clock.now().catch(() => 0)
  if (!sessionStart || !now || now - lastScan < SCAN_MS) return
  lastScan = now

  const recent = [...cited].filter(id => (startOf(id) ?? 0) >= sessionStart).sort().reverse()
  for (const id of recent) {
    for (const dir of await findRuns($, id)) {
      const run = await runIn($, dir)
      if (run && !isTerminal(run)) await bind($, dir)
      if (await read($, runDir)) return
    }
  }
}

async function refresh($: EngineInterface) {
  try {
    let dir = await read($, runDir)
    if (!dir) {
      await scan($)
      dir = await read($, runDir)
    }
    const next = dir ? await readRun({ list: p => $.fs.list(p), read: p => $.fs.read(p) }, dir, reading) : null
    // The bound run changed during the reading: this one is of another run, and whoever changed it already rereads.
    if ((await read($, runDir)) !== dir) return
    if (next === reading) return
    reading = next
    if (next) announce($, next)
    $.ui.invalidate('ui.render')
  } catch (error) {
    warn($, error)
  }
}

const open = ($: EngineInterface) => $.ui.open({ id: PANE, title: 'Fire' })

/** `text` with the quoted content replaced by `_`, so that a quoted `|`, `;`, `&` or `>` does not count. */
function withoutQuoted(text: string): { text: string; isOpen: boolean } {
  let quote = ''
  let out = ''
  for (let i = 0; i < text.length; i++) {
    const c = text[i] ?? ''
    if (c === '\\' && quote !== "'") {
      out += '__'
      i++
    } else if (quote) {
      out += c === quote ? c : '_'
      if (c === quote) quote = ''
    } else {
      if (c === '"' || c === "'") quote = c
      out += c
    }
  }
  return { text: out, isOpen: quote !== '' }
}

/**
 * The `run_dir` of a `run.md` the command writes: `>`/`>>` to the path, `tee`, `sed -i`, or the path as the destination
 * of `mv`/`cp`. Reading it (`cat`, `grep`) does not count, nor does a path cited inside a quoted argument.
 */
function runWrittenBy(command: string): string | undefined {
  for (const m of command.matchAll(RUN_MD_IN_COMMAND)) {
    const { text: before, isOpen } = withoutQuoted(command.slice(0, m.index).replace(/["']$/, '').trimEnd())
    if (isOpen) continue
    const after = command.slice(m.index + m[0].length)
    const cmd = (before.split(/&&|\|\||[|;&\n]/).pop() ?? '').trim().replace(/^(?:sudo\s+|\w+=\S*\s+)+/, '')
    // `< run.md` only feeds the input of the command.
    const writes =
      !before.endsWith('<') &&
      (before.endsWith('>') ||
        /^tee\b/.test(cmd) ||
        (/^sed\b/.test(cmd) && /\s(?:-[A-Za-z]*i\S*|--in-place\S*)(?=\s)/.test(cmd)) ||
        (/^(?:mv|cp)\b/.test(cmd) && /^["']?\s*(?:$|[|;&)<>\n])/.test(after)))
    if (writes) return m[1]
  }
  return undefined
}

/** Binds the session to `dir`. A live run does not lose the panel to another; one that ended or vanished does. */
async function bind($: EngineInterface, dir: string | undefined) {
  try {
    if (!dir || ignored.has(dir)) return
    const previous = await read($, runDir)
    if (previous === dir) return
    const live = previous === null ? undefined : await runIn($, previous)
    if (live && !isTerminal(live)) return
    if (!(await runIn($, dir))) return
    // Only changes it if nobody changed the bound run during the readings.
    await update($, runDir, current => (current === previous ? dir : current))
    await open($)
    await refresh($)
  } catch (error) {
    warn($, error)
  }
}

/** This session wrote the `run.md` in `dir`: binds it and lets the auto drive guard apply. */
async function drive($: EngineInterface, dir: string | undefined) {
  if (dir) driven.add(dir)
  await bind($, dir)
}

/** The bound run is in auto drive and does not wait for the human: a permission prompt would stop it. */
async function isUnattended($: EngineInterface): Promise<boolean> {
  const dir = await read($, runDir)
  const text = dir && driven.has(dir) ? await $.fs.read(`${dir}/run.md`).catch(() => '') : ''
  if (!text || !isPiloted(text) || isTerminal(parseRun(text))) return false
  const { yourTurn, paused } = progress([], text)
  return !yourTurn && !paused
}

/** The tool ran: it was neither denied nor ended in an error. */
const succeeded = (ran: { deny?: string; isError?: true }) => ran.deny === undefined && ran.isError !== true

// ---- Pane ----

type Table = Pick<Elements['terminal'], 'Box' | 'Text' | 'Button'>

const STAGE_LABEL: Record<Stage, string> = {
  collect: 'collect',
  contract: 'contract',
  worktree: 'worktree',
  build: 'build',
  qa: 'QA',
  review: 'review',
  final: 'final',
}

const AMBER = '#ffb000'
const SEVERITY_COLOR = { blocking: 'red', minor: 'yellow' } as const
const SEVERITY_BADGE = { blocking: 'BLOCK', minor: 'minor' } as const
const STATUS_ICON = { open: '●', 'in-progress': '⧗', resolved: '✓', rejected: '⊘' } as const
const STATUS_COLOR = { open: 'yellow', 'in-progress': 'blue', resolved: 'green', rejected: undefined } as const

/** Width of each stage in the rail and in the labels: the glyph and the dashes up to the next one. */
const STEP = 10
const CELLS_PER_STAGE = 4

/** The rail `●━━◉──○` of the stages: what is behind (up to the `◉`) and what is ahead. */
function rail(index: number): { done: string; ahead: string } {
  return {
    done: `●${'━'.repeat(STEP - 1)}`.repeat(index - 1) + '◉',
    ahead: `${'─'.repeat(STEP - 1)}○`.repeat(STAGES.length - index),
  }
}

const railLabels = STAGES.map(s => STAGE_LABEL[s].padEnd(STEP)).join('').trimEnd()

const bar = (filled: number, total: number) => '▰'.repeat(filled) + '▱'.repeat(total - filled)

const meter = ([n, max]: readonly [number, number]) =>
  `${'▮'.repeat(Math.min(n, max))}${'▯'.repeat(Math.max(0, max - n))} ${n}/${max}`

const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`
const joined = (separator: string, ...parts: (string | false | undefined)[]) => parts.filter(Boolean).join(separator)
/** The cell of the journal or the field, with `-` as empty. */
const filled = (value: string | undefined) => (value === '-' ? '' : (value ?? ''))

/** `1h12` from one hour on; `42min` below it. */
function duration(ms: number): string {
  const minutes = Math.max(0, Math.floor(ms / 60000))
  return minutes < 60 ? `${minutes}min` : `${Math.floor(minutes / 60)}h${String(minutes % 60).padStart(2, '0')}`
}

/** `contract r2`, `QA r01`, `review-01`: what a `ref` of a decision or of the journal refers to. */
function refLabel(ref: string): string | undefined {
  const contract = ref.match(/^contract-r(\d+)$/)
  if (contract) return `contract r${contract[1]}`
  const qa = ref.match(/^round-(\d+)-qa(?:-reask)?\.md$/)
  if (qa) return `QA r${qa[1]}`
  return ref.match(/^(review-\d+)(?:-retry)?(?:\.md)?$/)?.[1]
}

/** The label of a journal row: a `gate` one takes the `ref` of the Pilot's decision with the same ISO. */
function eventLabel(ev: JournalEvent, ofRun: Decision[]): string {
  const paired = ev.event === 'gate' ? ofRun.find(d => d.pilot && d.iso === ev.iso)?.ref : undefined
  return refLabel(paired ?? ev.ref) ?? STAGE_LABEL[ev.stage]
}

/** A row of DECISIONS, from the journal or from `run.md`. */
type Entry = { iso: string; ref: string; label: string; decision: string; detail: string; full: string }

/** The rows of the journal and the decisions of `run.md` that have no journal row with the same ISO, by time. */
function entriesOf({ snapshot, texts }: Reading): Entry[] {
  const ofRun = decisions(texts['run.md'] ?? '')
  const fromJournal = snapshot.events
    .filter(ev => ev.event !== 'stage-start')
    .map(ev => ({
      iso: ev.iso,
      ref: ev.ref,
      label: eventLabel(ev, ofRun),
      decision: ev.event === 'failure' || ev.event === 'pause' ? ev.event : ev.decision.toLowerCase(),
      detail: filled(ev.detail),
      full: rationale(texts[ev.ref] ?? '') || filled(ev.detail),
    }))
  const fromRun = ofRun
    .filter(d => !snapshot.events.some(ev => ev.iso === d.iso))
    .map(d => ({ iso: d.iso, ref: d.ref, label: refLabel(d.ref) ?? d.ref, decision: d.kind, detail: d.text, full: d.text }))
  return [...fromJournal, ...fromRun].sort((a, b) => Date.parse(a.iso) - Date.parse(b.iso))
}

/** The glyph and the color of a decision. */
function icon(decision: string): { glyph: string; color?: string } {
  if (/^fail/.test(decision)) return { glyph: '✘', color: 'red' }
  if (decision === 'pause') return { glyph: '⏸', color: AMBER }
  if (/^(?:appro|pass|submit)/.test(decision)) return { glyph: '✔', color: 'green' }
  if (/^(?:adjust|fix|revise|request)/.test(decision)) return { glyph: '✎', color: AMBER }
  if (/^(?:guide|raise|limit)/.test(decision)) return { glyph: '↻', color: 'blue' }
  if (/^(?:reject|close)/.test(decision)) return { glyph: '⊘' }
  return { glyph: '·' }
}

type View = {
  reading: Reading
  /** The current instant, for the `⏱`; missing when the clock does not answer. */
  now?: number
  width: number
}

const blank = (t: Table) => <t.Text> </t.Text>

function header(t: Table, v: View): RenderElement {
  const { Box, Text } = t
  const { run, title, mtimes } = v.reading.snapshot
  const start = startOf(v.reading.dir)
  // A run that ended stops at the last write of its `run.md`.
  const end = isTerminal(run) ? mtimes['run.md'] : v.now
  return (
    <Box justifyContent="space-between" width={v.width}>
      <Text weight="bold" wrap="truncate-end">
        {`🔥 ${joined(' · ', ticketOf(v.reading), title)}`}
      </Text>
      {start !== undefined && end !== undefined ? <Text dimColor>{`⏱ ${duration(end - start)}`}</Text> : null}
    </Box>
  )
}

function advance(t: Table, v: View, atFinalGate: boolean): RenderElement {
  const { Box, Text } = t
  const { index, total } = v.reading.snapshot.progress
  const { done, ahead } = rail(index)
  return (
    <Box flexDirection="column">
      <Box gap={4}>
        <Box>
          <Text>{done}</Text>
          <Text dimColor>{ahead}</Text>
        </Box>
        {atFinalGate ? <Text color="yellow">⏸ your turn</Text> : null}
      </Box>
      {atFinalGate ? null : <Text dimColor>{railLabels}</Text>}
      {blank(t)}
      <Text>{`${bar(index * CELLS_PER_STAGE, total * CELLS_PER_STAGE)}   ${index}/${total}`}</Text>
    </Box>
  )
}

/** A row that opens a detail with Enter: `id` identifies it between drawings. */
function rowWithDetail($: EngineInterface, t: Table, id: string, children: RenderElement[], detail: string[]): RenderElement {
  const { Box, Button, Text } = t
  const toggle = () => {
    openRow = openRow === id ? null : id
    $.ui.invalidate('ui.render')
  }
  return (
    <Box flexDirection="column">
      <Button key={id} plain onPress={toggle}>
        {children}
      </Button>
      {openRow === id && (
        <Box flexDirection="column" paddingLeft={7}>
          {detail.filter(Boolean).map(line => (
            <Text dimColor wrap="wrap">
              {line}
            </Text>
          ))}
        </Box>
      )}
    </Box>
  )
}

function decisionList($: EngineInterface, t: Table, v: View): RenderElement | null {
  const { Box, Text } = t
  const entries = entriesOf(v.reading)
  if (!entries.length) return null
  const labelWidth = Math.max(...entries.map(e => e.label.length))
  const decisionWidth = Math.max(...entries.map(e => e.decision.length))
  return (
    <Box flexDirection="column">
      <Text weight="bold">DECISIONS</Text>
      {blank(t)}
      {entries.map(e => {
        const { glyph, color } = icon(e.decision)
        return rowWithDetail(
          $,
          t,
          `decision:${e.iso}:${e.ref}`,
          [
            <Text dimColor>{localTime(e.iso)}</Text>,
            <Text>{'  '}</Text>,
            <Text color={color}>{glyph}</Text>,
            <Text wrap="truncate-end">{`  ${e.label.padEnd(labelWidth)}  ${e.decision.padEnd(decisionWidth)}  ${e.detail}`}</Text>,
          ],
          [e.full],
        )
      })}
    </Box>
  )
}

/** Blocking before minor, without changing the order within the same severity. */
const blockingFirst = (list: Finding[]) => [
  ...list.filter(a => a.severity === 'blocking'),
  ...list.filter(a => a.severity !== 'blocking'),
]
const cut = (text: string, max: number) => (text.length > max ? `${text.slice(0, max - 1)}…` : text)

function findingList($: EngineInterface, t: Table, v: View): RenderElement | null {
  const { Box, Text } = t
  const { findings: list } = v.reading.snapshot
  if (!list.length) return null
  const by = (...statuses: Finding['status'][]) => list.filter(a => statuses.includes(a.status))
  const done = by('resolved', 'rejected')
  const idWidth = Math.max(...list.map(a => a.id.length))
  const summaryWidth = Math.min(32, Math.max(...list.map(a => a.summary.length)))
  const cells = Math.min(list.length, 10)

  const row = (a: Finding) => {
    const main = `${a.id.padEnd(idWidth)}  ${cut(a.summary, summaryWidth).padEnd(summaryWidth)}  `
    return rowWithDetail(
      $,
      t,
      `finding:${a.id}:${a.where}`,
      done.includes(a)
        ? [
            <Text color={STATUS_COLOR[a.status]} dimColor={a.status === 'rejected'}>{`${STATUS_ICON[a.status]}     `}</Text>,
            <Text dimColor wrap="truncate-end">
              {main + a.where}
            </Text>,
          ]
        : [
            <Text color={SEVERITY_COLOR[a.severity]} weight={a.severity === 'blocking' ? 'bold' : undefined}>
              {SEVERITY_BADGE[a.severity]}
            </Text>,
            <Text wrap="truncate-end">{`  ${main}`}</Text>,
            <Text dimColor wrap="truncate-end">
              {a.where}
            </Text>,
          ],
      [
        joined(' · ', a.id, a.severity, a.where),
        a.summary,
        a.detail ? `${a.origin === 'critique' ? 'Source' : 'Suggestion'}: ${a.detail}` : '',
        a.reason ? `Reason: ${a.reason}` : '',
      ],
    )
  }
  const count = (status: Finding['status'], name: string) => {
    const n = by(status).length
    return n ? (
      <Text color={STATUS_COLOR[status]} dimColor={status === 'rejected'}>{`${STATUS_ICON[status]} ${n} ${name}`}</Text>
    ) : null
  }
  const group = (name: string, status: Finding['status'], items: Finding[]) =>
    items.length ? (
      <Box flexDirection="column">
        {blank(t)}
        <Text color={STATUS_COLOR[status]} weight="bold">{`${STATUS_ICON[status]} ${name} (${items.length})`}</Text>
        {items.map(row)}
      </Box>
    ) : null

  return (
    <Box flexDirection="column">
      <Box gap={3}>
        <Text weight="bold">FINDINGS</Text>
        <Text>{`${bar(Math.round((done.length / list.length) * cells), cells)} ${done.length}/${list.length} resolved`}</Text>
      </Box>
      <Box gap={3}>
        {count('open', 'open')}
        {count('in-progress', 'in progress')}
        {count('resolved', 'fixed')}
        {count('rejected', 'rejected')}
      </Box>
      {group('OPEN', 'open', blockingFirst(by('open')))}
      {group('IN PROGRESS', 'in-progress', blockingFirst(by('in-progress')))}
      {group('RESOLVED', 'resolved', done)}
    </Box>
  )
}

/** The last journal event of `stage` whose `event` is one of `names`. */
const lastEvent = (events: JournalEvent[], stage: Stage, ...names: string[]) =>
  events.filter(ev => ev.stage === stage && names.includes(ev.event)).pop()

/** What the run is doing or waiting for, or its outcome when it ended. */
function situation({ snapshot: s }: Reading): string {
  const { run, progress: p } = s
  if (isTerminal(run)) {
    const answer = filled(lastEvent(s.events, 'final', 'end')?.decision)
    return joined(' · ', run.phase === 'completed' ? '✔ completed' : '⊘ closed', answer)
  }
  if (p.paused) return joined(' · ', '⏸ paused', run.nextAction)
  if (p.yourTurn) return joined(' · ', '⏸ your turn', run.nextAction)
  return run.nextAction && `⧗ ${run.nextAction}`
}

function duringTheRun($: EngineInterface, t: Table, v: View): RenderElement {
  const { Box, Text } = t
  const { run, counters: c, isPiloted, reviews } = v.reading.snapshot
  const place = joined(' · ', run.repository.split('/').filter(Boolean).pop(), run.branch)
  const revision = run.contract.match(/r\d+/)?.[0]
  const now = situation(v.reading)
  return (
    <Box flexDirection="column">
      {header(t, v)}
      {place ? <Text dimColor>{place}</Text> : null}
      {blank(t)}
      {advance(t, v, false)}
      {blank(t)}
      <Text>
        {isPiloted
          ? `contract ${meter(c.contract)}     round ${meter(c.round)}     review ${meter(c.review)}`
          : joined('     ', revision && `contract ${revision}`, `round ${meter(c.round)}`, reviews > 0 && plural(reviews, 'review'))}
      </Text>
      {now ? blank(t) : null}
      {now ? (
        <Text wrap="truncate-end" color={v.reading.snapshot.progress.yourTurn ? 'yellow' : undefined}>
          {now}
        </Text>
      ) : null}
      {blank(t)}
      {decisionList($, t, v)}
      {blank(t)}
      {findingList($, t, v)}
    </Box>
  )
}

/** Why the recommended option is what it is: what still needs a fix, by severity. */
function whyRecommended(list: Finding[]): string {
  const blocking = list.filter(a => a.severity === 'blocking').length
  const minor = list.length - blocking
  if (!list.length) return 'nothing needs a fix'
  return `${joined(' and ', blocking > 0 && `${blocking} blocking`, minor > 0 && `${minor} minor`)} ${list.length === 1 ? 'needs' : 'need'} a fix`
}

/**
 * Whether an open finding makes `Fix` the recommended option, by the rule of `scripts/final.py`: what the Pilot sent to
 * fix, `docs-only` and `rewrites-history` do not; of the critique, only the contract cap does. With `minor deferred`,
 * the review's `minor` without an answer waits for the human.
 */
function needsFix(a: Finding, minorDeferred: boolean): boolean {
  if (a.status !== 'open') return false
  if (a.deferral) return a.deferral === 'cap'
  return a.origin === 'review' && !(minorDeferred && a.severity === 'minor' && !a.reason)
}

function finalGate(t: Table, v: View): RenderElement {
  const { Box, Text } = t
  const { snapshot: s, texts } = v.reading
  const runText = texts['run.md'] ?? ''
  const ofRun = decisions(runText)
  // The result comes from the journal, not from run.md, which reaches the final gate first: without an opening after the
  // last `final | end`, the pane presumes neither success nor failure.
  const last = lastEvent(s.events, 'final', 'failure', 'stage-start', 'end')
  const failed = last?.event === 'failure'
  const succeededRun = last?.event === 'stage-start'
  const result = (ev: JournalEvent | undefined) => ev && `${eventLabel(ev, ofRun)} ${ev.decision.toLowerCase()}`
  const summary = joined(
    ' · ',
    s.run.lastCommit && `commit ${s.run.lastCommit.slice(0, 8)}`,
    result(lastEvent(s.events, 'qa', 'report')),
    result(lastEvent(s.events, 'review', 'report')),
  )

  const fixed = s.findings.filter(a => a.status === 'resolved')
  const rejected = s.findings.filter(a => a.status === 'rejected')
  const pending = s.findings.filter(a => a.status === 'open' || a.status === 'in-progress')
  const toFix = pending.filter(a => needsFix(a, last?.decision.toLowerCase() === 'minor deferred'))
  const guiding = s.run.nextAction === GUIDE_FINAL
  // On failure the recommended option is the one the reason points to, and the pane does not infer it.
  const options = guiding
    ? []
    : failed
      ? ['Fix', 'Revise the contract', 'Close']
      : succeededRun
        ? ['Submit for review', 'Fix', 'Close']
        : []
  const recommended = succeededRun ? (toFix.length ? 'Fix' : 'Submit for review') : ''
  // The totals are of the whole run: the reset of `adjustment final` only holds for the caps.
  const totals = counters(s.events, runText, { wholeRun: true })

  return (
    <Box flexDirection="column">
      {header(t, v)}
      {blank(t)}
      {advance(t, v, true)}
      {blank(t)}
      {failed ? (
        <Text color="red" weight="bold" wrap="wrap">
          {joined(' · ', '✘ FAILURE', filled(last?.detail))}
        </Text>
      ) : succeededRun ? (
        <Text color="green" weight="bold">
          ✔ READY FOR REVIEW
        </Text>
      ) : (
        <Text color="yellow">⧗ waiting for the result in the journal</Text>
      )}
      {blank(t)}
      {summary ? <Text dimColor>{summary}</Text> : null}
      <Text dimColor>
        {[plural(totals.contract[0], 'contract'), plural(totals.round[0], 'round'), plural(totals.review[0], 'review')].join(' · ')}
      </Text>
      {blank(t)}
      <Box gap={6}>
        <Text color="green">{`✓ ${fixed.length} fixed`}</Text>
        <Text dimColor>{`⊘ ${rejected.length} rejected`}</Text>
        <Text color="yellow">{`● ${pending.length} open`}</Text>
      </Box>
      {rejected.length + pending.length > 0 && blank(t)}
      {rejected.map(a => (
        <Text dimColor wrap="truncate-end">
          {`⊘ ${joined(' · ', `${a.id} ${a.summary}`, a.reason)}`}
        </Text>
      ))}
      {blockingFirst(pending).map(a => (
        <Box>
          <Text color={SEVERITY_COLOR[a.severity]}>{`● ${SEVERITY_BADGE[a.severity]}  `}</Text>
          <Text wrap="truncate-end">{joined(' · ', `${a.id} ${a.summary}`, a.reason || a.where)}</Text>
        </Box>
      ))}
      {blank(t)}
      {guiding && <Text color="yellow">Describe what to fix in the Fire conversation.</Text>}
      {options.length > 0 && succeededRun && <Text dimColor>{whyRecommended(toFix)}</Text>}
      {options.map((name, i) => (
        <Box>
          <Text>{`${i + 1}  ${name}`}</Text>
          {name === recommended && <Text dimColor>{'   (recommended)'}</Text>}
        </Box>
      ))}
    </Box>
  )
}

const frame = (t: Table, child: RenderElement): RenderElement => (
  <t.Box flexDirection="column" paddingLeft={2} paddingTop={1} paddingBottom={1}>
    {child}
  </t.Box>
)

// ---- Band and toasts ----

const BAND_CELLS = 13

/** `🔥 PROJ-123  ▰▰▰▰▰▰▰▰▰▰▰▱▱ 6/7  review · round 3 · ⧗ 3 findings`. */
function bandText(r: Reading): string {
  const { progress: p, counters: c, findings: list } = r.snapshot
  const inProgress = list.filter(a => a.status === 'in-progress').length
  const now = joined(
    ' · ',
    STAGE_LABEL[p.stage],
    `round ${c.round[0]}`,
    inProgress > 0 && `⧗ ${plural(inProgress, 'finding')}`,
    p.paused && '⏸ paused',
    p.yourTurn && '⏸ your turn',
  )
  return `🔥 ${ticketOf(r)}  ${bar(Math.round((p.index * BAND_CELLS) / p.total), BAND_CELLS)} ${p.index}/${p.total}  ${now}`
}

/** The text of the toast of a journal row that is a milestone, or `undefined`. */
function milestone(ev: JournalEvent, ofRun: Decision[]): string | undefined {
  const decision = ev.decision.toLowerCase()
  const label = eventLabel(ev, ofRun)
  if (ev.event === 'report' && ev.stage === 'qa') return `${label} ${ev.decision.toUpperCase()}`
  if (ev.event !== 'gate') return undefined
  const approves = ev.stage === 'contract' ? decision === 'approve' : ev.stage === 'review' && decision === 'approve without fixes'
  return approves ? `${label} approved` : undefined
}

/**
 * One toast per milestone that appeared in the journal since the previous reading of the same run, and one when the run
 * starts to wait for the human or pauses. The first reading of a run only marks what already existed.
 */
function announce($: EngineInterface, r: Reading) {
  const { events, progress: p, run } = r.snapshot
  const keyOf = (ev: JournalEvent) => Object.values(ev).join('|')
  const waiting = p.finalGate
    ? 'your turn · final gate'
    : p.yourTurn || p.paused
      ? joined(' · ', p.paused ? 'paused' : 'your turn', run.nextAction)
      : ''
  const before = announced?.dir === r.dir ? announced : null
  announced = { dir: r.dir, seen: new Set(events.map(keyOf)), waiting }
  if (!before) return

  const ofRun = decisions(r.texts['run.md'] ?? '')
  const texts = events.filter(ev => !before.seen.has(keyOf(ev))).map(ev => milestone(ev, ofRun))
  if (waiting !== before.waiting) texts.push(waiting)
  for (const text of texts) if (text) $.ui.toast(`Fire ${ticketOf(r)}: ${text}`)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: COMMAND,
      description: 'Bind the live panel to a Fire run (RUN_ID or run_dir); off unbinds it',
    })
    sessionStart = await $.clock.now().catch(() => 0)
    $.clock.every(READ_MS, () => void refresh($))
    return next(e)
  })

  on('tool.call', { tool: 'Write' }, async ($, e, next) => {
    const ran = await next(e)
    if (succeeded(ran)) await drive($, e.file_path.match(RUN_MD)?.[1])
    return ran
  }).catch(($, e, next) => next(e))

  on('tool.call', { tool: 'Edit' }, async ($, e, next) => {
    const ran = await next(e)
    if (succeeded(ran)) await drive($, e.file_path.match(RUN_MD)?.[1])
    return ran
  }).catch(($, e, next) => next(e))

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const ran = await next(e)
    if (succeeded(ran)) {
      const output = (ran.result as { stdout?: unknown } | undefined)?.stdout
      const text = typeof output === 'string' ? `${e.command}\n${output}` : e.command
      for (const [id] of text.matchAll(RUN_IDS)) cited.add(id)
      for (const [, dir] of e.command.matchAll(RECORDED_RUN)) if (dir) driven.add(dir)
      await drive($, runWrittenBy(e.command))
    }
    return ran
  }).catch(($, e, next) => next(e))

  // Only the engine's own ask is refused: one that comes from a rule, a hook or an option of the person stays theirs.
  // Any failure leaves the verdict as it came.
  on('tool.check', { tool: 'Bash' }, async ($, e, next) => {
    const verdict = await next(e)
    if (verdict.decision !== 'ask' || !e.tool_use_id) return verdict
    if (verdict.rule || verdict.hook || verdict.plugin || verdict.setting) return verdict
    const { command } = e.input as { command?: unknown }
    if (typeof command !== 'string' || !(await isUnattended($))) return verdict
    const key = `${e.agentId ?? ''}\n${command}`
    if (refused.has(key)) return verdict
    refused.add(key)
    return { decision: 'deny', reason: refusal(command, verdict.reason) }
  }).catch(($, e, next) => next(e))

  on('command.run', { command: COMMAND }, async ($, e) => {
    const arg = e.args.trim()
    const current = await read($, runDir)
    if (!arg) return { text: current ? `Bound run: ${current}` : `No run bound. Use /${COMMAND} <RUN_ID|run_dir>.` }
    if (arg === 'off') {
      if (current === null) return { text: 'No run bound.' }
      ignored.add(current)
      await update($, runDir, () => null)
      await refresh($)
      return { text: `Panel unbound from ${current}` }
    }

    const dirs = await findRuns($, arg)
    const [dir] = dirs
    if (!dir) return { text: `No run found for "${arg}". Use the RUN_ID or the absolute path of the run_dir.` }
    if (dirs.length > 1) return { text: `More than one run with the RUN_ID ${arg}: ${dirs.join(', ')}. Use the run_dir.` }
    if (!(await runIn($, dir))) return { text: `${dir} is not a ${PROTOCOL} run; the panel cannot read it.` }

    ignored.delete(dir)
    await update($, runDir, () => dir)
    await open($)
    await refresh($)
    return { text: `Panel bound to ${dir}` }
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const dir = await read($, runDir)
    // Without a run, with the reading still of the previous one or with a survey in the band: no band.
    const current = reading
    if (e.props.hasSurvey || !dir || current?.dir !== dir) return next(e)
    const { Text } = $.ui.resolve(e)
    return <Text wrap="truncate-end">{bandText(current)}</Text>
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const t: Table = { Box, Text, Button }
    const dir = await read($, runDir)
    if (!dir) return frame(t, <Text dimColor>{`No run bound · /${COMMAND} <RUN_ID>`}</Text>)
    // The kept reading is of the previous run until that of the new one ends.
    const current = reading
    if (current?.dir !== dir) return frame(t, <Text dimColor>Loading the run…</Text>)

    const view: View = {
      reading: current,
      now: await $.clock.now().catch(() => undefined),
      width: Math.max(20, e.props.bodyColumns - 4),
    }
    return frame(t, current.snapshot.progress.finalGate ? finalGate(t, view) : duringTheRun($, t, view))
  })
}
