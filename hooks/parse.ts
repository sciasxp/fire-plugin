// Pure functions that read the files of a Fire run (protocol fire/2).
// Formats: skills/fire/SKILL.md, skills/fire/modes/autodrive.md and skills/fire/modes/review.md.
// Nothing here writes to the run.

export type Stage = 'collect' | 'contract' | 'worktree' | 'build' | 'qa' | 'review' | 'final'

export const STAGES: Stage[] = ['collect', 'contract', 'worktree', 'build', 'qa', 'review', 'final']
export const PROTOCOL = 'fire/2'
export const GUIDE_FINAL = 'guide the final adjustment'
/** Prefix of `next action` when the contract touches a sensitive path: in auto drive, that gate is the human's. */
const SENSITIVE_CONTRACT = 'sensitive contract gate'

const EVENTS = ['stage-start', 'gate', 'report', 'failure', 'pause', 'end']

export type Run = {
  protocol: string
  ticket: string
  phase: string
  round: string
  branch: string
  worktree: string
  contract: string
  repository: string
  autodrive: boolean
  light: boolean
  lastCommit: string
  nextAction: string
}

/** A row of the Pilot's journal, `pilot.md`. */
export type JournalEvent = {
  iso: string
  stage: Stage
  event: string
  decision: string
  detail: string
  ref: string
}

export type Finding = {
  id: string
  severity: 'blocking' | 'minor'
  where: string
  summary: string
  status: 'open' | 'in-progress' | 'resolved' | 'rejected'
  reason?: string
  /** Keyword of the reason of a `deferred` finding, as `final.py` reads it. */
  deferral?: 'cap' | 'docs-only' | 'rewrites-history'
  round?: string
  origin: 'critique' | 'review'
  /** `Source` (critique) or `Suggestion` (review), in full. */
  detail?: string
}

const DEFAULT_LIMIT = 5
const LIGHT_LIMIT = 2
const CAP = 3

/** Removes the Markdown wrappers that enclose the whole value (`**x**`, `` `x` ``). */
function plain(value: string): string {
  let v = value.trim()
  for (;;) {
    const marker = ['**', '`'].find(
      m => v.length > 2 * m.length && v.startsWith(m) && v.endsWith(m) && !v.slice(m.length, -m.length).includes(m),
    )
    if (!marker) return v
    v = v.slice(marker.length, -marker.length).trim()
  }
}

/** The `- field: value` lines of the header (before the first `##` section), with backticks and bold accepted. */
function fields(text: string): Map<string, string> {
  const out = new Map<string, string>()
  for (const line of text.split('\n')) {
    if (/^##\s/.test(line)) break
    const match = plain(line.trim().replace(/^-\s*/, '')).match(/^([^:]+?):[ \t]*(.*?)\s*$/)
    if (!match) continue
    let key = match[1] ?? ''
    let value = match[2] ?? ''
    // Common form: - **commit:** `sha`
    if (key.startsWith('**') && !key.endsWith('**') && value.startsWith('**')) {
      key = key.slice(2)
      value = value.slice(2)
    }
    const name = plain(key).toLowerCase()
    if (!out.has(name)) out.set(name, plain(value))
  }
  return out
}

export function parseRun(text: string): Run {
  const all = fields(text)
  // `-` is the empty field of `run.md` (branch and commit before the worktree).
  const get = (name: string) => {
    const value = all.get(name) ?? ''
    return value === '-' ? '' : value
  }
  return {
    protocol: get('protocol'),
    ticket: get('ticket'),
    phase: get('phase'),
    round: get('round'),
    branch: get('branch'),
    worktree: get('worktree'),
    contract: get('contract'),
    repository: get('repository'),
    autodrive: get('autodrive').toLowerCase() === 'yes',
    light: get('light').toLowerCase() === 'yes',
    lastCommit: get('last validated commit'),
    nextAction: get('next action'),
  }
}

/** The run ended: `completed` or `closed`. */
export const isTerminal = (run: Run) => run.phase === 'completed' || run.phase === 'closed'

const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?$/

/** Cells of the row, without the wrappers around the value and with the `|` that `record.py` escapes. */
const cellsOf = (line: string): string[] =>
  line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map(cell => plain(cell).replaceAll('&#124;', '|'))

const isSeparator = (cells: string[]) => cells.every(c => /^:?-{3,}:?$/.test(c))

/** Data rows (without header or separator) of the first table of the text. */
function firstTable(text: string): string[][] {
  const rows: string[][] = []
  for (const line of text.split('\n')) {
    if (line.trim().startsWith('|')) rows.push(cellsOf(line))
    else if (rows.length) break
  }
  return rows.slice(1).filter(cells => !isSeparator(cells))
}

/** Body of the `## <title>` section, up to the next `##`. */
function section(text: string, title: string): string {
  const match = text.match(new RegExp(`^##[ \\t]*${title}[ \\t]*$([\\s\\S]*?)(?=^##\\s|(?![\\s\\S]))`, 'm'))
  return match?.[1] ?? ''
}

export function parseJournal(text: string): JournalEvent[] {
  const events: JournalEvent[] = []
  for (const line of text.split('\n')) {
    if (!line.trim().startsWith('|')) continue
    const cells = cellsOf(line)
    if (cells.length !== 6 || isSeparator(cells)) continue
    const [iso = '', stage = '', event = '', decision = '', detail = '', ref = ''] = cells
    if (!ISO.test(iso) || !(STAGES as string[]).includes(stage) || !EVENTS.includes(event)) continue
    events.push({ iso, stage: stage as Stage, event, decision, detail, ref })
  }
  return events
}

type Row = Pick<Finding, 'id' | 'severity' | 'where' | 'summary' | 'detail'>

const severityOf = (value = ''): Row['severity'] | null => {
  const v = value.toLowerCase()
  return v === 'blocking' || v === 'minor' ? v : null
}

/** `## Findings` of `contract-rN-critique.md`: Id | Type | Severity | Where | Source. */
const critiqueRows = (text: string): Row[] =>
  firstTable(section(text, 'Findings')).flatMap(([id, type, sev, where, source]) => {
    const severity = severityOf(sev)
    return id && severity ? [{ id, severity, where: where ?? '', summary: type ?? '', detail: source }] : []
  })

/** Table of `review-NN.md`: Id | Severity | Location | Finding | Suggestion. */
const reviewRows = (text: string): Row[] =>
  firstTable(text).flatMap(([id, sev, location, finding, suggestion]) => {
    const severity = severityOf(sev)
    return id && severity ? [{ id, severity, where: location ?? '', summary: finding ?? '', detail: suggestion }] : []
  })

type Action = { action: string; reason: string }
type Answer = { gate: string; rows: Map<string, Action> }

/** A file read from the run, with its name (`contract-r1-critique.md`, `pilot-01.md`) and text. */
export type File = { name: string; text: string }

/** `pilot-NN.md`: the `gate:` field and `## Findings` with Id | Severity | Action | Reason. */
function parseAnswer(text: string): Answer {
  const header = fields(text)
  // `review-01.md` or `Contract` count as `review-01` and `contract`.
  const gate = (header.get('gate') ?? '').toLowerCase().replace(/\.md$/, '')
  const rows = new Map<string, Action>()
  // `Fail` takes the run to the final gate: it waives `## Findings` and says nothing about their status.
  if (header.get('option')?.toLowerCase() === 'fail') return { gate, rows }
  for (const [id, , action, reason] of firstTable(section(text, 'Findings'))) {
    if (id) rows.set(id, { action: (action ?? '').toLowerCase(), reason: reason ?? '' })
  }
  return { gate, rows }
}

/** `rationale:` of `pilot-NN.md`, in full; empty if the field does not exist. */
export const rationale = (text: string): string => fields(text).get('rationale') ?? ''

/** Same rule as `PENDING_REASON` of `scripts/final.py`. */
const deferralOf = (reason: string) =>
  reason.match(/^(cap|docs-only|rewrites-history)\s*(?:$|[:(])/)?.[1] as Finding['deferral']

/** What the human's last `adjustment review-NN` selects: the cited ids and, with the word "blocking", all of those. */
function humanAnswer(all: Decision[], review: string, rows: Row[]): Answer | undefined {
  const text = all.filter(d => !d.pilot && d.kind === 'adjustment' && d.ref === review).pop()?.text
  if (text === undefined) return undefined
  const ids: string[] = text.match(/\bF\d+\b/g) ?? []
  const blocking = /\bblocking\b/i.test(text)
  const selected = rows.filter(r => ids.includes(r.id) || (blocking && r.severity === 'blocking'))
  return { gate: review, rows: new Map(selected.map(r => [r.id, { action: 'fix', reason: '' }])) }
}

/** Optional context of `findings`: `run` gives the `round`; `events` and `runText` tie the answers to the reports. */
export type FindingsContext = { run?: Run; events?: JournalEvent[]; runText?: string }

/**
 * Findings of critiques and reviews, with the status the answers of the Pilot or of the human give them.
 *
 * `reviews` are only the texts. Each list comes in numeric order. `rejected` always holds and, without an answer,
 * a finding stays `open`. It becomes `resolved` when the first full report that follows, of the same kind, does not
 * repeat its Id and location; a fix review (`- scope: fix …`) only proves the findings sent to fix.
 *
 * Only the answer a `gate` row of the journal cites was applied. The one of the `contract` gate answers the critique of
 * the `contract-rN` that the `(pilot)` decision with the same ISO cites: `record.py` writes both with one ISO.
 */
export function findings(critiques: File[], reviews: string[], answers: File[], context: FindingsContext = {}): Finding[] {
  const all = decisions(context.runText ?? '')
  const applied = answers.flatMap(({ name, text }) => {
    const iso = context.events?.find(e => e.event === 'gate' && e.ref === name)?.iso
    if (iso === undefined) return []
    return [{ ...parseAnswer(text), contract: all.find(d => d.pilot && d.iso === iso && d.ref.startsWith('contract-r'))?.ref }]
  })
  const n = context.run?.round.match(/\d+/)?.[0]
  const round = n ? `r${n.padStart(2, '0')}` : undefined

  type Report = { origin: Finding['origin']; rows: Row[]; answer?: Answer; round?: string; isFix: boolean }
  const fromCritiques = critiques.map(
    (c): Report => ({
      origin: 'critique',
      rows: critiqueRows(c.text),
      answer: applied.find(a => a.gate === 'contract' && a.contract === c.name.match(/^contract-r\d+/)?.[0]),
      isFix: false,
    }),
  )
  const fromReviews = reviews.map((text, i): Report => {
    const header = fields(text)
    const review = `review-${String(Number(header.get('review')?.match(/\d+/)?.[0] ?? i + 1)).padStart(2, '0')}`
    const rows = reviewRows(text)
    return {
      origin: 'review',
      rows,
      answer: applied.find(a => a.gate === review) ?? humanAnswer(all, review, rows),
      round,
      isFix: (header.get('scope') ?? '').startsWith('fix '),
    }
  })

  const keyOf = (r: Row) => `${r.id}\u0000${r.where}`
  const latest = new Map<string, Finding>()
  for (const reports of [fromCritiques, fromReviews]) {
    reports.forEach((report, index) => {
      const isProved = (row: Row, action?: string) => {
        for (const next of reports.slice(index + 1)) {
          if (next.isFix && action !== 'fix') continue
          if (!next.rows.some(r => keyOf(r) === keyOf(row))) return true
          if (!next.isFix) return false
        }
        return false
      }
      for (const row of report.rows) {
        const answer = report.answer?.rows.get(row.id)
        const deferral = answer?.action === 'deferred' ? deferralOf(answer.reason) : undefined
        const finding: Finding = { ...row, origin: report.origin, status: 'open' }
        if (answer?.action === 'reject') {
          finding.status = 'rejected'
          finding.reason = answer.reason
        } else if (deferral !== 'rewrites-history' && isProved(row, answer?.action)) {
          // A history item only goes away by rewriting history: no later review proves it.
          finding.status = 'resolved'
        } else if (answer?.action === 'deferred') {
          finding.reason = answer.reason
          if (deferral) finding.deferral = deferral
        } else if (answer?.action === 'fix') {
          finding.status = 'in-progress'
          if (report.round) finding.round = report.round
        }
        // Keeps the position of the first appearance and the data of the last.
        latest.set(keyOf(row), finding)
      }
    })
  }
  return [...latest.values()]
}

export type Decision = { iso: string; kind: string; ref: string; gate?: string; pilot: boolean; text: string }

const DECISION =
  /^- (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?) (approval|rejection|adjustment|limit) (contract-r\d+|review-\d{2}|ticket [A-Za-z0-9][\w.-]*|execution|final)(?: \[(contract|limit|decision|planner|collision|adjustment)\])?(?: \((pilot)\))?: "(.*)"\s*$/gm

/** The lines of `## Decisions` of `run.md`, in order. */
export const decisions = (text: string): Decision[] =>
  [...text.matchAll(DECISION)].map(m => ({
    iso: m[1] ?? '',
    kind: m[2] ?? '',
    ref: m[3] ?? '',
    ...(m[4] ? { gate: m[4] } : {}),
    pilot: m[5] === 'pilot',
    text: m[6] ?? '',
  }))

/**
 * Whether the Pilot answers the gates: auto drive without an adjustment in progress (`modes/adjust.md`), in which the
 * gates go back to the human and the journal stops.
 */
export function isPiloted(runText: string): boolean {
  const run = parseRun(runText)
  return run.autodrive && (isTerminal(run) || !decisions(runText).some(d => d.gate === 'adjustment'))
}

const STAGE_OF_PHASE: Record<string, Stage> = {
  collect: 'collect',
  contract: 'contract',
  critique: 'contract',
  'awaiting-contract': 'contract',
  worktree: 'worktree',
  build: 'build',
  qa: 'qa',
  delivery: 'review',
  review: 'review',
  completed: 'final',
}

/** The stage of a run in a phase that does not name one (`awaiting-decision`, `paused`, `closed`), by what it recorded. */
function stoppedAt(run: Run, runText: string): Stage {
  if (/\breview-\d|\bquick fix\b/.test(run.nextAction)) return 'review'
  if (Number(run.round)) {
    return new RegExp(`^- \\S+ build r${run.round}: rounds\\.py 0\\s*$`, 'm').test(runText) ? 'qa' : 'build'
  }
  return run.worktree ? 'worktree' : run.contract ? 'contract' : 'collect'
}

export type Progress = {
  stage: Stage
  index: number
  total: number
  /** The `final` gate of auto drive waits for the human. */
  finalGate: boolean
  /** The run waits for an answer of the human, at the `final` gate or at any other. */
  yourTurn: boolean
  paused: boolean
}

/** Where the run is: the phase of `run.md` decides and, when it does not name a stage, the journal or `stoppedAt`. */
export function progress(events: JournalEvent[], runText: string): Progress {
  const run = parseRun(runText)
  const piloted = isPiloted(runText)
  const deciding = run.phase === 'awaiting-decision'
  const finalGate = piloted && deciding && (run.nextAction.includes('gate final') || run.nextAction === GUIDE_FINAL)
  const yourTurn = piloted
    ? finalGate || (run.phase === 'awaiting-contract' && run.nextAction.startsWith(SENSITIVE_CONTRACT))
    : deciding || run.phase === 'awaiting-contract'
  // `final | failure` enters `final`: on failure there is no `final | stage-start`.
  const started = piloted
    ? events.filter(e => e.event === 'stage-start' || (e.event === 'failure' && e.stage === 'final')).pop()?.stage
    : undefined
  const stage = finalGate ? 'final' : (STAGE_OF_PHASE[run.phase] ?? started ?? stoppedAt(run, runText))
  return {
    stage,
    index: STAGES.indexOf(stage) + 1,
    total: STAGES.length,
    finalGate,
    yourTurn,
    paused: run.phase === 'paused',
  }
}

export type Counters = Record<'contract' | 'round' | 'review', [number, number]>

/**
 * Counters of the caps of auto drive.
 *
 * Contract and review only count what comes after the last `adjustment final`: the distinct `contract-rN` and
 * `review-NN`, in decisions and in the `ref` of events, with a number greater than the greatest seen until then. Reusing
 * an old number, such as `adjustment contract-r2`, is not a new revision. The round is absolute, like that of `run.md`,
 * and the limit is the total of the last `limit` decision, or 5 (2 in a light run).
 *
 * With `wholeRun`, the `adjustment final` resets nothing.
 */
export function counters(
  events: JournalEvent[],
  runText: string,
  { wholeRun = false }: { wholeRun?: boolean } = {},
): Counters {
  const all = decisions(runText)
  const reset = Math.max(
    -Infinity,
    ...all.filter(d => !wholeRun && d.kind === 'adjustment' && d.ref === 'final').map(d => Date.parse(d.iso)),
  )
  const refs = [...all.filter(d => d.kind !== 'limit'), ...events]
  const fresh = (pattern: RegExp) => {
    const numbers = (isIn: (t: number) => boolean) =>
      refs.filter(r => isIn(Date.parse(r.iso))).flatMap(r => Number(r.ref.match(pattern)?.[1] ?? []))
    const before = Math.max(0, ...numbers(t => t <= reset))
    return new Set(numbers(t => t > reset).filter(n => n > before)).size
  }
  const run = parseRun(runText)
  const limit = Number(all.filter(d => d.kind === 'limit').pop()?.text.match(/\d+/)?.[0] ?? 0)

  return {
    contract: [fresh(/contract-r(\d+)/), CAP],
    round: [Number(run.round) || 0, Math.max(limit, run.light ? LIGHT_LIMIT : DEFAULT_LIMIT)],
    review: [fresh(/review-(\d+)/), CAP],
  }
}

/** The `# <TICKET> title` heading of `ticket.md`, without the key; empty if there is none. */
export function title(ticketMd: string, ticket: string): string {
  const heading = ticketMd.match(/^#[ \t]+(.+?)[ \t]*$/m)?.[1] ?? ''
  return ticket && heading.startsWith(`${ticket} `) ? heading.slice(ticket.length).trim() : heading
}

/**
 * Local `HH:MM` of a UTC ISO. `offsetMin` follows `Date.getTimezoneOffset()` (UTC minus local, in minutes) and, when
 * omitted, comes from the machine. An invalid ISO returns `iso.slice(11, 16)`.
 */
export function localTime(iso: string, offsetMin?: number): string {
  const ms = Date.parse(iso)
  if (Number.isNaN(ms)) return iso.slice(11, 16)
  return new Date(ms - (offsetMin ?? new Date(ms).getTimezoneOffset()) * 60000).toISOString().slice(11, 16)
}
