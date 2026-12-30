// Helpers of the tests that assemble a run in memory: the file system and the interface beneath the panel.
import { mock } from 'claude-code/testing'
import type { FsEntry, On, ToolCallResult, ToolCheckResult } from 'claude-code'
import type { Engine } from 'claude-code/testing'

import type { Reader } from '../../hooks/reading'

export type World = Map<string, { text: string; mtimeMs: number }>

/** The `files` of the run in `dir`, all with the same `mtimeMs`. */
export const worldOf = (dir: string, files: Record<string, string>, mtimeMs = 1000): World =>
  new Map(Object.entries(files).map(([name, text]) => [`${dir}/${name}`, { text, mtimeMs }]))

export const merge = (...worlds: World[]): World => new Map(worlds.flatMap(w => [...w]))

/** Like `$.fs.list`: the direct entries of `dir`; throws if `dir` does not exist. */
function list(world: World, dir: string): FsEntry[] {
  const seen = new Map<string, FsEntry>()
  for (const [path, file] of world) {
    if (!path.startsWith(`${dir}/`)) continue
    const [name = '', ...rest] = path.slice(dir.length + 1).split('/')
    seen.set(
      name,
      rest.length
        ? { name, kind: 'dir', size: 0, mtimeMs: 0, isLink: false }
        : { name, kind: 'file', size: file.text.length, mtimeMs: file.mtimeMs, isLink: false },
    )
  }
  if (!seen.size) throw new Error(`ENOENT ${dir}`)
  return [...seen.values()]
}

export const readerOf = (world: World): Reader => ({
  list: async dir => list(world, dir),
  read: async path => {
    const file = world.get(path)
    if (!file) throw new Error(`ENOENT ${path}`)
    return file.text
  },
})

export type Options = {
  /** Runs before each `fs.list`, to delay a reading. */
  beforeList?: (dir: string) => Promise<void> | void
  /** What the tool returns; by default, an execution without error. */
  call?: ToolCallResult
  /** The engine's verdict on a Bash command: the calls then go through the permission check, as in a session. */
  verdict?: ToolCheckResult
}

/** The file system and the interface beneath the panel; returns what it read, opened and announced by toast. */
export function worldUnder(on: On, world: World, options: Options = {}) {
  const readPaths: string[] = []
  const opened: string[] = []
  const toasts: string[] = []
  on('fs.read', (_, e) => {
    const file = world.get(e.path)
    if (!file) return { deny: `ENOENT ${e.path}` }
    readPaths.push(e.path)
    return { value: file.text }
  })
  on('fs.exists', (_, e) => ({ value: world.has(e.path) }))
  on('fs.list', async (_, e) => {
    await options.beforeList?.(e.path)
    try {
      return { value: list(world, e.path) }
    } catch (error) {
      return { deny: String(error) }
    }
  })
  on('ui.open', (_, e) => {
    opened.push(e.id)
    return { value: { isPlaced: true } }
  })
  on('ui.toast', (_, e) => {
    toasts.push(e.text)
    return { value: undefined }
  })
  const { verdict } = options
  if (verdict) {
    on('tool.check', (_, e) => (e.tool === 'Bash' ? verdict : { decision: 'allow' }))
    on('tool.run', () => ({ result: {} }))
  } else {
    on('tool.call', () => options.call ?? { result: {} })
  }
  return { readPaths, opened, toasts }
}

/** The session started at `now`, on a clock the test advances. */
export async function startSession($: Engine, on: On, now: string) {
  const clock = mock.clock(on, { now: Date.parse(now) })
  on('command.register', () => ({ value: { command: 'fire-panel' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  return clock
}

/** The tool call that writes the `run.md` of `dir`, which binds the panel. */
export const writeRun = ($: Engine, dir: string, content = '') =>
  $.tool.call({ tool: 'Write', file_path: `${dir}/run.md`, content })

/** `/fire-panel` as the person types it at the prompt. */
export const panel = ($: Engine, args = '') =>
  $.command.run({
    command: 'fire-panel',
    args,
    origin: { kind: 'composer' },
    presentation: { isFullscreen: false, columns: 80 },
  })

/** The bound run, read through the command itself without an argument. */
export const bound = async ($: Engine) => {
  const text = (await panel($)).text ?? ''
  return text.startsWith('Bound run: ') ? text.slice('Bound run: '.length) : null
}
