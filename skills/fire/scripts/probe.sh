#!/bin/sh
# Fire access probe. Usage: sh probe.sh <worktree> <inputs> <report in run_dir> <command> [argument...]
# Creates and deletes .fire-probe in the worktree and in inputs, runs the platform command in the worktree and writes the report.
# Exits with 0 only when everything worked; tool errors stay on stderr.
[ "$#" -ge 4 ] || { echo "usage: sh probe.sh <worktree> <inputs> <report> <command> [argument...]" >&2; exit 2; }
wt=$1
status=0
report=""
for dir in "$1" "$2"; do
  # `true`, not `:`: in dash, a failed redirection on a special builtin ends the script
  if true > "$dir/.fire-probe" && rm "$dir/.fire-probe"; then result=ok; else result=failed; status=1; fi
  report="$report- write to $dir: $result
"
done
out=$3
shift 3
if (cd "$wt" && "$@" > /dev/null); then result=ok; else result=failed; status=1; fi
report="$report- $*: $result
"
printf '# Access probe\n\n%s' "$report" > "$out" || status=1
printf '%s' "$report"
exit "$status"
