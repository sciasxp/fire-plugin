#!/bin/sh
# Sonda de acesso do Fire. Uso: sh probe.sh <worktree> <insumos> <relatório em run_dir> <comando> [argumento...]
# Cria e apaga .fire-sonda na worktree e em insumos, executa o comando da plataforma dentro da worktree e grava o relatório.
# Sai com 0 só quando tudo funcionou; erros das ferramentas seguem no stderr.
[ "$#" -ge 4 ] || { echo "uso: sh probe.sh <worktree> <insumos> <relatório> <comando> [argumento...]" >&2; exit 2; }
wt=$1
status=0
report=""
for dir in "$1" "$2"; do
  # `true`, não `:`: no dash, redirecionamento que falha num builtin especial encerra o script
  if true > "$dir/.fire-sonda" && rm "$dir/.fire-sonda"; then result=ok; else result=falhou; status=1; fi
  report="$report- escrita em $dir: $result
"
done
out=$3
shift 3
if (cd "$wt" && "$@" > /dev/null); then result=ok; else result=falhou; status=1; fi
report="$report- $*: $result
"
printf '# Sonda de acesso\n\n%s' "$report" > "$out" || status=1
printf '%s' "$report"
exit "$status"
