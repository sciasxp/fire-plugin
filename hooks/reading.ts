// Incremental reading of the files of a Fire run. Nothing here writes to the run.

import { counters, findings, isPiloted, parseJournal, parseRun, progress, title } from './parse'
import type { Counters, File, Finding, JournalEvent, Progress, Run } from './parse'

const FILES = /^(?:run|pilot|ticket|contract-r\d+-critique(?:-retry)?|review-\d+(?:-retry)?|pilot-\d+)\.md$/
const CRITIQUE = /^contract-r\d+-critique(?:-retry)?\.md$/
const REVIEW = /^review-\d+(?:-retry)?\.md$/
const ANSWER = /^pilot-\d+\.md$/

export type Snapshot = {
  run: Run
  events: JournalEvent[]
  findings: Finding[]
  progress: Progress
  counters: Counters
  /** Whether the Pilot answers the gates; without it, the caps of auto drive do not hold. */
  isPiloted: boolean
  /** Reviews on disk, the repeated request counted once. */
  reviews: number
  title: string
  /** `mtimeMs` with which each file was read. */
  mtimes: Record<string, number>
}

/** What the last reading of `dir` kept: the text of each file and the snapshot assembled from it. */
export type Reading = { dir: string; texts: Record<string, string>; snapshot: Snapshot }

/** The part of `$.fs` the reading uses. */
export type Reader = {
  list: (path: string) => Promise<readonly { name: string; kind: string; mtimeMs: number }[]>
  read: (path: string) => Promise<string>
}

const numberOf = (name: string) => Number(name.match(/\d+/)?.[0])

function assemble(texts: Record<string, string>, mtimes: Record<string, number>): Snapshot {
  const files = (pattern: RegExp): File[] =>
    Object.keys(texts)
      .filter(name => pattern.test(name))
      // The `-retry` only exists when the original came invalid: the accepted one is the `-retry`.
      .filter(name => texts[name.replace(/\.md$/, '-retry.md')] === undefined)
      .sort((a, b) => numberOf(a) - numberOf(b))
      .map(name => ({ name, text: texts[name] ?? '' }))
  const runText = texts['run.md'] ?? ''
  const run = parseRun(runText)
  const events = parseJournal(texts['pilot.md'] ?? '')
  const reviews = files(REVIEW)
  return {
    run,
    events,
    findings: findings(files(CRITIQUE), reviews.map(r => r.text), files(ANSWER), { run, events, runText }),
    progress: progress(events, runText),
    counters: counters(events, runText),
    isPiloted: isPiloted(runText),
    reviews: reviews.length,
    title: title(texts['ticket.md'] ?? '', run.ticket),
    mtimes,
  }
}

/**
 * Reads the files of the run in `dir` and assembles the snapshot. Rereads only what changed its `mtime` since
 * `previous`, and returns `previous` itself when nothing changed. If `dir` cannot be listed, returns `previous` only
 * when it is of `dir`, otherwise `null`; a file that fails to be read is tried again the next time.
 */
export async function read(reader: Reader, dir: string, previous: Reading | null): Promise<Reading | null> {
  const before = previous?.dir === dir ? previous : null
  const entries = await reader.list(dir).catch(() => undefined)
  if (!entries) return before
  const files = entries.filter(e => e.kind === 'file' && FILES.test(e.name))
  const isSame = (e: { name: string; mtimeMs: number }) => before?.snapshot.mtimes[e.name] === e.mtimeMs

  const loaded = await Promise.all(
    files
      .filter(e => !isSame(e))
      .map(async e => ({ e, text: await reader.read(`${dir}/${e.name}`).catch(() => undefined) })),
  )
  const texts = { ...before?.texts }
  const mtimes = Object.fromEntries(files.filter(isSame).map(e => [e.name, e.mtimeMs]))
  for (const { e, text } of loaded) {
    if (text === undefined) continue
    texts[e.name] = text
    mtimes[e.name] = e.mtimeMs
  }
  const vanished = Object.keys(texts).filter(name => !files.some(e => e.name === name))
  for (const name of vanished) delete texts[name]

  if (before && !vanished.length && loaded.every(l => l.text === undefined)) return before
  return { dir, texts, snapshot: assemble(texts, mtimes) }
}
