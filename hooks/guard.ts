// What the plugin answers in auto drive to a command that would open a permission prompt: nobody is there to answer it,
// so the command is refused with the form that passes. The refusal only tightens the engine's verdict.

/** `command` without what the shell does not expand: the bodies of `<<'EOF'` and the single-quoted text. */
const expanded = (command: string): string =>
  command.replace(/<<-?\s*(['"])(\w+)\1([^\n]*)\n[\s\S]*?\n\s*\2(?=\n|$)/g, '<<$2$3').replace(/'[^']*'/g, "''")

/** Start of a simple command. */
const START = String.raw`(?:^|[;&|\n(]|\b(?:do|then)\b)\s*`

const FORMS: [RegExp, string][] = [
  [
    new RegExp(String.raw`${START}[A-Za-z_]\w*=|\$\{?[A-Za-z_]`),
    'write every path and value literally, without a shell variable',
  ],
  [/\$\?/, 'leave `$?` out: the tool already returns the exit code'],
  [/\$\(|`/, 'run the inner command in a call of its own and write its value literally'],
  [new RegExp(`${START}(?:for|while|until|if)\\s`), 'write one command per item, joined by `;`, without a loop or an `if`'],
  [
    new RegExp(String.raw`${START}(?:python3?|node|ruby|perl)\s+(?:-(?:\s|$)|-[ce]\b|<<)`),
    'change a file with `Edit` or `Write` and read it with `Read`, `grep` or `sed -n`, not with a script in the command',
  ],
  [new RegExp(String.raw`${START}sed\s(?:[^;&|\n]*\s)?-[A-Za-z]*i`), 'change the file with `Edit`, not with `sed -i`'],
  [new RegExp(`${START}cd\\s`), 'use absolute paths instead of `cd`, and `git -C <directory>` for git'],
  [/\s-exec\b|\bxargs\b/, 'list the files first and name each one in the next command, without `-exec` or `xargs`'],
  [new RegExp(`${START}tee\\s`), 'save the output with `>` to a literal absolute path, not with `tee`'],
]

/** The forms of `command` that open a prompt, each with the one to use instead. */
export const rewrites = (command: string): string[] => {
  const text = expanded(command)
  return FORMS.filter(([form]) => form.test(text)).map(([, advice]) => advice)
}

/** What the model reads when `command` is refused; `reason` is the engine's. */
export function refusal(command: string, reason = ''): string {
  const advice = rewrites(command)
  const why = reason.trim().replace(/\s+/g, ' ')
  return [
    'Fire auto drive: this command would open a permission prompt and nobody is there to answer it. Nothing ran.',
    why && `Claude Code's reason: ${why.length > 300 ? `${why.slice(0, 300)}…` : why}`,
    advice.length ? `Rewrite it:\n${advice.map(a => `- ${a}`).join('\n')}` : 'Do it with a tool the session already allows.',
    'Without an allowed form, take another route and report the obstacle. Only when the stage cannot go on without this ' +
      'command, run it again unchanged: the prompt then opens and the run waits for the human.',
  ]
    .filter(Boolean)
    .join('\n')
}
