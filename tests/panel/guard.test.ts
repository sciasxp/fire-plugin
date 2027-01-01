import { expect, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'
import type { On, ToolCheckResult } from 'claude-code'

import { refusal, rewrites } from '../../hooks/guard'
import * as f from './fixtures'
import { worldOf, worldUnder, writeRun } from './world'

const A = '/fire/PROJ-1/20261113T140000Z'

for (const [command, words] of [
  ['S=/skill/scripts; python3 $S/step.py open', ['shell variable']],
  ['cat "$R/run.md"', ['shell variable']],
  ['python3 /skill/scripts/rounds.py qa /run; echo $?', ['exit code']],
  ['echo "gaps: $(grep -c gap /run/a.md)"', ['value literally']],
  ['for f in a b; do cat /run/x.md; done', ['one command per item']],
  ["python3 - <<'EOF'\nprint(open('/run/run.md').read())\nEOF", ['`Edit` or `Write`']],
  ["sed -i '' -e 's/a/b/' /run/run.md", ['`sed -i`']],
  ['cd /repo; git status', ['`git -C <directory>`']],
  ["find /run -name '*.md' -exec cat {} +", ['`-exec`']],
  ['make test | tee /run/log.txt', ['not with `tee`']],
  ['R=/run; cd $R && sed -i "" -e s/a/b/ run.md', ['shell variable', '`sed -i`', '`git -C <directory>`']],
] as const) {
  test(`the advice names the form that prompts: ${command.split('\n')[0]}`, () => {
    const advice = rewrites(command)
    expect(advice.length).toBe(words.length)
    words.forEach((word, i) => expect(advice[i]).toContain(word))
  })
}

for (const command of [
  "grep -n 'cd $HOME; S=1' /run/run.md",
  "python3 /skill/scripts/record.py write /run key <<'EOF'\nS=1; cd $R; sed -i x\nEOF",
  "sed -n '1,20p' /run/run.md; python3 /skill/scripts/rounds.py qa /run",
  'unzip -tq /run/a.zip',
]) {
  test(`without a known form there is no rewrite: ${command.split('\n')[0]}`, () => {
    expect(rewrites(command)).toEqual([])
    expect(refusal(command)).toContain('a tool the session already allows')
  })
}

const run = (fields: Record<string, string>) => f.withFields(f.run, fields)
const ASK: ToolCheckResult = { decision: 'ask', reason: 'A variable cannot be checked' }

/** A session bound to a run with `text`, over an engine whose verdict on Bash is `verdict`. */
async function sessionWith($: Engine, on: On, text: string, verdict: ToolCheckResult = ASK) {
  worldUnder(on, worldOf(A, { 'run.md': text }), { verdict })
  const call = callsOf($, on)
  await writeRun($, A)
  return call
}

/** Runs a command as the model does; says whether Fire refused it, the prompt opened or it ran. */
function callsOf($: Engine, on: On) {
  let prompts = 0
  on('classic.PermissionRequest', () => {
    prompts += 1
    return {}
  })
  return async (command: string, agentId?: string) => {
    const before = prompts
    const ran = await $.tool.call({ tool: 'Bash', command, ...(agentId ? { agentId } : {}) })
    const text = ran.isError ? String(ran.result) : ''
    const ends = text.includes('Fire auto drive') ? 'refused' : prompts > before ? 'prompt' : text ? 'denied' : 'ran'
    return { ends, text }
  }
}

test('in auto drive a command that would prompt is refused, and the same one again reaches the human', async ($, on) => {
  const call = await sessionWith($, on, run({ phase: 'build' }))
  const first = await call('cat $R/run.md')
  expect(first.ends).toBe('refused')
  expect(first.text).toContain('without a shell variable')
  expect(first.text).toContain('A variable cannot be checked')
  expect((await call('cat $R/run.md')).ends).toBe('prompt')
  expect((await call('cat $R/pilot.md')).ends).toBe('refused')
})

test('each agent has its own first refusal', async ($, on) => {
  const call = await sessionWith($, on, run({ phase: 'qa' }))
  expect((await call('unzip a.zip', 'qa')).ends).toBe('refused')
  expect((await call('unzip a.zip', 'reviewer')).ends).toBe('refused')
  expect((await call('unzip a.zip', 'qa')).ends).toBe('prompt')
})

for (const [name, text] of [
  ['a normal run', f.withFields(f.runNormal, { phase: 'build' })],
  ['the final gate', run({ phase: 'awaiting-decision', 'next action': 'gate final autodrive' })],
  ['a paused run', run({ phase: 'paused' })],
  ['a completed run', run({ phase: 'completed' })],
] as const) {
  test(`the prompt opens as usual in ${name}`, async ($, on) => {
    const call = await sessionWith($, on, text)
    expect((await call('cat $R/run.md')).ends).toBe('prompt')
  })
}

test('the prompt opens as usual without a bound run', async ($, on) => {
  worldUnder(on, worldOf(A, { 'run.md': run({ phase: 'build' }) }), { verdict: ASK })
  expect((await callsOf($, on)('cat $R/run.md')).ends).toBe('prompt')
})

for (const [verdict, ends] of [
  [{ decision: 'allow' }, 'ran'],
  [{ decision: 'deny', reason: 'git push is denied' }, 'denied'],
  [{ decision: 'ask', rule: 'Bash(git commit:*)' }, 'prompt'],
  [{ decision: 'ask', hook: 'PreToolUse' }, 'prompt'],
] as [ToolCheckResult, string][]) {
  test(`the verdict stays as it came: ${JSON.stringify(verdict)}`, async ($, on) => {
    const call = await sessionWith($, on, run({ phase: 'build' }), verdict)
    expect((await call('git push')).ends).toBe(ends)
  })
}

test('a session that only cites the run is not guarded', async ($, on) => {
  worldUnder(on, worldOf(A, { 'run.md': run({ phase: 'build' }) }), { verdict: ASK })
  const call = callsOf($, on)
  await $.command.run({ command: 'fire-panel', args: A })
  expect((await call(`cat $R/run.md # ${A}`)).ends).toBe('prompt')
})

test('a session that records on the run is guarded', async ($, on) => {
  const verdict: { decision: 'allow' | 'ask'; reason?: string } = { decision: 'allow' }
  worldUnder(on, worldOf(A, { 'run.md': run({ phase: 'build' }) }), { verdict })
  const call = callsOf($, on)
  await $.command.run({ command: 'fire-panel', args: A })
  await call(`python3 /skill/scripts/record.py state ${A} phase=build`)
  verdict.decision = 'ask'
  expect((await call('cat $R/run.md')).ends).toBe('refused')
})
