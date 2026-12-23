# Claude Code

Detecção: somente explícita; variáveis de modelo e a presença do binário `claude` não identificam uma sessão Claude Code com segurança.
Pré-configuração: abra a sessão no checkout principal com `--add-dir <FIRE_WORKTREE_ROOT> --add-dir <FIRE_OUT>`, `--permission-mode acceptEdits` e allowlist de shell, `git`, `make`, as `ferramentas` da plataforma do projeto, o executável dos comandos `teste_alvo` e `gate_canônico` do perfil (por exemplo `./gradlew`), `printenv` e `/bin/ps`, sem modo auto nem bypass. Acrescente `--settings '{"autoCompactWindow":400000}'`: o limite do `.claude/settings.local.json` do repositório pode ser menor e faria o QA compactar no meio da validação. Os workers herdam esse limite e o `permissionMode` da sessão. Um prompt de permissão aparece só para o humano; o worker não o percebe e devolve resultado normal. Por isso a sonda continua obrigatória, e o humano atesta que nenhum prompt apareceu durante ela.

| Capability | Valor | Regra operacional |
| --- | --- | --- |
| `sessao_persistente` | sim | Nomeie o worker no `Agent` e retome-o por `SendMessage` ao mesmo nome entre rodadas da mesma revisão do contrato. |
| `followup` | sim | Retry e reask vão ao mesmo worker por `SendMessage`, inclusive depois de `idleReason=failed`. |
| `espera_bloqueante` | não | `Agent` devolve na hora; `verificar` consulta a saída e o transcript no mesmo turno até o estado terminal ou indeterminado. |
| `ausencia_detectavel` | não | Erro, `idleReason=failed` ou espera esgotada sem linha de retorno é indeterminado: pause e retome por follow-up ao mesmo worker, sem substituto. |
| `cancelamento_confirmavel` | não | `TaskStop` encerra o processo, mas não persiste estado terminal; interrupção não autoriza novo worker na mesma worktree. |
| `contexto_isolado` | sim | Recrute só `general-purpose` ou perfil dedicado, nunca `fork`. O worker recebe a configuração do ambiente (CLAUDE.md, AGENTS.md, regras, índice de memória, git status, skills), mas não o histórico do orquestrador. |
| `verificacao_externa` | não | Transcript e meta em `~/.claude/projects/**/subagents/` não registram estado terminal; teardown exige `dispensado=` ou `ausente=` persistido. |
| `acesso_worker_garantido` | não | Execute a sonda após a pré-configuração; o humano confirma que nenhum prompt de permissão apareceu. |
| `aviso` | não | Sem canal de aviso ao humano; o `piloto.md` basta. |

## Descobrir

Aplique a linha `permissão:` do `etapa.py abrir` (`contraria` pausa e `não conferida` vira nota, como abaixo). Sem ela (retomada, `Fire corrija`), leia os argumentos em dois comandos sem variável: `printenv CLAUDE_PID` e depois `/bin/ps -o args= -p <PID>` com o número literal. Com variável, o `acceptEdits` recusa o comando; `ps` sem caminho absoluto pode virar `rtk ps` por hook. `--dangerously-skip-permissions` e `--permission-mode` `bypassPermissions` ou `auto` contrariam a pré-configuração; sem `--permission-mode` nos argumentos, vale `permissions.defaultMode` de `~/.claude/settings.json`, e `auto` ou `bypassPermissions` ali também contrariam: pause com `próxima ação: reabrir a sessão com --permission-mode acceptEdits`. `CLAUDE_PID` vazio, comando recusado ou processo que não é `claude`: registre em `## Notas` que a pré-configuração não foi conferida e siga; a sonda continua obrigatória. Troca de modo na sessão não aparece nos argumentos.

Use os tipos de subagente e os modelos disponíveis na sessão atual; o `Agent` aceita `model` por chamada. Sem perfil utilizável, pause antes de recrutar.

## Recrutar

Crie o worker com `Agent(name=<nome do núcleo>, subagent_type=general-purpose, model=<modelo>, effort=<effort>)`, nunca `fork`. Em todo papel, o `prompt` é o prompt curto de "Pedir". Não use `isolation` de worktree: o diretório chega pelo caminho absoluto do campo `diretório`, porque o worker herda o cwd da sessão. O nome devolvido pelo `Agent` é o `name` passado: registre-o em `run.md` na chamada Bash da espera, sem turno à parte.

## Pedir

O Pedido leva os insumos do papel. Os literais deste host, "Não envie mensagem a outros workers." e "Não adicione trailer de co-autoria aos commits.", estão em `pedidos/hosts/claude-code.md`: o `pedido.py montar` os acrescenta. Cada worker enxerga os nomes dos outros e pode mandar mensagem a eles, inclusive aos já parados; a proibição é convenção, sem bloqueio técnico.

Todo papel: o Pedido fica só no arquivo gravado e conferido por `pedido.py montar`; nunca copie o texto do Pedido no `prompt`. O `prompt` do `Agent` ou do `SendMessage` tem duas linhas: `papel: <Papel>` e, na linha seguinte, "Leia o arquivo <caminho> e siga o Pedido escrito nele.", com `<Papel>` igual à linha `papel:` do Pedido (`Planejador`, `Sonda`, `Programador`, `QA`, `Crítico`, `Revisor` ou `Piloto`) e `<caminho>` trocado pelo caminho da linha `envie:` da conferência. A linha `papel:` identifica o worker no transcript. O Programador recebe a cópia em `<insumos>` e nunca um caminho dentro de `<run_dir>`; os outros papéis leem o arquivo em `<run_dir>/pedidos/`. Os dois caminhos ficam sob `--add-dir` da pré-configuração.

Retry e reask vão ao mesmo nome por `SendMessage`, com `saída` nova e prompt curto para o arquivo `-retry` ou `-reask`. Follow-up depois de indeterminado repete o prompt curto do pedido em curso.

## Verificar

Na mesma mensagem do `Agent` ou do `SendMessage`, primeiro o `Agent` ou o `SendMessage`, depois a chamada Bash, em foreground e com timeout de 600000 ms, execute sem alterar nem reescrever `python3 <skill>/scripts/espera.py --nome <nome> <saída>` (o `&&` do parágrafo seguinte vem depois dele), em que `<nome>` é o nome do worker e `<saída>` é o caminho absoluto pedido. Atualização de `run.md` do mesmo turno vai antes do `espera.py`, na mesma chamada. O Claude Code executa as chamadas na ordem da mensagem: um Bash posto antes do pedido o segura até a espera esgotar. O script acha o worker pelo nome assim que o `Agent` o cria. O script só aceita a linha `FIRE-DONE <saída>` ou `FIRE-BLOCKED <saída>` escrita pelo worker, com o caminho completo solicitado. Em `FIRE-BLOCKED`, o motivo opcional vem depois do caminho, separado por espaço ou tabulação: o texto do pedido e o retorno de um pedido anterior não contam. Ele imprime a linha e, na linha seguinte, `worker: parado` ou `worker: ativo`, e sai com 0 em `FIRE-DONE`, 1 em `FIRE-BLOCKED` e 2 quando a espera esgota (indeterminado). Código 3 é `saída` inválida (caminho relativo, diretório inexistente ou raiz, como numa variável vazia) e sai na hora: o erro é do comando do Orquestrador; corrija a `saída` e repita a espera, sem pausar e sem novo pedido. Não improvise laço próprio; o hook do harness bloqueia `sleep` avulso. O estado `idle` não é terminal: um worker que terminou e um que espera mensagem aparecem iguais. A notificação de término não chega durante o turno.

Na mesma chamada Bash, deixe o comando do `espera.py` como está e escreva depois dele `&&` e o script seguinte da etapa: depois do Planejador, `python3 <skill>/scripts/espera.py --nome <nome> <saída> && python3 <skill>/scripts/insumos.py --checar <run_dir>/contract-rN.md && cat <saída>` (o contrato impresso serve à conferência do passo 4, sem `Read`); depois do QA, `python3 <skill>/scripts/espera.py --nome <nome> <saída> && python3 <skill>/scripts/rodada.py qa <run_dir>` (no reask, acrescente ao `rodada.py qa` o argumento `--relatorio round-NN-qa-reask.md`). Sem `FIRE-DONE` o script seguinte não roda: a linha impressa diz de quem é o código (`FIRE-BLOCKED` ou espera esgotada é do `espera.py`). As regras de cada código continuam no SKILL. Depois do Programador não encadeie: o `etapa.py build` vai na chamada seguinte. O `etapa.py gate` vai sozinho, em `run_in_background`.

Terminal exige a linha de retorno no transcript e a `saída` validada. Erro, `idleReason=failed` ou espera esgotada sem linha de retorno é indeterminado: grave `fase: pausada` com `próxima ação: verificar <nome>` e termine o turno. Na retomada, verifique de novo e, se preciso, faça follow-up ao mesmo nome por `SendMessage`, nunca recrute substituto. O filtro de segurança do modelo pode derrubar uma resposta comum como falso positivo; ela chega como `idleReason=failed` e se recupera com follow-up ao mesmo worker.

## Dispensar

Depois de validar a `saída`: com `worker: parado`, o worker já encerrou; não chame `TaskStop` e registre `<rótulo>=dispensado=<nome>`. Com `worker: ativo`, encerre o worker com `TaskStop(<nome>)` e registre o mesmo. O QA mantido entre rodadas da mesma revisão só é dispensado ao trocar de contrato ou ao concluir. `TaskStop` não aposenta o nome: ele continua visível aos outros workers.

## Perguntar

Use `AskUserQuestion` na sessão do orquestrador, nunca nos workers: uma pergunta por chamada, as opções na ordem do catálogo com a recomendada em primeiro, marcada "(recomendado)" no rótulo e justificada na descrição. `multiSelect` só no gate de revisão. "Other" é a resposta livre e segue a classificação da skill. Pergunta pulada ou recusada não é resposta: reapresente uma vez; persistindo sem resposta válida, `pausada` com `próxima ação: responder <gate>`.

O atesto de sonda ("nenhum prompt de permissão apareceu") usa o gate `sonda` do catálogo.

Com `autodrive: sim` no `run.md`, o Orquestrador responde o gate `sonda` pela regra mecânica de `modos/autodrive.md`, sem Piloto: código 0 e `sonda.md` válido atestam "nenhum prompt apareceu" (um prompt deixaria o worker esperando e o run pararia à vista); sem isso, o run vai ao gate `final` como falha.

## Qualificação

Transporte, isolamento de contexto e a conferência dos argumentos da sessão foram validados em macOS, com uma execução completa e a pré-configuração acima.
