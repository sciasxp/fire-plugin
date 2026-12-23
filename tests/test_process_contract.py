"""Guards executáveis para regras de processo do Fire.

Estes testes mantêm verificáveis os contratos da skill e dos adapters que o
harness não consegue inferir dos artefatos de execução.
"""
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import audit  # noqa: E402
from harness import fire_format as ff  # noqa: E402
from harness import env_fake  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
SKILL = (ROOT / "skills/fire/SKILL.md").read_text()
MODES = {path.stem: path.read_text() for path in (ROOT / "skills/fire/modos").glob("*.md")}
PEDIDO_PY = (ROOT / "skills/fire/scripts/pedido.py").read_text()
MONTAGEM_PY = (ROOT / "skills/fire/scripts/montagem.py").read_text()
PEDIDOS = {path.relative_to(ROOT / "skills/fire/pedidos").with_suffix("").as_posix(): path.read_text()
           for path in (ROOT / "skills/fire/pedidos").rglob("*.md")}
QUALIFICACAO = MODES["qualificacao"]
TEARDOWN = MODES["teardown"]
BASE_ALTERNATIVA = MODES["base-alternativa"]
ADAPTERS = ROOT / "skills/fire/adapters"
ADAPTERS_README = (ADAPTERS / "README.md").read_text()
ADAPTER_FILES = {path.stem: path.read_text() for path in ADAPTERS.glob("*.md") if path.name != "README.md"}
CAPABILITIES = (
    "sessao_persistente", "followup", "espera_bloqueante", "ausencia_detectavel",
    "cancelamento_confirmavel", "contexto_isolado", "verificacao_externa",
    "acesso_worker_garantido", "aviso",
)


class FireProcessContractTest(unittest.TestCase):
    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(
            re.search(pattern, text, re.S),
            message or f"padrão ausente: {pattern}",
        )

    def test_raizes_lidas_por_comando_que_mostra_as_duas(self):
        # O printenv do macOS lê só o primeiro nome: `printenv A B` perde B sem erro.
        for name, text in {"SKILL.md": SKILL, **MODES, **ADAPTER_FILES}.items():
            self.assertNotRegex(text, r"printenv [A-Z_]+ [A-Z_]+", name)
        self.assertIn("a linha `raízes:` do `etapa.py abrir`", SKILL)  # alvo 12: sem leitura por shell

    def test_execucoes_vivas_ambiguas_exigem_run_id(self):
        self.assertPattern(
            SKILL,
            r"mais de uma execução viva.{0,300}RUN_ID.{0,300}(exigir|obrigat|paus|selecion)",
        )

    def test_mudanca_de_comportamento_em_decisao_reabre_contrato(self):
        self.assertIn(
            "Orientação que muda comportamento ou escopo abre `contract-r(N+1)`",
            SKILL,
        )

    def test_run_registra_versao_host_e_ambiente(self):
        for field in ("- protocolo: fire-multiharness/1", "- host: claude-code",
                      "- ambiente: macos:<IOPlatformUUID>:<usuário>"):
            with self.subTest(field=field):
                self.assertIn(field, SKILL)

    def test_fluxo_nao_publica_nem_cria_delivery(self):
        self.assertNotIn("delivery.md", SKILL)
        self.assertNotIn("### 7. Publicar", SKILL)
        self.assertNotIn("aguardando-publicacao", SKILL)
        self.assertIn("Não faça push, MR, comentário Jira", SKILL)
        self.assertIn("Não publique, abra MR", QUALIFICACAO)

    def test_qualificacao_exige_pedido_explicito_e_ticket_dedicado(self):
        self.assertIn("Fire qualifique <Host> para PROJ-n", SKILL)
        self.assertIn("ticket dedicado", SKILL)
        self.assertIn("modo: qualificacao", SKILL)
        self.assertIn("workers conforme a semântica do adapter selecionado", QUALIFICACAO)
        self.assertIn("sonda de acesso na worktree e em `run_dir`", QUALIFICACAO)
        self.assertIn("Não altere runs existentes ao retomá-las", SKILL)
        self.assertIn("O status do adapter não muda até QA e teardown", QUALIFICACAO)

    def test_qualificacao_exige_host_selecionado_nao_suportado(self):
        self.assertIn("Para Fire normal, exija `suportado`", SKILL)
        self.assertIn("aceite somente o host selecionado ainda não `suportado`", SKILL)
        self.assertIn("Um host `suportado` não usa a exceção", SKILL)
        self.assertIn("A qualificação não autoriza suporte para outros hosts", QUALIFICACAO)

    def test_teardown_sem_push_e_exclusivo_da_qualificacao_com_qa(self):
        self.assertIn("A única exceção é `modo: qualificacao` em `ambiente.md` e em `run.md`", TEARDOWN)
        self.assertIn("QA formal `PASS` do mesmo `último commit validado`", TEARDOWN)
        self.assertIn("revalide o relatório QA e as evidências por expectativa", TEARDOWN)
        self.assertIn("confirme que esse commit é o `HEAD` limpo da worktree", TEARDOWN)
        self.assertIn("A exceção não se aplica a Fire normal", TEARDOWN)

    def test_handoff_entrega_branch_e_teardown_sem_acionar_review(self):
        self.assertPattern(SKILL, r"envio-externo.{0,100}--branch")
        self.assertIn("Não acione a revisão automaticamente", SKILL)
        self.assertIn("Com `handoff: nenhum`, informe que publicação e MR da branch local são manuais", SKILL)
        self.assertIn("Com `handoff: envio-externo`, inclua o handoff literal para `envio-externo`", SKILL)
        self.assertIn("Nos dois casos, indique `Fire teardown <RUN_ID>` como próximo passo após o envio", SKILL)
        self.assertPattern(SKILL, r"envio-externo.{0,260}--fire-run")
        self.assertIn("--fire-run", BASE_ALTERNATIVA)
        self.assertIn("O handoff por pilha não leva `--fire-run`", BASE_ALTERNATIVA)
        self.assertIn("Fire teardown <RUN_ID>", SKILL)

    def test_teardown_prova_envio_identidade_e_estado_dos_workers(self):
        self.assertIn("git merge-base --is-ancestor", TEARDOWN)
        # Envio por pilha (PROJ-302): o commit publicado vem de cherry-pick e prova a posse pelo patch-id.
        self.assertIn("Com a nota `publicação: <branch publicada> <P>..<S>` em `run.md`", TEARDOWN)
        self.assertIn("`git diff <SHA da base> <V> | git patch-id --stable` é igual à de "
                      "`git diff <P> <S> | git patch-id --stable`", TEARDOWN)
        self.assertIn("Patch-id diferente ou vazio recusa o teardown", TEARDOWN)
        self.assertIn("macos:<IOPlatformUUID>:<usuário>", SKILL)
        self.assertIn("dispensado=<nome>", SKILL)
        self.assertIn("macos:<IOPlatformUUID>:<usuário>", TEARDOWN)
        self.assertIn("dispensado=<nome>", TEARDOWN)
        self.assertIn("teardown: parcial", TEARDOWN)
        self.assertIn("sem `--force`", TEARDOWN)

    def test_base_vem_do_perfil(self):
        self.assertIn("origin/<base_padrão>", SKILL)
        self.assertPattern(SKILL, r"fetch.*origin/<base_padrão>.*<base_padrão>.*local")

    def test_slug_e_deterministico_e_ascii(self):
        self.assertPattern(SKILL, r"NFKD")
        self.assertPattern(SKILL, r"ASCII")
        self.assertPattern(SKILL, r"[a-z0-9].{0,80}40")
        self.assertIn("fallback `ticket`", SKILL)

    def test_nucleo_aponta_para_o_adapter_escolhido(self):
        self.assertIn("operações de transporte e as capabilities da execução", SKILL)
        self.assertIn("`adapters/<host>.md`", SKILL)
        self.assertIn("Exatamente um sinal seleciona seu host.", SKILL)
        self.assertIn("Para Fire normal, exija `suportado`", SKILL)
        self.assertIn("host detectado e não `suportado` não pausa", SKILL)

    def test_contrato_lista_as_nove_capabilities(self):
        for capability in CAPABILITIES:
            with self.subTest(capability=capability):
                self.assertIn(f"`{capability}`", ADAPTERS_README)

    def test_todos_adapters_tem_forma_fixa_e_as_nove_capabilities(self):
        self.assertEqual(set(ADAPTER_FILES), {"claude-code"})
        self.assertEqual(set(ff.HOSTS), set(ADAPTER_FILES))  # o auditor não acusa M03 em host instalado
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                for heading in ("Detecção:", "Pré-configuração:", "## Descobrir", "## Recrutar",
                                "## Pedir", "## Verificar", "## Dispensar"):
                    self.assertIn(heading, text)
                rows = re.findall(r"^\| `([^`]+)` \| (sim|não) \|", text, re.M)
                self.assertEqual([name for name, _ in rows], list(CAPABILITIES))

    def test_matriz_registra_evidencia_para_cada_host_suportado(self):
        for line in ADAPTERS_README.splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) >= 4 and cells[2] == "suportado":
                self.assertIn("Qualificado", cells[3], line)
        self.assertIn("| `claude-code` | suportado |", ADAPTERS_README)

    def test_sinais_do_harness_batem_com_a_deteccao_dos_adapters(self):
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                detection = text.split("Detecção:")[1].split("\n")[0]
                if "somente explícita" in detection:
                    self.assertNotIn(host, env_fake.DEFAULT_HOST_SIGNALS)
                else:
                    for key in env_fake.DEFAULT_HOST_SIGNALS[host]:
                        self.assertIn(f"`{key}`", detection)

class FireModesContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_skill_ativa_os_modos_por_pedido_explicito(self):
        self.assertIn("Fire revise <RUN_ID>", SKILL)
        self.assertIn("O envio exige revisão: rode `python3 <skill>/scripts/rodada.py envio <run_dir>`", SKILL)
        self.assertIn("Fire corrija PROJ-n", SKILL)
        self.assertIn("`modos/revisao.md`", SKILL)
        self.assertIn("`modos/correcao.md`", SKILL)
        self.assertIn("Fire retro <RUN_ID>", SKILL)
        self.assertIn("`modos/retro.md`", SKILL)
        self.assertIn("Fire qualifique <Host> para PROJ-n", SKILL)
        self.assertIn("`<skill>/modos/qualificacao.md`", SKILL)
        self.assertIn("`<skill>/modos/base-alternativa.md`", SKILL)
        self.assertIn("`<skill>/modos/teardown.md`", SKILL)
        self.assertIn("Ticket visual (protótipo ou critério de aparência): colete o design por `modos/ticket-visual.md`.", SKILL)
        self.assertIn("Fire ajuste <RUN_ID>", SKILL)
        self.assertIn("`modos/ajuste.md`", SKILL)
        self.assertEqual(set(MODES), {"revisao", "correcao", "autodrive", "retro",
                                      "qualificacao", "base-alternativa", "teardown",
                                      "ticket-visual", "ajuste"})

    def test_fase_revisao_no_vocabulario(self):
        self.assertPattern(SKILL, r"`fase` só usa:[^\n]*`revisao`")
        self.assertIn("revisao", ff.PHASES)
        self.assertEqual(ff.decisions('- 2026-10-24T12:00:00Z ajuste review-01: "corrigir F1"\n')[0].ref,
                         "review-01")

    def test_revisor_e_papel_que_so_le(self):
        self.assertPattern(SKILL, r"`papel:` é exatamente[^\n]*`Revisor`")
        text = MODES["revisao"]
        self.assertIn("não edita, não faz commit e não executa build nem testes", text)
        self.assertIn("worktree continua limpa", text)

    def test_revisao_so_em_concluida_normal_e_antes_do_envio(self):
        text = MODES["revisao"]
        self.assertIn("`fase: concluida`", text)
        self.assertIn("`modo: qualificacao` recusa", text)
        self.assertIn("`teardown: pendente`", text)
        self.assertIn("antes do handoff da etapa 6 da skill", text)

    def test_relatorio_de_revisao_tem_forma_fixa(self):
        text = MODES["revisao"]
        for field in ("- execução:", "- revisão:", "- commit:", "- veredito: APROVA"):
            with self.subTest(field=field):
                self.assertIn(field, text)
        self.assertIn("APROVA` ou `PEDE-MUDANÇAS", text)
        self.assertIn("`bloqueante` ou `menor`", text)
        self.assertIn("| Id | Severidade | Local | Achado | Sugestão |", text)

    def test_gate_unico_e_correcao_pela_rodada_normal(self):
        text = MODES["revisao"]
        self.assertIn("ajuste review-NN", text)
        self.assertIn("aprovação review-NN", text)
        self.assertIn("etapa 4 da skill", text)
        self.assertIn("conta no limite de rodadas", text)
        self.assertIn("`contract-r(N+1)`", text)
        self.assertIn("A revisão seguinte só roda com novo `Fire revise <RUN_ID>`", text)
        self.assertNotIn("intervalo inteiro desde a base", text)

    def test_revisao_de_correcao_julga_so_o_diff_da_correcao(self):
        text = MODES["revisao"]
        secao = text.split("\n## Revisão de correção\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`MM` é a última `review` aceita", secao)
        self.assertPattern(secao, r"é de correção quando a última decisão de `## Decisões` para a `review-MM` é `ajuste review-MM`, "
                                  r"existe ao menos uma rodada aberta depois dela, e não há `contract-r\(N\+1\)` nem outra decisão "
                                  r"que abra rodada \(`ajuste final`, orientação no gate `decisao`\) depois dela")
        self.assertPattern(secao, r"vêm da resposta gravada na linha `ajuste review-MM`, expandida pelo `review-MM.md` "
                                  r"\(por exemplo \"Corrigir todos os bloqueantes\"\)")
        self.assertPattern(secao, r"`FAIL` do QA dentro da correção não a torna completa: a correção que precisou de mais de uma rodada "
                                  r"por `FAIL` continua de correção, porque o intervalo abaixo cobre todas as rodadas dela")
        self.assertPattern(secao, r"Em qualquer outro caso a revisão é completa: primeira revisão, sem `ajuste review-MM` ou sem rodada "
                                  r"depois dele, `contract-r\(N\+1\)`[^\n]*`ajuste final` ou orientação no gate `decisao`")
        self.assertNotIn("rodada aberta por outro motivo", secao)
        self.assertIn("`Fire revise <RUN_ID> completa` pede a completa", secao)
        self.assertIn("`<commit de review-MM.md>..<último commit validado>`", secao)
        self.assertIn("só os selecionados em `ajuste review-MM`", secao)
        self.assertPattern(secao, r"literalmente: \"Esta é uma revisão de correção: você julga só duas coisas, se cada achado listado foi "
                                  r"resolvido e se o diff da correção introduziu problema novo\. Pode ler o resto do código para contexto, "
                                  r"mas não aponta achado em código fora do diff, salvo o que a correção quebrou\. "
                                  r"Não reabre achado da review-MM que não foi selecionado\. Achado listado que não foi resolvido volta com "
                                  r"o mesmo Id e o mesmo Local da review-MM\. A lente de proporção vale só para o diff\.\"")
        self.assertIn("`- escopo: correção review-MM`", secao)
        self.assertIn("As demais frases literais do pedido valem como na revisão completa", secao)

    def test_revisao_de_correcao_vale_no_autodrive_e_no_fire_normal(self):
        text = MODES["revisao"]
        auto = text.split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"`review-\(NN\+1\)`\) começa sozinha, sem novo `Fire revise`, de correção ou completa pela regra")
        self.assertNotIn("sobre o intervalo inteiro desde a base", auto)
        self.assertPattern(text, r"A revisão seguinte só roda com novo `Fire revise <RUN_ID>`; ela é de correção ou completa")
        etapas = text.split("## Etapas", 1)[1].split("## Respostas ao gate", 1)[0]
        self.assertIn("Decida se ela é de correção ou completa", etapas)
        self.assertPattern(etapas, r"`escopo` presente e `correção review-MM`, com `MM` do registro de `próxima ação`, se a revisão é de correção, e ausente se é completa")
        self.assertPattern(etapas, r"grave `fase: revisao` e `próxima ação: aguardar Revisor review-NN \(correção review-MM\)` ou "
                                   r"`aguardar Revisor review-NN \(completa\)`\. Esse registro é a decisão: a etapa 4, o novo pedido e a retomada "
                                   r"o leem, não recalculam; registro sem o parêntese \(execução antiga\) vale como completa")
        self.assertIn("reaproveita `review-NN.md` válido (segundo o registro de `próxima ação`)", text)
        self.assertIn("Fire revise <RUN_ID> completa", SKILL)

    def test_modelo_da_revisao_traz_escopo_opcional_depois_do_commit(self):
        modelo = MODES["revisao"].split("## Modelo", 1)[1].split("## Limites", 1)[0]
        self.assertIn("- commit: <sha completo revisado>\n- escopo: correção review-MM\n- veredito: APROVA", modelo)
        self.assertPattern(modelo, r"`escopo` só na revisão de correção[^\n]*a revisão completa não leva o campo")

    def test_limites_da_revisao_dizem_o_que_a_correcao_deixa_de_ver(self):
        limites = MODES["revisao"].split("## Limites", 1)[1]
        self.assertPattern(limites, r"A revisão de correção não vê o que o diff da correção não toca[^\n]*"
                                    r"só aparece se a correção o quebrou de forma visível; o QA integral e o gate são a rede")

    def test_correcao_nasce_de_origem_entregue_e_desmontada(self):
        text = MODES["correcao"]
        self.assertIn("- modo: correcao", text)
        self.assertIn("- origem: <RUN_ID de origem>", text)
        self.assertIn("`teardown: feito`", text)
        self.assertIn("`git merge-base --is-ancestor`", text)
        self.assertIn("mais de uma origem elegível", text)
        self.assertIn("nenhuma execução viva do ticket", text)

    def test_correcao_adota_so_a_branch_da_origem_sem_divergencia(self):
        self.assertIn("A única branch existente que o Fire adota", SKILL)
        text = MODES["correcao"]
        self.assertIn("mesmo SHA de `origin/<branch>`", text)
        self.assertIn("sem `-b`", text)
        self.assertIn("nunca crie branch nova", text)
        self.assertIn("`base` da origem", text)

    def test_correcao_avanca_branch_local_atras_do_remoto(self):
        # Depois da entrega, outra pessoa pode publicar na branch (o merge da base feito no teste,
        # por exemplo). A local atrás do remoto avança; só divergência pausa.
        text = MODES["correcao"]
        self.assertIn("ancestral de `origin/<branch>`", text)
        self.assertIn('`git -C "<repo>" branch -f "<branch>" "origin/<branch>"`', text)
        self.assertIn("commit que não está em `origin/<branch>`", text)

    def test_correcao_classifica_pelo_gate_de_contrato(self):
        text = MODES["correcao"]
        for case in ("Coberta pelo contrato", "Fora do contrato", "Não reproduzível no repositório"):
            with self.subTest(case=case):
                self.assertIn(case, text)
        self.assertIn("O \"aprovo\" do contrato é a decisão humana sobre esse enquadramento", text)
        self.assertIn("teste que falha", text)
        for linha in ("- enquadramento: coberta", "- enquadramento: fora", "- enquadramento: nao-reproduzivel"):
            with self.subTest(linha=linha):
                self.assertIn(f"`{linha}`", text)
        self.assertIn("Contrato de correção sem nenhuma dessas linhas é falha de conferência", text)

    def test_correcao_entrega_pelo_envio_idempotente(self):
        text = MODES["correcao"]
        self.assertIn("O handoff é o da etapa 6 da skill, pelo `handoff` do perfil", text)
        self.assertIn("com `handoff: nenhum`, a publicação manual leva os commits novos à mesma branch", text)
        self.assertIn("reaproveita o MR aberto", text)
        self.assertIn("Não faça push, MR, comentário Jira", text)

    def test_ajuste_exige_execucao_concluida_e_desmontavel(self):
        text = MODES["ajuste"]
        for literal in ("`fase: concluida`", "`teardown: pendente`", "`HEAD` limpo",
                        "`modo: qualificacao`", "gate `runid`"):
            with self.subTest(literal=literal):
                self.assertIn(literal, text)
        self.assertIn("recusa sem alterar a execução", text)
        self.assertIn("`teardown: feito`: indique `Fire corrija PROJ-n`", text)
        self.assertIn("fora de `concluida`: indique a retomada", text)

    def test_ajuste_recusa_sem_descartar_e_sem_mandar_retomar_terminal(self):
        text = MODES["ajuste"]
        self.assertIn("as mudanças do humano ficam como estão", text)
        self.assertIn("salvo em `encerrada`, que não tem entrega a ajustar", text)
        self.assertIsNotNone(AutodriveContractTest.__doc__)

    def test_ajuste_registra_a_decisao_sem_ref_nova(self):
        text = MODES["ajuste"]
        self.assertIn('`- <ISO> ajuste contract-rN [ajuste]: "<texto em uma linha>"`', text)
        self.assertIn("`--gate ajuste`", text)
        self.assertIn("**Ajuste em curso:** `## Decisões` tem uma linha `[ajuste]` e a fase não é terminal", text)

    def test_ajuste_classifica_e_observavel_passa_pelo_contrato(self):
        text = MODES["ajuste"]
        self.assertIn("Na dúvida, caminho A", text)
        self.assertIn("`fire-<RUN_ID>-planejador-r(N+1)`", text)
        for case in ("Coberto pelo contrato", "Fora do contrato", "Não reproduzível no repositório"):
            with self.subTest(case=case):
                self.assertIn(case, text)
        self.assertIn("teste que falha", text)
        self.assertIn("A `aprovação execucao` já registrada continua valendo", text)

    def test_ajuste_respeita_o_limite_de_rodadas(self):
        self.assertIn("Limite já atingido: o gate `limite` vem antes de abrir a rodada", MODES["ajuste"])

    def test_etapa6_oferece_ajuste_e_correcao_aponta_para_ele(self):
        passo4 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertIn("`Fire ajuste <RUN_ID>`", passo4)
        self.assertIn("Origem com `teardown: pendente` indica `Fire ajuste <RUN_ID>`", MODES["correcao"])
        self.assertNotIn("Origem com `teardown: pendente` pede primeiro `Fire teardown", MODES["correcao"])

    def test_ajuste_desistido_volta_a_concluida(self):
        text = MODES["ajuste"]
        self.assertIn("Encerrar ou recusar num gate do ajuste grava `fase: concluida`, nunca `encerrada`", text)
        self.assertIn("commits acima do `último commit validado`", text)
        self.assertIn("etapa 6, passos 2 a 4", text)
        self.assertIn("o \"aprovo\" segue para a etapa 4", text)

    def test_retomada_le_o_modo_ajuste(self):
        retomada = SKILL.split("## Retomada e respostas")[1]
        self.assertIn("ajuste em curso", retomada)
        self.assertIn("`modos/ajuste.md`", retomada)

    def test_skill_continua_autocontida(self):
        self.assertIn("Fire é autocontido", SKILL)
        self.assertIn("nem como fallback", SKILL)


class FireQaVerifyContractTest(unittest.TestCase):
    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(re.search(pattern, text, re.S), message or f"padrão ausente: {pattern}")

    def passo1(self):
        return SKILL.split("### 5. Validar: QA")[1].split("\n2. Rode `python3 <skill>/scripts/rodada.py qa <run_dir>`")[0]

    def test_gate_canonico_so_roda_na_revisao_antes_do_revisor(self):
        etapa4 = SKILL.split("### 4. Rodada: Programador")[1].split("### 5.")[0]
        passo1, etapas = self.passo1(), MODES["revisao"].split("## Etapas")[1].split("## Correção rápida")[0]
        self.assertIn("O `gate_canônico` do perfil não roda aqui: ele é da revisão (`modos/revisao.md`), e o `PASS` não "
                      "depende dele.", passo1)
        self.assertIn("Ele não roda o gate canônico, que fica para a revisão", etapa4)
        self.assertNotIn("etapa.py gate <run_dir>`", etapa4 + passo1)
        self.assertNotIn("gate rNN", etapa4 + passo1)
        self.assertNotIn("diagnóstico justificado", SKILL)
        revisao = (Path(__file__).resolve().parents[1] / "skills/fire" / "modos/revisao.md").read_text()
        # segunda abertura do `decisao` na mesma rodada: chave nova, senão o registro devolve "já gravado" ou sai com 2
        self.assertIn("chave `gate-rNN-K`", revisao)
        self.assertIn("`K` é o número de linhas `gate` já no `piloto.md` mais 1", revisao)
        raiz = Path(__file__).resolve().parents[1] / "skills/fire"
        self.assertNotIn("`etapa.py build` roda o gate", (raiz / "adapters/claude-code.md").read_text())
        self.assertNotIn("oferecido como opcional", (raiz / "modos/ajuste.md").read_text())
        self.assertLess(etapas.index("python3 <skill>/scripts/etapa.py gate <run_dir>"),
                        etapas.index("recrute `fire-<RUN_ID>-revisor-NN`"))
        for trecho in ("É a única vez que o Fire o roda", "em segundo plano se ele passar do limite de tempo do host",
                       "`<run_dir>/evidence/rNN-gate-orquestrador.txt`", "`- <ISO> gate rNN: <código>`",
                       "Já registrado para o mesmo `HEAD`, não roda de novo.", "`falhou` não pausa",
                       "Saída 2: `aguardando-decisao` com o `motivo:`."):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, etapas)
        self.assertIn("Na retomada e no novo pedido ao QA, rode `python3 <skill>/scripts/etapa.py build <run_dir>` de novo, "
                      "com o `--relatorio` aceito na rodada: com a nota `build rNN: rodada.py 0` ele não repete o "
                      "`rodada.py build`", passo1)
        self.assertIn("a instrução `teste_alvo` do perfil, com os placeholders trocados", passo1)

    def test_contrato_sensivel_vai_ao_humano_no_autodrive(self):
        secao = MODES["autodrive"].split("## Contrato sensível\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("o gate `contrato` é do humano", secao)
        self.assertIn("`próxima ação: gate contrato sensível: <arquivos>`", secao)
        self.assertIn("sem `(piloto)` e sem linha `gate` no diário", secao)
        self.assertIn("rodada.py sensiveis <run_dir>", SKILL)
        self.assertIn("`próxima ação: gate contrato sensível: …`", MODES["autodrive"].split("## Retomada", 1)[1])

    def test_correcao_rapida_dispensa_as_etapas_do_fire(self):
        secao = MODES["revisao"].split("## Correção rápida")[1].split("\n## ")[0]
        for trecho in ("não abre rodada nem conta no limite", "não volta ao QA", "não revisa o contrato",
                       "não pergunta ao humano nem ao Piloto", "montar <run_dir> Programador --variante gate",
                       "etapa.py gate <run_dir> --correcao", "sai com 1 depois da segunda",
                       "`- <ISO> correção rápida rNN: <SHA anterior>..<HEAD>`", "gate `decisao`", "--repetir",
                       "Encerrar grava `fase: concluida`, sem handoff"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, secao)
        self.assertPattern(SKILL, r"\| `decisao` \|[^\n]*correção rápida do gate bloqueada ou esgotada")
        self.assertIn("citando `review-NN` ou `correção rápida`", SKILL)
        auto = MODES["revisao"].split("## Auto drive")[1]
        self.assertIn("sem essa linha, a retomada tomaria o gate por já respondido", auto)

    def test_bordas_do_gate_na_revisao(self):
        raiz = Path(__file__).resolve().parents[1] / "skills/fire"
        revisao, autodrive, teardown = ((raiz / f"modos/{m}.md").read_text() for m in ("revisao", "autodrive", "teardown"))
        self.assertIn("sem Registrar errata", revisao)
        self.assertIn("Outra saída 2 (`HEAD` que não descende do validado, worktree alterada pelo gate, fase errada): "
                      "passo 3, com o `motivo:`", revisao)
        self.assertLess(autodrive.index("Sem falha, rode antes `rodada.py envio <run_dir>`"),
                        autodrive.index("- Opções com sucesso:"))
        self.assertIn("gate-rNN-correcao-K.md", teardown)
        self.assertIn("`programador-rNN-gate-K.md`", SKILL)
        # a qualificação não é revisável: a exceção vem antes do comando de envio
        self.assertLess(SKILL.index("Em `modo: qualificacao`, sem envio"), SKILL.index("O envio exige revisão: rode"))

    def test_handoff_so_depois_do_envio_conferido(self):
        passo4 = SKILL.split("### 6. Concluir a entrega validada")[1].split("\n4. ")[1].split("\n## ")[0]
        self.assertLess(passo4.index("rodada.py envio <run_dir>"), passo4.index("inclua o handoff literal"))
        self.assertIn("não mostre handoff nem instrução de publicação, qualquer que seja o `handoff`", passo4)
        self.assertIn("rode `rodada.py envio <run_dir>` de novo: saída diferente de 0 mantém o gate aberto", MODES["autodrive"])

    def test_pedido_ao_qa_proibe_rodar_o_gate(self):
        qa = PEDIDOS["qa"]
        self.assertIn("a proibição de rodar o gate canônico", self.passo1())
        self.assertIn("Não rode o gate canônico: o Orquestrador o roda na revisão.", qa)
        self.assertIn("incluindo as suítes existentes que exercitam os arquivos alterados", qa)
        self.assertIn("Falha que não vem da mudança é `FAIL` cujo sintoma começa por `baseline:`", qa)
        self.assertNotIn("gate-orquestrador", qa)

    def test_modelo_de_comandos_nao_induz_contagem_zero(self):
        self.assertIn("- <comando> → <código de saída>; <N testes executados, só quando o comando roda testes>", PEDIDOS["qa"])
        self.assertNotIn("- <comando> → <código de saída>; <N testes executados>\n", PEDIDOS["qa"])

    def test_pass_formal_nao_depende_do_gate(self):
        passo2 = SKILL.split("2. Rode `python3 <skill>/scripts/rodada.py qa <run_dir>`")[1].split("\n3. ")[0]
        passo3 = SKILL.split("\n3. `resultado: defeito formal`")[1].split("\n4. ")[0]
        self.assertIn("nenhuma menção a zero testes; worktree limpa", passo2)
        self.assertNotIn("gate", passo2 + passo3)

    def test_retomada_do_qa_confere_o_build_sem_gate(self):
        retomada = SKILL.split("## Retomada e respostas")[1]
        self.assertIn("antes do pedido ao QA, rode `etapa.py build <run_dir>` (com o `--relatorio` aceito) de novo: ele "
                      "não repete o `rodada.py build` e confere que o `HEAD` é o commit que o build aceitou; senão, sai "
                      "2: `aguardando-decisao`.", retomada)

    def test_impressao_digital_define_a_segunda_tentativa(self):
        self.assertIn("uma linha por falha: `E<n>: <nome do teste ou da verificação que falhou>: <sintoma observável>`", PEDIDOS["qa"])
        self.assertIn("falha de baseline: `baseline: <comando>: <trecho do log>`", PEDIDOS["qa"])
        self.assertPattern(SKILL, r"A impressão digital de uma falha é a linha de `## Sintoma` até o segundo `: `")
        self.assertPattern(SKILL, r"o script marca a que já apareceu num `FAIL` anterior\. Impressão digital marcada, ou "
                                  r"sintoma equivalente ao de uma rodada anterior \(a equivalência é sua\), é a segunda "
                                  r"tentativa da mesma correção")

    def test_falha_de_baseline_do_verify_vai_ao_humano(self):
        self.assertIn("sintoma começa por `baseline:`", SKILL)
        self.assertPattern(SKILL, r"`FAIL` de baseline ou ambiente também pede decisão")

    assertPattern = FireProcessContractTest.assertPattern


class FireContratoDesignOntologiaTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_modelo_do_contrato_tem_as_tres_secoes_na_ordem(self):
        modelo = PEDIDOS["planejador"]
        self.assertPattern(modelo, r"## Fora de escopo\n## Design\n## Ontologia\n## Conhecimento\n## Arquivos")
        for linha in ("- cria: <id>", "- muda: <id>", "- aposenta: <id>", "- termos: <Nome>", "- indisponível na base",
                      "- adr: <caminho>", "- documento: <caminho>"):
            self.assertIn(linha, modelo)

    def test_gatilhos_de_design_em_lista_fechada_e_registrados(self):
        self.assertIn("Gatilhos de `## Design` (lista fechada)", SKILL)
        for trigger in ("`<gatilho_banco>`", "`sync`", "`segurança`", "`multi-módulo`",
                        "`ontologia`", "`humano`"):
            with self.subTest(trigger=trigger):
                self.assertIn(trigger, SKILL)
        self.assertIn("- gatilho de design: nenhum", SKILL)
        self.assertIn("- gatilho de design: <gatilhos separados por vírgula>", SKILL)
        self.assertIn("Com gatilho, `## Design` é obrigatório", SKILL)

    def test_base_resolvida_na_etapa_2_antes_do_contrato(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertLess(etapa2.index("fetch -q origin"), etapa2.index("pedido.py montar <run_dir> Planejador"))
        self.assertIn("base: <base_padrão> @ <SHA completo>", etapa2)
        self.assertIn("não faça `fetch` nem recalcule a base", etapa2)
        self.assertIn("revisão do contrato", etapa2)
        self.assertIn("não a sobrescreve", etapa2)

    def test_etapa_3_cria_worktree_pelo_sha_registrado_sem_fetch(self):
        etapa3 = SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]
        self.assertNotIn("fetch", etapa3)
        self.assertIn("SHA registrado em `base` na etapa 2", etapa3)
        self.assertIn("worktree add -b", etapa3)
        self.assertIn("etapa.py worktree <run_dir>", etapa3)

    def test_pedido_do_planejador_le_a_base_por_show_e_grep(self):
        modelo = PEDIDOS["planejador"]
        self.assertIn("git -C {{repositorio}} show {{sha}}:AGENTS.md", modelo)
        self.assertIn("git -C {{repositorio}} show {{sha}}:_docs/ontology/README.md", modelo)
        self.assertIn("git -C {{repositorio}} show {{sha}}:{{indice_ontologia}}", modelo)
        self.assertNotIn("ontology-index.json", modelo)
        self.assertIn("git -C {{repositorio}} grep -i <palavra> {{sha}} -- {{dominio_ontologia}}`", modelo)
        self.assertIn("Nunca use o working tree do checkout principal como fonte da ontologia", modelo)

    def test_pedido_do_planejador_consulta_o_acervo_kb_sem_bloquear(self):
        # o comando é montado pelo `montagem.py` (modo por `- tipo:` ou pela branch, ver test_pedido); as regras vão no modelo
        self.assertIn("/bin/kb search --project", MONTAGEM_PY)
        self.assertIn("--mode {modo_kb(run_dir)}", MONTAGEM_PY)
        self.assertIn("ela escolhe `<branch_bug>/` e o modo do `kb search` do Planejador", SKILL)
        modelo = PEDIDOS["planejador"]
        self.assertIn("Consulte também o acervo `kb` com `{{kb}}`", modelo)
        self.assertIn("`- risco conhecido (kb <id8>): <título> — <por que se aplica>`", modelo)
        self.assertIn("`{{raiz}}/bin/kb outcome <id8> approved|partial|irrelevant|outdated`", modelo)
        self.assertIn("categoria posicional", modelo)
        for desfecho in ("approved", "partial", "irrelevant", "outdated"):
            self.assertIn(f"`{desfecho}`", modelo)
        self.assertIn("`outdated` arquiva a memória para todos os projetos", modelo)
        self.assertIn("só quando o código da base registrada a contradiz", modelo)
        self.assertIn("começa pelo id (memória ou documento)", modelo)
        self.assertIn("`- nota:` em `## Decisões e lacunas`", modelo)
        self.assertIn("não bloqueia o contrato", modelo)

    def test_pedido_do_planejador_exige_regras_fora_de_expectations(self):
        modelo = PEDIDOS["planejador"]
        for trecho in ("cada requisito uma vez em Intent ou Context", "Cada expectativa referencia sua origem",
                       "esclareça o requisito antes da aprovação", "Reserve cenários e roteiros de validação a Expectations",
                       "o Programador não recebe Expectations"):
            self.assertIn(trecho, modelo)

    def test_passo_4_confere_gatilho_design_e_conhecimento(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo4 = etapa2.split("4. Confira o arquivo:")[1].split("5.")[0]
        self.assertIn("- gatilho de design:", passo4)
        self.assertIn("`nenhum` ou uma lista só de gatilhos da lista fechada", passo4)
        self.assertIn("`## Design` diferente de `-` quando há gatilho", passo4)
        self.assertIn("todo caminho de `## Conhecimento` coberto por `## Arquivos`", passo4)
        self.assertIn("Planejador não entregou contract-rN", passo4)

    def test_passo_4_tem_retry_unico_do_planejador(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo4 = etapa2.split("4. Confira o arquivo:")[1].split("\n5.")[0]
        self.assertIn("um único novo pedido ao Planejador", passo4)
        self.assertIn("saída `contract-r(N+1).md`", passo4)
        self.assertIn("com o valor lido e o formato esperado", passo4)
        self.assertIn("no máximo um retry", passo4)
        self.assertIn("só os destinos de documentação, sem texto livre", PEDIDOS["planejador"])

    def test_gate_contrato_mostra_design_ontologia_gatilho_e_critica(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("`## Design` resumido", etapa2)
        self.assertIn("`## Ontologia`", etapa2)
        self.assertIn("`gatilho de design`", etapa2)
        self.assertIn("resumo da crítica", etapa2)

    def test_mudar_ontologia_ou_conhecimento_apos_aprovacao_reabre_contrato(self):
        self.assertPattern(
            SKILL,
            r"Mudar `## Ontologia` ou `## Conhecimento` depois da aprovação.{0,120}contract-r\(N\+1\)`",
        )


class FireCriticoContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critico_e_papel_que_so_le(self):
        self.assertPattern(SKILL, r"`papel:` é exatamente[^\n]*`Crítico`")
        self.assertIn("| Crítico | Lê ticket, contrato e repositório na base; aponta falhas do contrato; não altera nada.", SKILL)
        self.assertIn("Você só lê: não edita, não faz commit e não executa build nem testes.", SKILL)
        self.assertIn("fire-<RUN_ID>-critico-rN", SKILL)
        self.assertIn("Critico-rN=<nome>", SKILL)
        self.assertIn("Critico-rN=dispensado=<nome>", SKILL)

    def test_critica_so_com_gatilho_e_contexto_isolado(self):
        self.assertIn("só quando `gatilho de design` não é `nenhum`", SKILL)
        self.assertIn("crítica contract-rN: não executada: contexto_isolado", SKILL)
        self.assertIn("`fase: critica`", SKILL)
        self.assertIn("por si só, não aciona o gatilho", SKILL)
        self.assertIn("nenhuma expectativa pode introduzir requisito oculto, mesmo sem Crítico", SKILL)

    def test_fase_critica_no_vocabulario(self):
        self.assertPattern(SKILL, r"`fase` só usa:[^\n]*`critica`")
        self.assertIn("critica", ff.PHASES)

    def test_modelo_da_critica_e_aceite(self):
        for field in ("# Crítica contract-rN", "- veredito: PRONTO", "## Compreensão",
                      "| Id | Tipo | Severidade | Onde | Fonte |", "## Prontidão"):
            with self.subTest(field=field):
                self.assertIn(field, SKILL)
        self.assertIn("`PRONTO` ou `AJUSTAR`", SKILL)
        for kind in ("`premissa`", "`contradição`", "`borda`", "`requisito-oculto`",
                     "`ontologia`", "`inverificável`"):
            with self.subTest(kind=kind):
                self.assertIn(kind, SKILL)
        self.assertIn("`requisito-oculto` só aparece como `bloqueante`", SKILL)
        self.assertIn("`AJUSTAR` traz ao menos um achado", SKILL)
        self.assertIn("contract-rN-critica-retry.md", SKILL)

    def test_contrato_sem_id_de_expectativa_fora_dela_antes_do_gate(self):
        # Regressão: o contract-r2 citava E<n> em Decisões e lacunas; o insumos.py só o recusou
        # depois da aprovação e da worktree, no gate `decisao`.
        etapa2 = SKILL.split("### 2. Derivar")[1].split("### 3.")[0]
        self.assertIn("Fora de Expectations, não cite os IDs `E<n>`, nem ao responder um achado que os cite", PEDIDOS["planejador"])
        passo4 = etapa2.split("4. Confira o arquivo")[1].split("5. Crítica do contrato")[0]
        self.assertIn("`python3 <skill>/scripts/insumos.py --checar <run_dir>/contract-rN.md` sai com 0", passo4)
        passo5 = etapa2.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("com o lembrete de não citar `E<n>` fora de Expectations mesmo quando o achado o cita", passo5)

    def test_critica_limitada_a_duas_e_fora_do_limite_de_rodadas(self):
        self.assertIn("No máximo 2 críticas por apresentação do gate `contrato`", SKILL)
        self.assertIn("Críticas não contam no limite de 5 rodadas", SKILL)
        self.assertIn("achados residuais", SKILL)

    def test_pedido_ao_critico_nao_leva_historico_do_planejador(self):
        self.assertIn("Nunca envie o histórico, as respostas nem o texto de pedido do Planejador", SKILL)

    def test_ajustar_com_bloqueante_abre_contrato_novo(self):
        self.assertIn("crítica contract-rN: AJUSTAR → contract-r(N+1)", SKILL)
        self.assertIn("recomendada `Ajustar`", SKILL)

    def test_limite_registra_que_critica_nao_prova_contrato(self):
        self.assertIn("A crítica não prova o contrato", SKILL)
        self.assertIn("não promete revisão adversarial", SKILL)

    def test_retomada_em_fase_contrato_ou_critica(self):
        retomada = SKILL.split("Retomar de `pausada` ou de queda:")[1]
        self.assertIn("Em `fase: contrato` ou `critica`: contrato ou crítica com relatório válido no disco não é pedido de novo", retomada)
        self.assertIn("retry único do passo correspondente da etapa 2, com saída nova", retomada)


class FireConhecimentoContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_programador_recebe_as_tres_secoes(self):
        etapa4 = SKILL.split("### 4. Rodada: Programador")[1].split("### 5.")[0]
        modelo = PEDIDOS["programador"]
        for section in ("`## Design`", "`## Ontologia`", "`## Conhecimento`"):
            with self.subTest(section=section):
                self.assertIn(section, modelo)
        self.assertIn("sem a seção Expectations", etapa4)
        for trecho in ("destino documental vigente", "test_<id>__<cenário>", "_docs/adrs/", "ddd-decisions-log.md"):
            self.assertIn(trecho, modelo)

    def test_aceite_exige_conhecimento_no_diff(self):
        self.assertPattern(
            SKILL,
            r"diff `<base>\.\.HEAD` só em `## Arquivos` e com todo caminho de `## Conhecimento`",
        )

    def test_lente_de_revisao_ganha_perguntas_de_ontologia_e_conhecimento(self):
        text = MODES["revisao"]
        self.assertIn("comportamento mudou sem axioma criado ou alterado", text)
        self.assertIn("axioma alterado sem critério que o justifique", text)
        self.assertIn("decisão de `## Design` sem destino em `## Conhecimento`", text)

    def test_correcao_herda_secoes_e_critica_da_origem(self):
        text = MODES["correcao"]
        self.assertIn("herda `## Design`, `## Ontologia` e `## Conhecimento`", text)
        self.assertIn("parte do contrato da origem", text)
        self.assertIn("não sobrescreve a base da correção", text)

    def test_resumo_final_lista_ontologia_e_conhecimento(self):
        self.assertIn("a `## Ontologia` declarada, os documentos de `## Conhecimento`", SKILL)


class FireOntologiaContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critica_sem_gatilho_deixa_nota(self):
        passo5 = SKILL.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("`- <ISO> crítica contract-rN: dispensada (sem gatilho)`", passo5)
        self.assertIn("a nota de dispensada ou de não executada", SKILL)

    def test_ontologia_detectada_pela_base_nao_pelo_checkout(self):
        passo1 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("2. Grave `contrato:")[0]
        self.assertIn("nunca pelo checkout", passo1)
        self.assertIn("cat-file -e <SHA>:ontologia.json", passo1)
        self.assertNotIn("ontology-tools", passo1)
        self.assertIn("show <SHA>:Makefile` traz a linha `ontology-diff:`", passo1)
        self.assertIn("`- <ISO> ontologia: indisponível na base`", passo1)

    def test_contrato_com_axioma_cobre_o_indice_em_arquivos(self):
        self.assertPattern(
            SKILL,
            r"`cria`, `muda` ou `aposenta` em `## Ontologia`, `## Arquivos` cobrindo o índice da base "
            r"\(o campo `indice` do `ontologia\.json` no SHA.{0,80}ontology-retirements\.json` com `aposenta`",
        )

    def test_programador_recebe_regra_de_ingestao(self):
        modelo = PEDIDOS["programador"]
        self.assertIn("`{{dominio_ontologia}}/<BC>/`, seguido de `make ontology-index`", modelo)
        self.assertIn("`make ontology-retire ID=<id> REASON=<motivo> TICKET=<PROJ-n>`", modelo)

    def test_aceite_pela_igualdade_de_conjuntos_por_operacao(self):
        etapa4 = SKILL.split("### 4. Rodada: Programador")[1].split("### 5.")[0]
        self.assertIn("`make -s ontology-diff BASE=<SHA da base>` na worktree", etapa4)
        self.assertIn("cada conjunto é igual ao declarado na operação correspondente", etapa4)
        for pair in ("`cria` com `created`", "`muda` com `changed`", "`aposenta` com `retired`",
                     "`termos` com `terms_changed`"):
            self.assertIn(pair, etapa4)
        self.assertNotIn("a união de `created`", etapa4)
        self.assertIn("vazio quando `## Ontologia` é `-`", etapa4)
        self.assertIn("cita cada ID fora do declarado ou declarado e não entregue", etapa4)

    def test_base_sem_fingerprint_desliga_a_checagem(self):
        etapa4 = SKILL.split("### 4. Rodada: Programador")[1].split("### 5.")[0]
        self.assertPattern(
            etapa4,
            r"`fingerprints_in_base: false`, a checagem de ontologia não vale.{0,200}"
            r"sem tratar a entrega como inválida",
        )

    def test_qa_usa_teste_do_axioma_como_evidencia(self):
        self.assertIn("com o teste `test_<id>__*` executado por você", PEDIDOS["qa"])
        self.assertNotIn("make verify", PEDIDOS["qa"])

class FireProjetoContractTest(unittest.TestCase):
    def test_qualificacao_de_projeto_exige_pedido_status_host_e_ticket(self):
        secao = QUALIFICACAO.split("## Qualificação de projeto")[1]
        for trecho in ("`Fire qualifique o projeto <nome> para PROJ-n`", "precisa estar `em qualificação`",
                       "Projeto `suportado` ou `planejado` recusa o modo", "ticket dedicado à qualificação",
                       "O host precisa estar `suportado`", "`- <ISO> qualificação de projeto: <nome>`",
                       "O resto é Fire normal",
                       "saída diferente de 0 de `etapa.py abrir --nome` recusa o modo, sem gate `projeto`",
                       "exceto a saída 2 com `motivo: identidade indisponível`, que pausa antes de criar arquivos, "
                       "como na etapa 1"):
            self.assertIn(trecho, secao)
        self.assertIn('"Fire qualifique o projeto NOME para PROJ-n"', SKILL.split("\n---\n")[0])
        self.assertIn('Pedido explícito "Fire qualifique o projeto <nome> para PROJ-n"', SKILL)
        self.assertIn("A única exceção é o pedido de qualificação de projeto", SKILL)
        self.assertIn("`Fire corrija` cuja execução de origem tem a nota `qualificação de projeto:`", SKILL)
        self.assertIn("O projeto da execução precisa estar `suportado`.", QUALIFICACAO)
        self.assertIn("o pedido de projeto prevalece sobre o de host", SKILL)

    def test_qualificacao_de_projeto_tem_criterio_e_evidencia(self):
        secao = QUALIFICACAO.split("## Qualificação de projeto")[1]
        for trecho in ("o `gate_canônico` do Orquestrador com código 0 (nota `gate rNN: 0` e `evidence/rNN-gate-orquestrador.txt`) e testes executados no log",
                       "o perfil aceito por `perfil.py execucao`", "e `teardown: feito`",
                       "com o RUN_ID na coluna Evidência, em uma alteração separada e revisável",
                       "A qualificação não autoriza suporte para outros projetos nem hosts"):
            self.assertIn(trecho, secao)

    def test_selecao_usa_o_script_e_gate_projeto(self):
        self.assertIn("python3 <skill>/scripts/etapa.py abrir --cwd <diretório corrente>", SKILL)
        self.assertIn("Saída 2 com `motivo: identidade indisponível`: pause antes de criar arquivos", SKILL)
        self.assertIn("saída 2 sem linha `motivo:` (erro de uso)", SKILL)
        self.assertNotIn("sem `candidatos:` (identidade indisponível)", SKILL)
        self.assertIn(
            "| `projeto` | perfil de projeto sem seleção | uma opção por perfil candidato, com o `repositório` "
            "do perfil na descrição | nenhuma |",
            SKILL,
        )
        self.assertIn("Fire para PROJ-n em <projeto>", SKILL)

    def test_etapa_1_usa_o_abrir_e_o_teardown_guarda_a_receita(self):
        etapa1 = SKILL.split("### 1. Coletar")[1].split("### 2.")[0]
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertNotIn("ioreg -rd1", etapa1)
        self.assertIn("saída 2 com `motivo: identidade indisponível` pausa antes de criar arquivos", etapa1)
        self.assertIn("--show-toplevel", MONTAGEM_PY)  # a raiz do `kb` do Planejador
        self.assertIn("Recalcule `macos:<IOPlatformUUID>:<usuário>` com `ioreg -rd1 -c IOPlatformExpertDevice` e "
                      "`id -un` e compare com o manifesto.", TEARDOWN)
        # a correção não roda a seleção, logo não roda o `abrir`: a receita fica escrita no modo
        self.assertIn("calcule a identidade `macos:<IOPlatformUUID>:<usuário>` com `ioreg -rd1 -c IOPlatformExpertDevice` e "
                      "`id -un`; se não estiver disponível, pause antes de criar arquivos", MODES["correcao"])
        # a retomada e a revisão recalculam a identidade sem o `abrir`: a receita fica na seção Retomada
        retomada = SKILL.split("## Retomada e respostas")[1].split("## Limites")[0]
        self.assertIn("Recalcule a identidade `macos:<IOPlatformUUID>:<usuário>` com `ioreg -rd1 -c IOPlatformExpertDevice` "
                      "e `id -un`; identidade indisponível pausa, como na etapa 1.", retomada)
        self.assertIn("a mesma identidade `ambiente` da execução, como na retomada", MODES["revisao"])

    def test_selecao_congela_e_tem_legado(self):
        self.assertIn("copie o perfil para `<run_dir>/projeto.md`", SKILL)
        self.assertIn("nunca do arquivo da skill; a execução nunca troca de projeto", SKILL)
        self.assertIn(
            "Execução sem `<run_dir>/projeto.md` e sem a nota `projeto:`, criada antes dos perfis, usa `<skill>/projetos/demo-ios.md`",
            SKILL,
        )

    def test_execucao_viva_e_do_projeto_do_pedido(self):
        ativacao = SKILL.split("## Ativação")[1].split("## Convenções")[0]
        for trecho in ("selecione antes o projeto do pedido", "em `$FIRE_OUT/<TICKET>/` desse projeto",
                       "`python3 <skill>/scripts/perfil.py execucao <run_dir>`",
                       "execução com saída diferente de 0 fica fora da seleção, citada ao humano com a linha `motivo:`",
                       "nesta busca, a seleção só filtra as execuções pelo projeto, sem a regra de status da matriz nem gate de `suportado`; um projeto não `suportado` ainda acha a execução viva dele"):
            self.assertIn(trecho, ativacao)
        self.assertIn("a etapa 1 reaproveita o perfil escolhido e aplica a regra de status da matriz", ativacao)
        self.assertNotIn("a etapa 1 reaproveita essa seleção", ativacao)
        self.assertIn("| `runid` | escolha entre execuções elegíveis | uma opção por execução, com projeto, fase e data", SKILL)

    def test_copia_antes_do_run_md_e_nota_com_origem(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Plataforma")[0]
        self.assertIn("e antes de gravar `run.md`, copie o perfil para `<run_dir>/projeto.md`", selecao)
        self.assertIn("`- <ISO> projeto: <nome> de <caminho do perfil copiado>`", selecao)
        self.assertIn("Depois de gravar `run.md`, confirme com `python3 <skill>/scripts/perfil.py execucao <run_dir>`", selecao)
        self.assertNotIn("a linha `- <ISO> projeto: <nome>`.", SKILL)

    def test_retomada_e_teardown_validam_o_perfil_da_execucao(self):
        retomada = SKILL.split("## Retomada e respostas")[1].split("Resposta do humano")[0]
        passo1 = TEARDOWN.split("\n1. ")[1].split("\n2. ")[0]
        for texto in (retomada, passo1):
            self.assertIn("`python3 <skill>/scripts/perfil.py execucao <run_dir>`", texto)
        self.assertIn("saída diferente de 0 e fase atual terminal (`concluida` ou `encerrada`): não grave nada, só informe a linha `motivo:` e pare", retomada)
        self.assertIn("em fase não terminal, grave `fase: pausada` com a linha `motivo:` em `próxima ação` e pare", retomada)
        self.assertIn("saída diferente de 0 recusa o teardown sem alterar nada", passo1)
        self.assertNotIn("saída 2", retomada + passo1)
        self.assertNotIn("(ou o perfil legado)", SKILL)

    def test_repositorio_e_chave_vem_do_perfil(self):
        self.assertIn("`repositório` = `repositório` do perfil", SKILL)
        self.assertNotIn("Verifique PROJ-n e repositório", SKILL)

    def test_etapa1_retomada_e_gate_amarram_o_perfil(self):
        etapa1 = SKILL.split("### 1. Coletar")[1].split("### 2.")[0]
        passo2 = etapa1.split("\n2. ")[1].split("\n3. ")[0]
        self.assertIn(
            'Antes de criar `<run_dir>`, selecione o projeto; logo depois, e antes de gravar `run.md`, copie o perfil para '
            '`<run_dir>/projeto.md` (ver "Seleção do projeto").',
            passo2,
        )
        self.assertIn("Descubra os perfis de modelo pelo adapter", etapa1)
        self.assertNotIn("Descubra perfis pelo adapter", SKILL)
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "Sem candidato, saída 2 sem linha `motivo:` (erro de uso) ou saída diferente de 0 e 2: mostre a saída do script e pause sem criar a execução. "
            "Com a escolha, rode de novo com `--nome <escolhido>`; o gate só oferece projetos `suportado` na linha `candidato:` e, "
            "se nenhum candidato for `suportado`, mostre a saída do script e pause sem criar a execução, sem gate vazio.",
            selecao,
        )
        self.assertIn(
            "é execução inconsistente: a retomada pausa e o teardown recusa, sem alterar mais nada.",
            selecao,
        )
        retomada = SKILL.split("## Retomada e respostas")[1].split("Resposta do humano")[0]
        self.assertIn("Com saída 0, leia `run.md`, o perfil da linha `perfil:` e a plataforma do perfil", retomada)
        self.assertIn("A retomada não troca o projeto da execução: ele vem de `perfil.py execucao`.", retomada)

    def test_skill_sem_literais_do_demo_ios(self):
        LITERAIS = ("demo-ios-fire", "DemoApp.xcodeproj", "sim-gate-delete",
                    "Swift e Foundation", "func test[", "`develop`", "origin/main",
                    "make verify SIMULATOR_DEVICE", "base: main @", "`realm`",
                    "make <alvo>", "'*Tests*'", "feat/PROJ-123")
        for nome, texto in (("SKILL", SKILL), ("qualificacao", QUALIFICACAO), ("teardown", TEARDOWN),
                            ("base-alternativa", BASE_ALTERNATIVA)):
            for literal in LITERAIS:
                with self.subTest(arquivo=nome, literal=literal):
                    self.assertNotIn(literal, texto)

    def test_skill_cita_os_campos_do_perfil(self):
        referencias = (
            "<FIRE_WORKTREE_ROOT>/<prefixo_worktree>-<TICKET>",
            "- base: <base_padrão> @ <sha completo>",
            "- branch: <branch_outros>/PROJ-123-slug",
            "- branch proposta: <branch_outros>/PROJ-123-slug",
            "`<branch_bug>/` para ticket de bug no Jira, `<branch_outros>/` para os demais",
            "`testes_padrão` e `testes_caminhos`",
            "a instrução `teste_alvo` do perfil",
            "`gate_canônico` do perfil",
            "nem branch listada em `bases_proibidas`",
            "`<gatilho_banco>` (migração do banco com risco de perda de dados)",
        )
        for referencia in referencias:
            with self.subTest(referencia=referencia):
                self.assertIn(referencia, SKILL)

        for referencia, texto in (
            ("Branch listada em `bases_proibidas` é recusada.", BASE_ALTERNATIVA),
            ("com `teardown_extra` diferente de `-`, rode-o com `{WORKTREE}` trocado pela worktree", TEARDOWN),
        ):
            with self.subTest(referencia=referencia):
                self.assertIn(referencia, texto)

    def test_skill_le_a_plataforma(self):
        for trecho in (
            "`<skill>/plataformas/<plataforma>.md`, com `<plataforma>` do perfil da execução",
            "A plataforma não é copiada para `<run_dir>`",
            "Arquivo da plataforma ausente pausa a etapa 3 antes de criar recursos e recusa o teardown sem alterar nada",
            "no teardown, informe-o ao humano sem gravar",
            "Com saída 0, leia `run.md`, o perfil da linha `perfil:` e a plataforma do perfil, e confira",
            "leitura do repositório e o `## Preflight` da plataforma.",
            "Crie os recursos de `## Recursos` da plataforma, na ordem dela",
            "os demais placeholders `{...}` valem o que `## Recursos` da plataforma define",
        ):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, SKILL)
        self.assertIn("siga `## Teardown` da plataforma.", TEARDOWN)

    def test_skill_e_modos_sem_literais_de_plataforma(self):
        LITERAIS = ("xcrun", "xcodebuild", "simctl", "DerivedData", "deriveddata", "WorkspacePath", "xcodeproj",
                    "iPhone", "FIRE_SIM_DEVICE", "runtime", "simulador", "Simulador", "{SIMULADOR}", "No demo-ios")
        for nome, texto in (("SKILL", SKILL), ("correcao", MODES["correcao"]), ("revisao", MODES["revisao"]),
                            ("qualificacao", QUALIFICACAO), ("teardown", TEARDOWN),
                            ("base-alternativa", BASE_ALTERNATIVA)):
            for literal in LITERAIS:
                with self.subTest(arquivo=nome, literal=literal):
                    self.assertNotIn(literal, texto)

    def test_adapters_sem_ferramentas_de_plataforma(self):
        for host, text in ADAPTER_FILES.items():
            for literal in ("xcodebuild", "xcrun", "simctl", "CoreSimulatorService"):
                with self.subTest(host=host, literal=literal):
                    self.assertNotIn(literal, text)
        for host in ("claude-code",):
            self.assertIn("`ferramentas` da plataforma do projeto", ADAPTER_FILES[host])

    def test_pilha_do_perfil_entra_pelo_numero_proprio(self):
        pilha = (ROOT / "skills/fire/projetos/demo-ios.md").read_text().split("## Pilha\n")[1]
        linhas = [linha for linha in pilha.splitlines() if linha.strip()]
        self.assertEqual(len(linhas), 2)
        self.assertTrue(linhas[0].startswith("3. "), linhas[0])
        self.assertTrue(linhas[1].startswith("4. "), linhas[1])
        etapa4 = SKILL.split("### 4. Rodada: Programador")[1].split("### 5.")[0]
        self.assertIn("2. O que o projeto já tem: procure extension, helper, componente ou serviço antes de criar outro.\n"
                      "{{pilha}}\n5. Um pacote que o projeto já declara.", PEDIDOS["programador"])
        self.assertIn("as duas linhas de `## Pilha`", etapa4)
        self.assertNotIn("linha 3 de", SKILL)
        self.assertNotIn("linha 4 de", SKILL)

    def test_regra_dos_campos_exclui_repositorio_e_nome(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn("todo campo do perfil citado nesta skill, como `<campo>` ou pelo nome "
                      "(por exemplo, \"`teste_alvo` do perfil\"), exceto `<repositório>` e `<nome>`, é o valor de "
                      "`<run_dir>/projeto.md`", selecao)
        self.assertNotIn("todo `<campo>` citado nesta skill", SKILL)
        self.assertIn("`<repositório>` é o `repositório:` de `run.md`", selecao)
        self.assertIn("`<nome>` segue o contexto", selecao)

    def test_gate_projeto_mostra_motivo_e_repositorio_de_cada_candidato(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "O gate mostra a linha `motivo:` do script e, em cada opção, o `repositório` do perfil candidato, "
            "da linha `candidato:` do script.",
            selecao,
        )
        self.assertIn(
            "o diretório corrente não tem perfil; escolher <X> roda em <repositório de X>",
            selecao,
        )

    def test_fire_projetos_aponta_a_pasta_de_perfis_do_harness(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "Com `FIRE_PROJETOS` definido, os perfis vêm dessa pasta (uso do harness), "
            "e a cópia congelada segue a mesma regra.",
            selecao,
        )

    def test_teardown_le_o_perfil_congelado(self):
        teardown = TEARDOWN
        passo1 = teardown.split("\n1. ")[1].split("\n2. ")[0]
        self.assertIn("o perfil da linha `perfil:`", passo1)
        self.assertIn("`teardown_extra` é o único campo do perfil que executa comando", passo1)

    def test_pedido_ao_worker_nao_leva_placeholder_sem_troca(self):
        self.assertIn("placeholder sem troca", SKILL)
        self.assertIn('problemas.append(f"placeholder sem troca: {marca}")', PEDIDO_PY)
        self.assertIn('raise pedido.Uso(f"campo sem valor:', MONTAGEM_PY)

    def test_main_so_aparece_no_exemplo_de_injecao(self):
        self.assertEqual(SKILL.count("`main`"), 1)
        self.assertIn("push em `main`, merge, transição do ticket", SKILL)

    def test_modos_nao_citam_envio_nem_develop(self):
        for modo in ("correcao", "revisao"):
            for literal in ("envio-externo", "develop"):
                with self.subTest(modo=modo, literal=literal):
                    self.assertNotIn(literal, MODES[modo])

    def test_correcao_usa_o_projeto_da_origem(self):
        text = MODES["correcao"]
        for trecho in ("A correção não roda a seleção do projeto: o projeto é o da origem",
                       "`python3 <skill>/scripts/perfil.py execucao <run_dir>`",
                       "execução com saída diferente de 0 não é elegível",
                       "saída diferente de 0 recusa sem criar a execução, informando o `motivo:`",
                       "nenhuma execução viva do ticket no projeto da origem",
                       "o arquivo da linha `perfil:` de `perfil.py execucao` da origem",
                       "gate `runid` com projeto, branch e data",
                       "carrega a nota `qualificação de projeto:`",
                       "Antes de gravar `run.md`, copie"):
            self.assertIn(trecho, text)
        step1 = text.split("1. **Coletar.**")[1].split("2. **Contrato.**")[0]
        self.assertLess(step1.index("Antes de gravar `run.md`, copie"), step1.index("```markdown"))

    def test_revisao_resolve_o_projeto_da_execucao(self):
        text = MODES["revisao"]
        self.assertIn("perfil.py execucao <run_dir>", text)
        self.assertIn("recuse informando o `motivo:`, sem gravar nada", text)

    def test_publicacao_segue_o_handoff_do_perfil(self):
        self.assertIn("A publicação fica fora do Fire, pelo `handoff` do perfil", SKILL)
        self.assertNotIn("A publicação pertence ao fluxo separado", SKILL)


class FireFinalReviewF3Test(unittest.TestCase):
    def test_etapa1_confirma_com_saida_diferente_de_0(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Plataforma")[0]
        self.assertIn("confirme com `python3 <skill>/scripts/perfil.py execucao <run_dir>`; saída diferente de 0 grava `fase: pausada`", selecao)

    def test_etapa6_qualificacao_usa_modo(self):
        etapa6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertIn("Em `modo: qualificacao`,", etapa6)
        self.assertNotIn("Em qualificação,", etapa6)

    def test_etapa1_modo_qualificacao_so_para_host(self):
        self.assertIn("Em qualificação de host, grave `modo: qualificacao`", SKILL)
        self.assertNotIn("Em qualificação, grave", SKILL)


class FireAutorizacaoF4Test(unittest.TestCase):
    FRASE_WORKER = ("O humano autorizou nesta execução build, testes e commits locais nesta "
                    "worktree; isso vale sobre a proibição do `AGENTS.md` só para este pedido.")
    FRASE_QA = ("O humano autorizou nesta execução build e testes nesta worktree; isso vale sobre a "
                "proibição do `AGENTS.md` só para este pedido.")
    FRASE_REVISOR = ("Nesta execução o humano autorizou build, testes e commits locais na worktree, "
                     "apesar da proibição do `AGENTS.md`; não aponte isso como violação. Você "
                     "continua só lendo.")
    AVISO_DO_GATE = (
        "No gate `contrato`, com `autorizacao_execucao: contrato` e sem `aprovação execucao` em "
        "`## Decisões`, a justificativa da opção Aprovar diz que aprovar também autoriza build, "
        "testes e commits locais nesta execução, apesar do `AGENTS.md` do projeto. A autorização "
        "não é gate próprio: vem nesta mesma pergunta.")

    def test_convencao_de_decisoes_aceita_ref_execucao(self):
        convencao = SKILL.split("Cada decisão humana vira uma linha em `## Decisões` de `run.md`")[1].split("\n")[0]
        self.assertIn("`execucao` (só para a autorização de execução)", convencao)

    def test_formato_aceita_aprovacao_execucao(self):
        linha = '- 2026-11-12T10:00:00Z aprovação execucao: "aprovo"\n'
        decisao = ff.decisions(linha)
        self.assertEqual([(d.kind, d.ref, d.reply) for d in decisao],
                         [("aprovação", "execucao", "aprovo")])

    def test_formato_nao_restringe_o_tipo_pelo_ref(self):
        linha = '- 2026-11-12T10:00:00Z ajuste execucao: "volte"\n'
        self.assertEqual([(d.kind, d.ref) for d in ff.decisions(linha)], [("ajuste", "execucao")])

    def test_formato_nao_aceita_ref_desconhecido(self):
        self.assertEqual(ff.decisions('- 2026-11-12T10:00:00Z aprovação autorizacao: "aprovo"\n'), [])

    def test_auditoria_de_contrato_ignora_a_autorizacao_de_execucao(self):
        texto = ('- 2026-11-12T10:00:00Z aprovação contract-r1: "aprovo"\n'
                 '- 2026-11-12T10:00:00Z aprovação execucao: "aprovo"\n')
        self.assertEqual(audit._approved_contract(texto), "contract-r1.md")

    def test_catalogo_do_gate_contrato_leva_o_aviso_de_autorizacao(self):
        catalogo = SKILL.split("| Gate | Quando (`próxima ação`)")[1].split("## Etapas")[0]
        self.assertIn(self.AVISO_DO_GATE, catalogo)
        self.assertGreater(catalogo.index(self.AVISO_DO_GATE), catalogo.index("| `review-NN` |"))

    def test_passo_7_diz_que_a_autorizacao_nao_e_gate_proprio(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo7 = etapa2.split("\n7. Grave `fase: aguardando-contrato`")[1].split("\n\n")[0]
        self.assertIn(
            "Depois apresente o gate `contrato` pela operação `perguntar` "
            "(a autorização não é gate próprio).", passo7)

    def test_retomada_reapresenta_o_gate_com_o_mesmo_texto(self):
        retomada = SKILL.split("## Retomada e respostas")[1].strip().split("\n\n")[0]
        self.assertIn(
            "Fase `aguardando-*` retomada sem resposta nova: reapresente o gate pela operação "
            "`perguntar` com o mesmo texto de antes (no `contrato`, inclusive o aviso de "
            "autorização), sem tratá-lo como aprovação.", retomada)

    def test_passo_7_diz_no_gate_que_aprovar_autoriza_a_execucao(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo7 = etapa2.split("\n7. Grave `fase: aguardando-contrato`")[1].split("\n\n")[0]
        self.assertIn(
            "Com `autorizacao_execucao: contrato` no perfil e sem `aprovação execucao` em "
            "`## Decisões`, diga no gate que aprovar o contrato também autoriza, só nesta "
            "execução, build, testes e commits locais na worktree, apesar da regra do "
            "`AGENTS.md` do projeto.", passo7)
        self.assertLess(passo7.index("diga no gate"), passo7.index("Depois apresente o gate `contrato`"))

    def test_resposta_aprovo_registra_a_autorizacao_com_a_mesma_resposta(self):
        linha = next(l for l in SKILL.splitlines() if l.startswith("| `aguardando-contrato` | \"aprovo\" |"))
        self.assertIn(
            "registre `aprovação`; com `autorizacao_execucao: contrato` e sem `aprovação execucao`, "
            "registre também `aprovação execucao` com a mesma resposta; etapa 3", linha)

    def test_sem_autorizacao_nao_pede_workers(self):
        etapa3 = SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]
        abertura = etapa3.split("\n1. Grave `fase: worktree`")[0]
        self.assertIn(
            "Com `autorizacao_execucao: contrato`, sem `aprovação execucao` em `## Decisões` não "
            "crie worktree nem peça nada ao Programador, ao QA ou ao Revisor: volte ao gate "
            "`contrato`.", abertura)
        self.assertNotRegex(abertura, r"\b(passo|etapa) \d")

    def test_pedido_de_programador_e_qa_leva_a_autorizacao(self):
        # a autorização literal vem do pedido.py (AUTORIZACAO) e entra no bloco condicional dos dois modelos
        self.assertIn(self.FRASE_WORKER.split("; ")[0], PEDIDO_PY)
        for modelo in ("programador", "qa"):
            self.assertIn("{{#autorizacao}}{{autorizacao}}{{/autorizacao}}", PEDIDOS[modelo])
        self.assertIn('get("autorizacao_execucao") == "contrato"', MONTAGEM_PY)

    def test_pedido_ao_qa_leva_a_frase_sem_commit(self):
        self.assertIn(self.FRASE_QA.split("; ")[0], PEDIDO_PY)
        self.assertNotIn("commits", self.FRASE_QA)

    def test_pedido_ao_revisor_leva_a_autorizacao_quando_o_perfil_exige(self):
        passo3 = MODES["revisao"].split("3. Monte o pedido")[1].split("4. Aceite")[0]
        self.assertIn("com `autorizacao_execucao: contrato` no perfil da execução, literalmente:", passo3)
        self.assertIn(f'"{self.FRASE_REVISOR}"', passo3)
        self.assertNotIn(self.FRASE_WORKER, passo3)
        self.assertNotIn("A autorização não muda o papel", passo3)
        self.assertIn("Você só lê: não edita, não faz commit e não executa build nem testes.", passo3)
        # R3 do PROJ-202: o `pedido.py montar` tira os literais do modelo `pedidos/revisor.md`
        self.assertIn("{{#autorizacao_revisor}}" + self.FRASE_REVISOR + "{{/autorizacao_revisor}}", PEDIDOS["revisor"])

    def test_correcao_e_execucao_nova_e_pede_a_propria_autorizacao(self):
        passo2 = MODES["correcao"].split("Apresente o gate de contrato da skill")[1].split("3. **Worktree.**")[0]
        self.assertIn(
            "A correção é execução nova: com `autorizacao_execucao: contrato`, o gate pede a "
            "autorização de execução desta correção, e a `aprovação execucao` da origem não "
            "vale aqui.", passo2)


class FireAdaptersGradleF4Test(unittest.TestCase):
    def test_adapters_com_allowlist_citam_o_executavel_dos_comandos_do_perfil(self):
        for host in ("claude-code",):
            with self.subTest(host=host):
                preconfiguracao = next(l for l in ADAPTER_FILES[host].splitlines()
                                       if l.startswith("Pré-configuração:"))
                self.assertIn(
                    "executável dos comandos `teste_alvo` e `gate_canônico` do perfil "
                    "(por exemplo `./gradlew`)", preconfiguracao)


class FirePreparoF4Test(unittest.TestCase):
    PREPARO = (
        "Com `preparo_worktree` diferente de `-`, o `etapa.py worktree` o roda a partir da "
        "worktree com `{WORKTREE}` trocado por ela e registra a nota `- <ISO> preparo: "
        "<código>` em `run.md`; `preparo:` diferente de 0 (saída 1) pausa antes dos recursos e "
        "do Programador, com o comando e a linha `erro:` em `próxima ação`. A worktree já está "
        "no manifesto e o teardown a remove; arquivo que o preparo cria precisa ser ignorado "
        "pelo git do projeto, senão a worktree fica suja.")
    QUALIFICACAO = (
        "Se a plataforma do projeto estiver `em qualificação` em `plataformas/README.md`, a "
        "mesma evidência a promove a `suportado` na mesma alteração da matriz.")

    @staticmethod
    def _etapa3():
        return SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]

    def test_plataforma_separa_comandos_do_perfil_de_recursos_da_plataforma(self):
        plataforma = SKILL.split("## Plataforma")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "Os comandos de build e teste vêm do perfil (`teste_alvo`, `gate_canônico`); o "
            "preflight, os recursos que a plataforma cria por execução e o teardown deles vêm de "
            "`<skill>/plataformas/<plataforma>.md`", plataforma)
        self.assertNotIn("Build, teste, os recursos que a plataforma cria", SKILL)

    def test_etapa_3_tem_o_passo_de_preparo(self):
        passo = next(l for l in self._etapa3().splitlines() if l.startswith("5. "))
        self.assertIn("`preparo_worktree`", passo)
        self.assertIn(self.PREPARO, passo)

    def test_worktree_ja_registrada_refaz_o_preparo_que_nao_terminou_em_0(self):
        passo = self._etapa3().split("\n2. ")[1].split("\n3. ")[0]
        self.assertEqual(
            passo,
            "Se a worktree já estiver registrada, confirme que a identidade (o `identidade:` do "
            "`abrir` ou a recalculada na retomada) é igual a `ambiente` e rode o `etapa.py worktree <run_dir>` do passo 4: ele confere manifesto "
            "e branch, não recria recursos, cria `<insumos>` se falta e refaz o preparo do passo "
            "5 quando a nota `preparo:` mais recente falta ou tem código diferente de 0. Recurso "
            "da plataforma ainda `-` no manifesto volta ao passo 6; com `acesso_worker_garantido: "
            "não` e `<run_dir>/sonda.md` ausente ou com linha `falhou`, volte ao passo 7. Senão, "
            "grave `fase: build` e avance a rodada.")

    def test_correcao_roda_o_etapa_worktree_depois_de_gravar_o_manifesto(self):
        self.assertIn(
            "grave branch e worktree em `run.md` e no manifesto e rode "
            "`python3 <skill>/scripts/etapa.py worktree <run_dir>`", MODES["correcao"])

    def test_preparo_vem_entre_a_worktree_e_os_recursos(self):
        etapa3 = self._etapa3()
        worktree = etapa3.index("4. Crie a worktree")
        preparo = etapa3.index(self.PREPARO)
        recursos = etapa3.index("Crie os recursos de `## Recursos` da plataforma")
        self.assertLess(worktree, preparo)
        self.assertLess(preparo, recursos)

    def test_passos_da_etapa_3_seguem_numerados_em_sequencia(self):
        numeros = [int(m.group(1)) for m in re.finditer(r"^(\d+)\. ", self._etapa3(), re.M)]
        self.assertEqual(numeros, list(range(1, 9)))
        etapa3 = self._etapa3()
        self.assertIn("\n6. Crie os recursos de `## Recursos` da plataforma", etapa3)
        self.assertIn("\n7. Se `acesso_worker_garantido: não`", etapa3)
        self.assertIn("\n8. Grave `fase: build`, `rodada: 01`.", etapa3)

    def test_qualificacao_de_projeto_promove_a_plataforma_junto(self):
        secao = QUALIFICACAO.split("## Qualificação de projeto")[1]
        self.assertIn(self.QUALIFICACAO, secao)

    def test_readme_de_projetos_diz_que_a_plataforma_sobe_junto(self):
        readme = (ROOT / "skills/fire/projetos/README.md").read_text()
        matriz = readme.split("## Matriz de projetos")[1].split("## Notas")[0]
        self.assertIn(
            "Plataforma `em qualificação` em `plataformas/README.md` sobe a `suportado` junto com "
            "o projeto: a mesma evidência e a mesma alteração da matriz.", matriz)


class FireRetomadaF5Test(unittest.TestCase):
    @staticmethod
    def _passo2():
        etapa = SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]
        return next(l for l in etapa.splitlines() if l.startswith("2. "))

    def test_passo_2_volta_aos_recursos_e_a_sonda(self):
        self.assertIn(
            "Recurso da plataforma ainda `-` no manifesto volta ao passo 6; com "
            "`acesso_worker_garantido: não` e `<run_dir>/sonda.md` ausente ou com linha `falhou`, "
            "volte ao passo 7. Senão, grave `fase: build`", self._passo2())

    def test_placeholder_de_shell_nao_conta_como_placeholder_sem_troca(self):
        self.assertIn('PLACEHOLDER = re.compile(r"(?<!\\$)\\{[A-Z]', PEDIDO_PY)  # `${...}` de shell não conta
        self.assertIn("placeholder sem troca", SKILL)

class FireAutodriveDecisoesTest(unittest.TestCase):
    """Formato das decisões com autor `(piloto)`, ref `final`, e a regra M21 do auditor."""
    PILOTO = '- 2026-11-13T14:02:10Z aprovação contract-r2 (piloto): "ok"\n'
    HUMANO = '- 2026-11-13T14:00:00Z aprovação execucao: "aprovo"\n'
    FINAL = '- 2026-11-13T15:00:00Z aprovação final: "enviar"\n'

    @staticmethod
    def _m21(decisoes, autodrive=None):
        cabecalho = "# Fire\n- ticket: PROJ-90021\n" + (f"- autodrive: {autodrive}\n" if autodrive else "")
        return [f.message for f in audit._audit_autodrive(f"{cabecalho}\n## Decisões\n{decisoes}")
                if f.id == "M21"]

    def test_decisao_do_piloto(self):
        decisao = ff.decisions(self.PILOTO)[0]
        self.assertEqual((decisao.kind, decisao.ref, decisao.autor, decisao.reply),
                         ("aprovação", "contract-r2", "piloto", "ok"))

    def test_decisao_final(self):
        decisao = ff.decisions(self.FINAL)[0]
        self.assertEqual((decisao.ref, decisao.autor, decisao.reply), ("final", "", "enviar"))

    def test_decisao_humana_nao_tem_autor(self):
        self.assertEqual([d.autor for d in ff.decisions(self.HUMANO + self.PILOTO)], ["", "piloto"])

    def test_ajuste_final_e_aceito_e_a_marca_so_vale_depois_do_ref(self):
        self.assertEqual([(d.kind, d.ref) for d in ff.decisions('- 2026-11-13T15:00:00Z ajuste final: "mais um"\n')],
                         [("ajuste", "final")])
        self.assertEqual(ff.decisions('- 2026-11-13T14:09:00Z aprovação (piloto) contract-r2: "ok"\n'), [])

    def test_marca_do_gate_com_e_sem_piloto_e_linha_sem_marca(self):
        texto = ('- 2026-11-13T14:00:00Z aprovação contract-r1 [contrato]: "aprovo"\n'
                 '- 2026-11-13T14:10:00Z limite contract-r1 [limite] (piloto): "aumentar para 10"\n'
                 '- 2026-11-13T14:20:00Z aprovação contract-r2: "ok"\n'
                 '- 2026-11-13T14:30:00Z ajuste review-01 (piloto): "corrigir F1"\n')
        self.assertEqual([(d.ref, d.gate, d.autor, d.reply) for d in ff.decisions(texto)],
                         [("contract-r1", "contrato", "", "aprovo"),
                          ("contract-r1", "limite", "piloto", "aumentar para 10"),
                          ("contract-r2", "", "", "ok"),
                          ("review-01", "", "piloto", "corrigir F1")])

    def test_marca_de_gate_desconhecido_nao_e_decisao(self):
        self.assertEqual(ff.decisions('- 2026-11-13T14:00:00Z aprovação contract-r1 [outro]: "ok"\n'), [])

    def test_skill_documenta_a_marca_do_gate(self):
        convencao = SKILL.split("Cada decisão humana vira uma linha em `## Decisões` de `run.md`")[1].split("\n")[0]
        self.assertIn('<ref> [<gate>]: "<resposta em uma linha>"', convencao)
        self.assertIn('<ref> [<gate>] (piloto): "<resposta>"', convencao)

    def test_autodrive_e_campo_opcional_do_run(self):
        self.assertEqual(ff.RUN_OPTIONAL_FIELDS, ("autodrive",))
        self.assertNotIn("autodrive", ff.RUN_FIELDS)
        self.assertEqual(ff.fields("- autodrive: sim\n", ff.RUN_OPTIONAL_FIELDS), {"autodrive": "sim"})

    def test_golden_preserva_campo_opcional_sem_cria_lo(self):
        from harness import golden
        with tempfile.TemporaryDirectory() as tmp:
            for extra, esperado in (("- autodrive: sim\n", 1), ("", 0)):
                pasta = Path(tmp) / str(esperado)
                pasta.mkdir()
                (pasta / "run.md").write_text(f"# Fire PROJ-1\n- fase: coleta\n{extra}\n## Decisões\n")
                golden.Run(pasta, "PROJ-1").save(fase="contrato")
                texto = (pasta / "run.md").read_text()
                self.assertEqual(texto.count("- autodrive: sim\n"), esperado)
                self.assertIn("- fase: contrato\n", texto)

    def test_m21_piloto_sem_autodrive(self):
        self.assertEqual(len(self._m21(self.PILOTO)), 1)
        self.assertEqual(len(self._m21(self.PILOTO, autodrive="nao")), 1)

    def test_m21_final_com_piloto(self):
        achados = self._m21('- 2026-11-13T15:00:00Z aprovação final (piloto): "enviar"\n', autodrive="sim")
        self.assertEqual(len(achados), 1)
        self.assertIn("final", achados[0])

    def test_m21_autodrive_linha_sem_autor(self):
        achados = self._m21(self.HUMANO + '- 2026-11-13T14:09:00Z aprovação contract-r1: "ok"\n', autodrive="sim")
        self.assertEqual(len(achados), 1)
        self.assertIn("contract-r1", achados[0])

    def test_m21_autodrive_valido(self):
        decisoes = self.HUMANO + '- 2026-11-13T14:09:00Z aprovação contract-r1 (piloto): "ok"\n' + self.FINAL
        self.assertEqual(self._m21(decisoes, autodrive="sim"), [])

    def test_m21_run_normal_nao_acusa(self):
        self.assertEqual(self._m21(self.HUMANO + '- 2026-11-13T14:09:00Z aprovação contract-r1: "aprovo"\n'
                                   + self.FINAL), [])


class FireAutodrivePilotoTest(unittest.TestCase):
    """Formato de `piloto.md` e `piloto-NN.md` e a regra M22 do auditor."""
    DIARIO = ("# Piloto PROJ-90021 20261113T140000Z\n"
              "| ISO | etapa | evento | decisão | detalhe | ref |\n"
              "|---|---|---|---|---|---|\n"
              "| 2026-11-13T14:00:00Z | coleta | inicio-etapa | - | - | - |\n"
              "| 2026-11-13T14:02:10Z | contrato | gate | Ajustar | 2 menor: C1 borda, C2 ontologia | piloto-01.md |\n")
    PILOTO = '- 2026-11-13T14:02:10Z aprovação contract-r2 (piloto): "ok"\n'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = Path(self.tmp.name)

    def _m22(self, diario=None, decisoes=PILOTO, arquivos=("piloto-01.md",), autodrive="sim"):
        if diario is not None:
            (self.run_dir / "piloto.md").write_text(diario)
        for nome in arquivos:
            (self.run_dir / nome).write_text("- gate: contrato\n")
        cabecalho = "# Fire\n- ticket: PROJ-90021\n" + (f"- autodrive: {autodrive}\n" if autodrive else "")
        text = f"{cabecalho}\n## Decisões\n{decisoes}"
        return [f.message for f in audit._audit_piloto(self.run_dir, text) if f.id == "M22"]

    def test_piloto_rows(self):
        linhas = ff.piloto_rows(self.DIARIO)
        self.assertEqual(len(linhas), 2)
        self.assertEqual(linhas[1], ff.PilotoRow("2026-11-13T14:02:10Z", "contrato", "gate", "Ajustar",
                                                 "2 menor: C1 borda, C2 ontologia", "piloto-01.md"))
        self.assertEqual((linhas[1].etapa, linhas[1].ref), ("contrato", "piloto-01.md"))

    def test_piloto_vocabularios(self):
        self.assertEqual(ff.ETAPAS, ("coleta", "contrato", "worktree", "build", "qa", "revisao", "final"))
        self.assertEqual(ff.EVENTOS, ("inicio-etapa", "gate", "relatorio", "falha", "pausa", "fim"))
        self.assertEqual(ff.PILOTO_RESP_FIELDS, ("execução", "gate", "opção", "resposta", "justificativa"))

    def test_m22_sem_piloto_md(self):
        achados = self._m22()
        self.assertEqual(len(achados), 1)
        self.assertIn("piloto.md", achados[0])

    def test_m22_etapa_invalida(self):
        achados = self._m22(self.DIARIO.replace("| coleta |", "| deploy |"))
        self.assertEqual(len(achados), 1)
        self.assertIn("deploy", achados[0])

    def test_m22_evento_invalido(self):
        achados = self._m22(self.DIARIO.replace("| inicio-etapa |", "| retomada |"))
        self.assertEqual(len(achados), 1)
        self.assertIn("retomada", achados[0])

    def test_m22_ref_inexistente(self):
        achados = self._m22(self.DIARIO, arquivos=())
        self.assertEqual(len(achados), 1)
        self.assertIn("piloto-01.md", achados[0])

    def test_m22_decisao_sem_gate(self):
        decisoes = self.PILOTO + self.PILOTO.replace("r2", "r3").replace("14:02:10", "14:09:00")
        achados = self._m22(self.DIARIO, decisoes=decisoes)
        self.assertEqual(len(achados), 1)
        self.assertIn("(piloto)", achados[0])

    def test_m22_decisao_com_iso_diferente_do_gate(self):
        achados = self._m22(self.DIARIO, decisoes=self.PILOTO.replace("14:02:10", "14:02:11"))
        self.assertEqual(len(achados), 1)
        self.assertIn("14:02:11", achados[0])

    def test_m22_valido(self):
        self.assertEqual(self._m22(self.DIARIO), [])

    def test_m22_linha_com_sete_colunas(self):
        achados = self._m22(self.DIARIO.replace("C1 borda, C2", "C1 | borda, C2"))
        self.assertTrue(any("malformada" in a for a in achados), achados)

    def test_m22_sem_titulo(self):
        achados = self._m22(self.DIARIO.split("\n", 1)[1])
        self.assertTrue(any("título" in a for a in achados), achados)

    def test_m22_ref_vazio_vira_linha(self):
        diario = self.DIARIO + "|t|contrato|gate|Ajustar|x||\n"
        self.assertEqual(ff.piloto_rows(diario)[-1].ref, "")
        achados = self._m22(diario)
        self.assertTrue(any("''" in a for a in achados), achados)

    def test_m22_linha_traco_acusada(self):
        achados = self._m22(self.DIARIO + "| - | - | - | - | - | - |\n")
        self.assertTrue(any("'-'" in a for a in achados), achados)

    def test_m22_gate_ref_nao_piloto_nn(self):
        achados = self._m22(self.DIARIO.replace("piloto-01.md", "piloto.md"))
        self.assertTrue(any("piloto.md" in a and "ref" in a for a in achados), achados)

    def test_m22_so_vale_com_autodrive(self):
        self.assertEqual(self._m22(autodrive=None), [])
        self.assertEqual(self._m22(autodrive="nao"), [])


class AutodriveContractTest(unittest.TestCase):
    """Guards do modo `Fire autodrive`: o texto de `modos/autodrive.md` e os pontos de `SKILL.md` que o ativam."""
    assertPattern = FireProcessContractTest.assertPattern

    MARCA_AJUSTE = "ajuste em curso"

    def test_ajuste_no_autodrive_vai_ao_humano_e_conclui_sem_revisao(self):
        text = MODES["ajuste"].split("## Autodrive")[1]
        self.assertIn(self.MARCA_AJUSTE, text)
        self.assertIn("nenhum Piloto é recrutado", text)
        for gate in ("`contrato`", "`limite`", "`decisao`", "`review-NN`"):
            with self.subTest(gate=gate):
                self.assertIn(gate, text)
        self.assertIn("sem o desvio para `revisao` e sem o gate `final`", text)

    def test_retomada_autodrive_e_revisao_respeitam_o_ajuste(self):
        self.assertIn("`modos/ajuste.md`", MODES["autodrive"].split("## Retomada")[1])
        self.assertIn("Com ajuste em curso (`modos/ajuste.md`), vale a revisão do Fire normal", MODES["revisao"])
        linha = [l for l in SKILL.split("\n") if l.startswith("Com `autodrive: sim`, leia `modos/autodrive.md` (Retomada)")][0]
        self.assertIn("salvo com ajuste em curso", linha)

    def test_skill_e_autodrive_citam_a_excecao_do_ajuste(self):
        etapa6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("1. Com `PASS`")[0]
        self.assertIn("`modos/ajuste.md`", etapa6)
        piloto = SKILL.split("Com `autodrive: sim`, o Piloto responde os gates")[1].split("\n")[0]
        self.assertIn("`modos/ajuste.md`", piloto)
        abertura = MODES["autodrive"].split("\n\n")[1]
        self.assertIn(self.MARCA_AJUSTE, abertura)
        self.assertIn("`modos/ajuste.md`", abertura)
    SECOES = ("Ativação", "Piloto", "Crítica do contrato", "Contrato sensível", "Política por gate", "Tetos", "Diário", "Gate final",
              "Retomada")
    GATES = ("contrato", "review-NN", "limite", "decisao", "planejador", "colisao", "sonda")

    def modo(self):
        return MODES.get("autodrive", "")

    def secao(self, titulo, texto=None):
        texto = self.modo() if texto is None else texto
        achado = re.search(rf"^## {re.escape(titulo)}\n(.*?)(?=^## |\Z)", texto, re.S | re.M)
        self.assertIsNotNone(achado, f"seção ausente: ## {titulo}")
        return achado.group(1)

    def bloco(self, secao):
        achado = re.search(r"```(?:markdown|text)?\n(.*?)```", secao, re.S)
        self.assertIsNotNone(achado, "bloco de exemplo ausente")
        return achado.group(1)

    def test_skill_ativa_o_modo(self):
        self.assertPattern(SKILL, r"modos/autodrive\.md")
        self.assertPattern(SKILL, r"Fire autodrive para PROJ-n")
        self.assertPattern(self.secao("Ativação", SKILL), r"/fire autodrive PROJ-n.{0,300}modos/autodrive\.md")

    def test_skill_catalogo_tem_o_gate_final(self):
        self.assertPattern(SKILL, r"\n\| `final` \|[^\n]*Enviar para review[^\n]*Corrigir")

    def test_skill_convencoes_papel_etapa6_e_modelos(self):
        convencoes = self.secao("Convenções", SKILL)
        self.assertPattern(convencoes, r"`autodrive: sim`[^\n]*(opcional|ausente)")
        self.assertPattern(convencoes, r"\(piloto\)")
        self.assertPattern(convencoes, r"`final`")
        self.assertPattern(self.secao("Papéis e transporte", SKILL), r"\n\| Piloto \|[^\n]*`piloto-NN\.md`")
        self.assertPattern(SKILL, r"`papel:` é exatamente[^\n]*`Piloto`")
        etapa6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertPattern(etapa6, r"`autodrive: sim`.{0,400}`fase: revisao`")
        self.assertPattern(self.secao("Modelos", SKILL), r"`autodrive: sim`[^\n]*opcional")

    def test_modo_tem_as_secoes_na_ordem(self):
        titulos = re.findall(r"^## (.+)$", self.modo(), re.M)
        self.assertEqual(titulos, list(self.SECOES))

    def test_critica_roda_em_todo_contrato_do_autodrive(self):
        passo5 = SKILL.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("com `autodrive: sim` ela roda também sem gatilho (`modos/autodrive.md`, \"Crítica do contrato\")",
                      passo5)
        self.assertIn("Sem gatilho e sem `autodrive: sim`, registre em `## Notas` a linha "
                      "`- <ISO> crítica contract-rN: dispensada (sem gatilho)`", passo5)
        critica = self.secao("Crítica do contrato")
        self.assertIn("roda a crítica em todo contrato, também com `gatilho de design: nenhum`", critica)
        self.assertIn("a nota `dispensada (sem gatilho)` deixa de ser gravada", critica)
        self.assertIn("Fora do auto drive nada muda.", critica)
        self.assertIn("grave em `## Notas`, antes de recrutar o Crítico, a linha literal "
                      "`- <ISO> crítica contract-rN: sem gatilho (autodrive)`", critica)
        self.assertIn("`## Design` igual a `-` não muda o pedido nem o modelo de `contract-rN-critica.md`", critica)
        self.assertIn("ou com relatório de crítica válido no disco, não é criticado de novo: "
                      "a regra vale só para contrato sem essa nota e sem esse relatório", critica)

    def test_critica_sempre_ligada_mantem_dispensada_so_em_run_retomado(self):
        self.assertIn("sem crítica (não executada, ou dispensada, só em run retomado)",
                      self.secao("Política por gate"))
        self.assertIn("contrato com nota `crítica contract-rN:` de `dispensada`, de `não executada` ou de resultado, "
                      "ou com relatório de crítica válido no disco, não é criticado de novo; sem nota e sem relatório, "
                      "a crítica roda mesmo sem gatilho", self.secao("Retomada"))

    def test_piloto_sonnet_high_contexto_isolado_e_nunca_encerra(self):
        piloto = self.secao("Piloto")
        for termo in ("sonnet", "high", "contexto isolado"):
            with self.subTest(termo=termo):
                self.assertIn(termo, piloto)
        self.assertPattern(piloto, r"novo a cada gate")
        self.assertPattern(piloto, r"nunca encerra")

    def test_politica_tem_os_sete_gates_e_nunca_encerra(self):
        politica = self.secao("Política por gate")
        for gate in self.GATES:
            with self.subTest(gate=gate):
                self.assertPattern(politica, rf"\n\| `{gate}` \|")
        self.assertPattern(politica, r"zero achados")
        self.assertPattern(politica, r"`menor`")
        # R1: o Piloto nunca encerra; só a seção do gate final humano lista Encerrar.
        self.assertNotIn("Encerrar", politica)
        self.assertPattern(self.secao("Gate final"), r"Encerrar")
        # R31: ninguém libera o nome no auto drive (o Piloto só lê, o Orquestrador não apaga branch);
        # Liberar reabriria o gate sem fim, então toda colisão é mecânica e vai ao final como falha.
        self.assertPattern(politica, r"\| `colisao` \| Não vai ao Piloto[^\n]*caso mecânico[^\n]*colisão de nome")
        self.assertNotIn("Liberar o nome e retomar", politica)
        self.assertNotIn("próximo nome livre", politica)
        self.assertPattern(self.secao("Piloto"), r"Os casos mecânicos[^\n]*toda colisão")

    def test_confianca_e_mecanico_sem_piloto(self):
        # PROJ-303/20261113T203814Z: o Piloto roda no run_dir e abriria o mesmo diálogo de confiança.
        self.assertNotIn("| `confianca` |", self.secao("Política por gate"))
        self.assertPattern(self.modo(), r"`confianca` é mecânico e nunca vai ao Piloto[^\n]*`run_dir` ou à worktree[^\n]*Não confiar[^\n]*pause como o adapter[^\n]*`próxima ação: confiar em <pasta> ou encerrar`")
        # M6: os adapters pausam em "Não confiar"; o auto drive mandava ao final como falha.
        self.assertNotRegex(self.modo(), r"`confianca` é mecânico[^\n]*`final` como falha")
        self.assertPattern(SKILL, r"Orquestrador trata o `confianca`, a `colisao`, a `sonda` e o `planejador` pela regra mecânica")
        self.assertNotIn("`planejador`, `colisao`, `sonda`", SKILL)
        self.assertNotIn("`colisao`, `confianca`, `sonda`", SKILL)

    def test_pedido_ao_piloto_leva_o_relatorio_aceito(self):
        # Com o `-retry` ou o `-reask` aceito, o nome-base é o arquivo inválido: o Piloto decidiria sobre ele.
        pedido = re.search(r"os caminhos absolutos de `run\.md`[^\n]*", self.secao("Piloto")).group(0)
        self.assertIn("relatórios aceitos", pedido)
        for nome in ("contract-rN-critica-retry.md", "round-NN-build-retry.md", "round-NN-qa-reask.md", "review-NN-retry.md"):
            with self.subTest(nome=nome):
                self.assertIn(f"`{nome}`", pedido)
        self.assertPattern(pedido, r"nunca o do nome-base inválido")

    def test_pedido_ao_piloto_leva_contexto_proporcional_ao_gate(self):
        # Um Piloto novo por gate: mandar todos os relatórios e a política inteira só convida leituras inúteis.
        piloto = self.secao("Piloto")
        pedido = re.search(r"os caminhos absolutos de `run\.md`[^\n]*", piloto).group(0)
        for trecho in ("no `contrato`, `ticket.md` e a crítica", "no `review-NN`, o `review-NN.md`",
                       "no `limite`, o `round-NN-qa.md` das duas últimas rodadas", "no `decisao`, o relatório que parou a rodada"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, pedido)
        self.assertNotIn("`piloto.md`", pedido)
        self.assertPattern(piloto, r"literais, o parágrafo de abertura de `## Política por gate`, a linha do gate aberto e os itens de `## Tetos` que o afetam")
        self.assertNotIn("as seções `## Política por gate` e `## Tetos` literais", piloto)

    def test_piloto_nao_tem_encerrar_e_tem_falha(self):
        piloto = self.secao("Piloto")
        catalogo = re.search(r"o gate aberto, com o catálogo[^\n]*", piloto).group(0)
        self.assertPattern(catalogo, r"sem `Encerrar` e com o rótulo reservado `Falha`")
        self.assertPattern(catalogo, r"`Corrigir uma seleção`[^\n]*`Aprovar sem correções`[^\n]*`Falha`")
        self.assertNotIn("Corrigir todos os bloqueantes", catalogo)
        self.assertPattern(piloto, r"`opção` é um rótulo do catálogo enviado ou `Falha`, nunca `Encerrar`")
        self.assertPattern(piloto, r"`Falha` é o rótulo reservado[^\n]*todo gate[^\n]*não gera linha em `## Decisões`[^\n]*`final \| falha`")
        self.assertPattern(piloto, r"literalmente: \"[^\n]*nunca encerra a execução[^\n]*`Falha`")

    def test_achado_que_so_reescreve_historico_fica_pendente(self):
        # PROJ-303/20261113T203814Z: F1 (mensagem de commit) só se corrige reescrevendo histórico, o que o Fire proíbe.
        piloto = self.secao("Piloto")
        self.assertPattern(piloto, r"`Ação` é `corrigir`, `recusar` ou `pendente`")
        self.assertPattern(piloto, r"ação válida \(`corrigir`, `recusar` ou `pendente`\)")
        review = re.search(r"\| `review-NN` \|[^\n]*", self.secao("Política por gate")).group(0)
        self.assertPattern(review, r"só reescreve histórico[^\n]*`pendente`[^\n]*`reescreve histórico`[^\n]*fora da lista `corrigir`")
        self.assertPattern(review, r"`Aprovar sem correções` quando não há achado a corrigir")
        final = self.secao("Gate final")
        self.assertPattern(final, r"pendentes de histórico à parte[^\n]*`reescreve histórico`")
        self.assertPattern(final, r"Enviar para review \(recomendada se[^\n]*únicos pendentes são de histórico ou `menor` adiados[^\n]*com outro pendente[^\n]*teto de 3 revisões, Corrigir\)")
        auto = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        # A política fica só no modo: `revisao.md` aponta para ela, sem repetir as exceções.
        self.assertPattern(auto, r"A política, a ação `pendente`, o rótulo `Falha` e a validação ficam só em `modos/autodrive\.md`")
        self.assertPattern(auto, r"`pendente` fica fora da lista `corrigir` e segue ao gate `final`")
        self.assertNotIn("reescreve histórico", auto)

    def test_pendente_de_historico_vale_so_para_menor(self):
        # Decisão do humano (pós-t72): o bloqueante de histórico é Falha, não pendente.
        review = re.search(r"\| `review-NN` \|[^\n]*", self.secao("Política por gate")).group(0)
        self.assertPattern(review, r"achado `menor` cuja correção só reescreve histórico[^\n]*`pendente`")
        self.assertPattern(review, r"`pendente` vale só para `menor`[^\n]*`bloqueante`[^\n]*`Falha`[^\n]*gate `final` como falha")
        self.assertPattern(self.secao("Piloto"), r"`pendente` em achado `bloqueante` é resposta inválida")

    def test_teto_de_revisoes_ignora_a_classificacao_de_historico(self):
        teto = re.search(r"- No máximo 3 revisões de código[^\n]*", self.secao("Tetos")).group(0)
        self.assertPattern(teto, r"classificação de histórico não se aplica[^\n]*`menor` pendente comum[^\n]*`bloqueante`[^\n]*falha")
        auto = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"não apresente o gate ao Piloto: siga os Tetos de `modos/autodrive\.md`")
        self.assertNotIn("pendente comum", auto)

    def test_falha_do_critico_no_autodrive_e_mecanica(self):
        # M3: o `decisao` (Orientar, Rever o contrato) não serve na fase de contrato.
        self.assertPattern(
            self.secao("Piloto"),
            r"Os casos mecânicos[^\n]*crítica que continua inválida depois do único novo pedido, ou `FIRE-BLOCKED` do Crítico",
        )

    def test_casos_mecanicos_vao_direto_ao_final(self):
        piloto = self.secao("Piloto")
        self.assertPattern(piloto, r"casos mecânicos[^\n]*direto ao gate `final`[^\n]*sem perguntar ao Piloto[^\n]*`planejador`[^\n]*`limite`[^\n]*`bloqueante`")
        politica = self.secao("Política por gate")
        self.assertPattern(politica, r"\| `planejador` \| Não vai ao Piloto[^\n]*Pedir de novo do Orquestrador[^\n]*segundo gate `planejador`[^\n]*caso mecânico")
        # Resposta fixa: recrutar um Piloto para Pedir de novo só repetiria a regra.
        self.assertPattern(piloto, r"O gate `planejador` é mecânico e nunca vai ao Piloto[^\n]*nota `- <ISO> planejador: pedido de novo \(mecânico\)`")
        self.assertNotIn("`decisao`, `planejador` e `review-NN` no lugar", SKILL)
        self.assertPattern(politica, r"\| `limite` \|[^\n]*segundo gate `limite` não vai ao Piloto")

    def test_limite_nao_tem_o_ramo_do_sintoma_repetido(self):
        politica = self.secao("Política por gate")
        self.assertNotIn("Se o sintoma se repete", politica)
        self.assertPattern(politica, r"\| `limite` \|[^\n]*sintoma repetido não chega a este gate[^\n]*gate `final`")

    def test_limite_conta_pass_e_rodada_de_correcao_como_avanco(self):
        politica = self.secao("Política por gate")
        self.assertPattern(politica, r"\| `limite` \|[^\n]*avançou[^\n]*`PASS`[^\n]*`ajuste review-NN`[^\n]*`ajuste final`[^\n]*sem avanço, Falha")

    def test_menor_do_teto_de_contrato_e_pendente_com_motivo_teto(self):
        tetos = self.secao("Tetos")
        self.assertPattern(tetos, r"`pendente` com o motivo `teto`[^\n]*só o motivo `reescreve histórico` torna um pendente \"de histórico\"")
        self.assertPattern(self.secao("Gate final"), r"com outro pendente, inclusive o `menor` do teto de contrato ou do teto de 3 revisões, Corrigir")

    def test_contrato_so_pede_ajustar_para_menor_que_muda_o_que_o_qa_mede(self):
        # R4 (PROJ-202): 8 das 14 revisões de contrato vieram de Ajustar em crítica só de `menor`. O Tipo já vem do
        # Crítico (`contract-rN-critica.md`); só `ontologia` é redação. `contradição` segue pedindo Ajustar: o C1 da
        # crítica r5 (teto 0,8×maximumDetentValue contra o teste 0,8×janela ±2 pt) é `contradição` e antecipou o FAIL do QA r01.
        linha = re.search(r"^\| `contrato` \|[^\n]*", self.secao("Política por gate"), re.M).group(0)
        self.assertPattern(linha, r"\*\*zero achados a ajustar\*\*")
        self.assertPattern(linha, r"Todo `bloqueante` e todo `menor` de tipo `premissa`, `contradição`, `borda` ou `inverificável` vira Ajustar")
        self.assertPattern(linha, r"`menor` de tipo `ontologia`[^|]*`pendente` com o motivo `documental`[^|]*sem nova crítica")
        self.assertNotRegex(linha, r"Qualquer achado, `bloqueante` ou `menor`, vira Ajustar")

    def test_premissa_so_de_redacao_com_pass_vira_errata_sem_rodada(self):
        # R6 (PROJ-202): o QA r02 deu PASS 19/19 com a premissa "fundo nil ou .clear" desmentida (alpha 0); o gate
        # `decisao` só tinha Orientar e Rever o contrato, e o run foi ao `final` como falha, abrindo r9 a r11 e a rodada 03.
        decisao = re.search(r"^\| `decisao` \|[^\n]*", SKILL, re.M).group(0)
        self.assertPattern(decisao, r"Rever o contrato; Registrar errata \(só com `PASS` formal e sem gate canônico vermelho\); Encerrar")
        self.assertPattern(decisao, r"premissa só de redação com `PASS` formal: Registrar errata")
        self.assertPattern(SKILL, r"Ajustar, Orientar, Registrar errata, Pedir de novo e Liberar → `ajuste`")
        passo = re.search(r"^4\. Antes do veredito, rode `python3 <skill>/scripts/final\.py <run_dir> --premissas`[^\n]*", SKILL, re.M).group(0)
        self.assertPattern(passo, r"`resultado: PASS formal`[^\n]*Registrar errata[^\n]*toda premissa da rodada é só de redação")
        self.assertPattern(passo, r"só de redação: corrigi-la muda só o texto do contrato, sem mudar código de produto nem o que o QA mede")
        self.assertPattern(passo, r"`- nota: errata rNN: <trecho desmentido> — <medição> \(<relatório>\)`[^\n]*etapa 6 com o `PASS`, sem nova rodada nem nova revisão de contrato")
        linha = re.search(r"^\| `decisao` \|[^\n]*", self.secao("Política por gate"), re.M).group(0)
        self.assertPattern(linha, r"`PASS` formal da rodada e toda premissa só de redação[^|]*Registrar errata; senão, só Rever o contrato, ou `Falha`")

    def test_menor_de_ontologia_no_teto_de_contrato_leva_documental_e_nao_teto(self):
        teto = re.search(r"- No máximo 3 revisões de contrato[^\n]*", self.secao("Tetos")).group(0)
        self.assertPattern(teto, r"`pendente` com o motivo `teto` em cada `menor`[^\n]*`documental`[^\n]*`ontologia`")

    def test_teto_de_contrato_conta_as_revisoes_do_nucleo_e_vale_acima_de_3(self):
        # R32: a crítica AJUSTAR e o novo pedido abrem contract-rN sem o Piloto; o gate pode abrir em r4.
        teto = re.search(r"- No máximo 3 revisões de contrato[^\n]*", self.secao("Tetos")).group(0)
        self.assertPattern(teto, r"contando também as que o núcleo abre sozinho[^\n]*crítica `AJUSTAR`")
        self.assertPattern(teto, r"terceira revisão ou depois dela[^\n]*o Piloto não responde Ajustar")

    def test_teto_de_contrato_com_lacuna_aberta_e_falha_mecanica(self):
        # R33: lacuna não é achado; no teto, aprovar violaria a política e Ajustar estouraria o teto.
        teto = re.search(r"- No máximo 3 revisões de contrato[^\n]*", self.secao("Tetos")).group(0)
        self.assertPattern(teto, r"apenas `menor` pendente e nenhuma lacuna aberta[^\n]*o Piloto aprova")
        self.assertPattern(teto, r"Com `bloqueante` pendente ou lacuna aberta, o Orquestrador vai direto ao gate `final` como falha")
        self.assertPattern(self.secao("Piloto"), r"Os casos mecânicos[^\n]*teto de contrato com `bloqueante` pendente ou lacuna aberta")

    def test_falha_do_piloto_dispensa_achados(self):
        piloto = self.secao("Piloto")
        self.assertPattern(piloto, r"salvo com `opção: Falha`, que dispensa `## Achados`")

    def test_sem_preset_sonnet_o_orquestrador_pausa_antes_do_piloto(self):
        self.assertPattern(self.secao("Piloto"), r"Sem preset ou perfil `sonnet` no host[^\n]*`fase: pausada`[^\n]*antes de recrutá-lo")

    def test_ativacao_recusa_sem_preset_sonnet_antes_de_criar_o_run(self):
        # I7: a pausa só vinha no primeiro gate, depois do trabalho do Planejador e do Crítico.
        self.assertPattern(
            self.secao("Ativação"),
            r"Sem preset ou perfil `sonnet` para o Piloto no host[^\n]*recusa, sem criar a execução",
        )

    def test_encerrar_no_final_grava_encerrada_mesmo_com_sucesso(self):
        # I8: `concluida` sem push trava o teardown de Fire normal; `encerrada` não exige prova de push.
        final = self.secao("Gate final")
        self.assertIn("| Encerrar | registre `recusa final`; `fase: encerrada`, com sucesso ou falha", final)
        self.assertNotRegex(final, r"\| Encerrar \|[^\n]*`fase: concluida`")

    def test_falha_do_revisor_no_autodrive_vai_ao_final_como_falha(self):
        review = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(review, r"\*\*Falha do Revisor:\*\*[^\n]*`FIRE-BLOCKED`[^\n]*gate `final` como falha")

    def test_gate_final_do_catalogo_alinha_a_recomendada_com_o_modo(self):
        self.assertPattern(SKILL, r"\| `final` \|[^\n]*a saída de `final\.py`, conforme `modos/autodrive\.md`")

    def test_colisao_no_gate_final_nao_grava_outra_linha(self):
        self.assertPattern(self.secao("Gate final"), r"na `colisao`[^\n]*sem gravar outra linha além do `ajuste final`")

    def test_revisao_autodrive_tem_catalogo_fixo_sem_encerrar(self):
        secao = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(secao, r"catálogo fixo[^\n]*`Corrigir uma seleção`[^\n]*`Aprovar sem correções`[^\n]*`Falha`[^\n]*sem `Encerrar`")

    def test_retomada_da_skill_leva_ao_modo_autodrive(self):
        retomada = self.secao("Retomada e respostas", SKILL)
        self.assertPattern(retomada, r"Com `autodrive: sim`, leia `modos/autodrive\.md` \(Retomada\) antes de reapresentar qualquer gate[^\n]*só o gate `final` vai ao humano")

    def test_retomada_da_skill_ressalva_o_confianca_mecanico(self):
        retomada = self.secao("Retomada e respostas", SKILL)
        self.assertPattern(retomada, r"os demais vão ao Piloto, salvo o `confianca`, a `colisao`, a `sonda` e o `planejador`, que são mecânicos \(`modos/autodrive\.md`\)")

    def test_etapa6_confere_o_estado_final_dos_pilotos(self):
        etapa6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertPattern(etapa6, r"Revisores, Pilotos, retries e substitutos")

    def test_corrigir_no_gate_final_retoma_da_etapa_em_que_o_run_parou(self):
        final = self.secao("Gate final")
        self.assertPattern(final, r"\| Corrigir[^\n]*retome da etapa em que o run parou[^\n]*Com worktree, é a etapa 3 da skill[^\n]*preparo, recursos e sonda[^\n]*etapa 4[^\n]*Sem worktree[^\n]*`contrato`[^\n]*`contract-r\(N\+1\)`")
        self.assertPattern(final, r"\| Corrigir[^\n]*`colisao`[^\n]*orientação do humano vale como a resposta dele ao gate")

    def test_piloto_dispensado_depois_de_validar_e_nome_pelo_primeiro_arquivo(self):
        piloto = self.secao("Piloto")
        self.assertPattern(piloto, r"dispense-o depois de validar `piloto-NN\.md`")
        self.assertPattern(piloto, r"nome e o rótulo saem do número do primeiro arquivo do gate")
        self.assertPattern(piloto, r"único novo pedido, ao mesmo worker ou a um Piloto novo se ele já foi dispensado")

    def test_tetos(self):
        tetos = self.secao("Tetos")
        for termo in ("3 revisões de contrato", "3 revisões de código", "+5", "menor"):
            with self.subTest(termo=termo):
                self.assertIn(termo, tetos)
        self.assertPattern(tetos, r"`ajuste final`.{0,200}zer|zer.{0,200}`ajuste final`")

    def test_contadores_saem_do_diario_depois_do_ultimo_ajuste_final(self):
        # M1: o teto de review-NN e os contract-rN da crítica não têm linha em `## Decisões`.
        zera = re.search(r"- Os tetos zeram[^\n]*", self.secao("Tetos")).group(0)
        self.assertPattern(zera, r"linhas do `piloto\.md` com ISO posterior ao da última linha `ajuste final`")
        self.assertPattern(zera, r"`relatorio` com `ref` `contract-rN`[^\n]*`review-NN`")
        self.assertNotIn("sem outro campo", zera)
        self.assertPattern(self.secao("Retomada"), r"Reconstrua os tetos pelo `piloto\.md` e pelas notas do `planejador`, como em Tetos")

    def test_segundo_gate_planejador_zera_com_ajuste_final(self):
        # M2: depois de Rever o contrato no final, o novo contrato tem direito a um Pedir de novo.
        zera = re.search(r"- Os tetos zeram[^\n]*", self.secao("Tetos")).group(0)
        self.assertPattern(zera, r"gate `planejador` conta pelas notas `planejador: pedido de novo \(mecânico\)`[^\n]*posterior ao mesmo `ajuste final`")
        self.assertPattern(self.secao("Política por gate"), r"\| `planejador` \|[^\n]*segundo gate `planejador` desde o último `ajuste final`")

    def test_ativacao_recusa_qualificacao_e_correcao_e_o_pedido_aprova_a_execucao(self):
        ativacao = self.secao("Ativação")
        self.assertPattern(ativacao, r"recusa[^\n]*`qualificacao`[^\n]*`correcao`|`qualificacao`[^\n]*`correcao`[^\n]*recusa")
        self.assertPattern(ativacao, r"o pedido[^\n]*é a `aprovação execucao`")
        self.assertPattern(ativacao, r"`- autodrive: sim`")

    def test_gate_final_so_registra_e_nao_publica(self):
        final = self.secao("Gate final")
        self.assertPattern(final, r"`Enviar para review`[^\n]*não faz push nem MR")
        self.assertPattern(final, r"Corrigir[^\n]*Rever o contrato[^\n]*Encerrar")
        for linha in ("aprovação final", "ajuste final", "recusa final"):
            with self.subTest(linha=linha):
                self.assertIn(linha, final)
        self.assertNotRegex(final, r"\(piloto\)(?!`)", "o gate final é do humano")

    def test_piloto_invalido_recebe_um_unico_pedido_e_depois_falha(self):
        self.assertPattern(
            self.secao("Piloto"),
            r"`piloto-NN\.md`[^\n]*inválido[^\n]*único novo pedido[^\n]*gate `final` como falha",
        )

    def test_validacao_cruza_resposta_e_achados(self):
        # I5: `corrigir F1` com F2 marcado `corrigir`, ou `pendente` com motivo livre, passavam na validação.
        validacao = re.search(r"- Valide `piloto-NN\.md`[^\n]*", self.secao("Piloto")).group(0)
        self.assertPattern(validacao, r"ids de `resposta: corrigir …` são exatamente os achados com ação `corrigir`")
        self.assertPattern(validacao, r"`Aprovar sem correções` vem sem achado `corrigir`")
        self.assertPattern(validacao, r"`pendente` só leva o motivo `reescreve histórico` ou `documental`, no `review-NN`; `documental`, no `contrato`, só em achado `menor` de tipo `ontologia` \(confira o Tipo na crítica\); `teto`, no teto de contrato")

    def test_retomada_nao_reaplica_piloto_ja_citado_no_diario(self):
        # I6: `gate:` não traz a ref; o piloto-01.md do contract-r1 passaria pelo gate `contrato` do r2.
        self.assertPattern(
            self.secao("Retomada"),
            r"`piloto-NN\.md` válido para o gate[^\n]*nenhuma linha `gate` do `piloto\.md` o cita em `ref`",
        )

    def test_formato_da_linha_de_decisao_do_piloto(self):
        self.assertIn('- <ISO> <tipo> <ref> [<gate>] (piloto): "<resposta>"', self.secao("Piloto"))

    def test_modelo_de_piloto_nn_traz_os_campos_do_harness(self):
        modelo = self.bloco(self.secao("Piloto"))
        self.assertEqual(set(ff.fields(modelo, ff.PILOTO_RESP_FIELDS)), set(ff.PILOTO_RESP_FIELDS))
        self.assertIn("| Id | Severidade | Ação | Motivo |", modelo)
        for acao in ("corrigir", "recusar"):
            self.assertIn(f"| {acao} |", modelo)

    def test_diario_usa_o_vocabulario_do_harness(self):
        diario = self.secao("Diário")
        for termo in (*ff.ETAPAS, *ff.EVENTOS):
            with self.subTest(termo=termo):
                self.assertIn(f"`{termo}`", diario)
        self.assertIn("| ISO | etapa | evento | decisão | detalhe | ref |", diario)
        self.assertPattern(diario, r"grave as duas no mesmo turno com `--decisao` e `--diario` na mesma chamada")
        self.assertPattern(diario, r"O script usa o mesmo ISO nas duas linhas")
        self.assertIn("scripts/registro.py gravar", diario)
        # M5: ordem fixa e a retomada completa a linha `gate` que a queda deixou de fora.
        self.assertPattern(diario, r"primeiro a linha em `## Decisões`, depois a linha `gate`")
        self.assertPattern(
            self.secao("Retomada"),
            r"Linha `\(piloto\)` em `## Decisões` sem linha `gate` de mesmo ISO[^\n]*`registro\.py retomar`[^\n]*grave a linha `gate` que falta[^\n]*último `piloto-NN\.md` válido do gate[^\n]*sem reaplicar a decisão",
        )
        self.assertPattern(diario, r"Use como chave o `piloto-NN\.md` aceito e como `ref` do diário esse arquivo")
        exemplo = self.bloco(diario)
        titulado, malformadas = ff.piloto_malformed(exemplo)
        self.assertTrue(titulado)
        self.assertEqual(malformadas, [])
        linhas = ff.piloto_rows(exemplo)
        self.assertTrue(linhas)
        for linha in linhas:
            self.assertIn(linha.etapa, ff.ETAPAS)
            self.assertIn(linha.evento, ff.EVENTOS)
            if linha.evento == "gate":
                self.assertRegex(linha.ref, r"piloto-\d+\.md")

    def test_duas_tentativas_sem_sucesso_vao_ao_gate_final_como_falha(self):
        self.assertPattern(
            self.secao("Tetos"),
            r"duas tentativas sem sucesso[^\n]*continua parando o run[^\n]*gate `final` como falha[^\n]*Piloto não responde",
        )

    def test_retomada_executa_o_efeito_de_decisao_ja_gravada(self):
        # Queda entre gravar a decisão e mudar a fase: sem esta regra, a fase `aguardando-*` reabria o gate
        # e um Piloto novo gravava uma segunda decisão, talvez diferente.
        retomada = self.secao("Retomada")
        self.assertPattern(retomada, r"Decisão gravada e efeito interrompido[^\n]*linha `gate` no `piloto\.md` posterior à última linha `relatorio`")
        self.assertPattern(retomada, r"Não recrute Piloto nem grave outra linha: execute a ação dessa decisão[^\n]*`Falha`, a ida ao gate `final`")
        self.assertPattern(retomada, r"já deixou no disco[^\n]*não se repete")
        # Depois de um Aprovar, o run espera no gate `final` com a linha `gate` ainda posterior ao último relatório.
        self.assertPattern(retomada, r"Decisão gravada e efeito interrompido[^\n]*os dois estados de espera do gate `final` são humanos")

    def test_retomada_nao_troca_o_modo(self):
        self.assertPattern(self.secao("Retomada"), r"`autodrive`[^\n]*não")

    def test_revisao_autodrive(self):
        revisao = MODES["revisao"]
        for termo in ("autodrive", "fase: entrega", "gate `final`"):
            with self.subTest(termo=termo):
                self.assertIn(termo, revisao)

    def test_revisao_autodrive_teto(self):
        secao = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertIn("terceiro", secao)
        self.assertIn("ajuste final", secao)
        self.assertNotIn("review-03", secao)
        self.assertPattern(secao, r"não[^\n]*(apresente|vai|leve)[^\n]*Piloto")
        self.assertIn("siga os Tetos de `modos/autodrive.md`", secao)
        self.assertPattern(secao, r"até o teto de 3")

    def test_avisar_nunca_pausa(self):
        self.assertIn("avisar", ADAPTERS_README)
        self.assertIn("nunca pausa", ADAPTERS_README)
        self.assertPattern(self.secao("Diário"), r"avisar[^\n]*`aviso: sim`")

    def test_pausa_entra_no_diario_e_no_aviso(self):
        # O humano está ausente no auto drive: pausa sem evento nem aviso fica muda fora do Claude Code.
        diario = self.secao("Diário")
        self.assertPattern(diario, r"`pausa` marca toda gravação de `fase: pausada`[^\n]*`próxima ação` no `detalhe`")
        self.assertPattern(diario, r"avisar[^\n]*marcos:[^\n]*pausa")
        self.assertPattern(ADAPTERS_README, r"`avisar`[^\n]*marcos do auto drive[^\n]*pausa")

    def test_nenhum_adapter_tem_aviso(self):
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                self.assertRegex(text, r"\| `aviso` \| não \|")

    def test_rodada_so_de_menor_e_unica(self):
        # Meio-termo (decisão do humano, 2026-11-16): nit não abre sozinho ciclo após ciclo de build, QA e revisão.
        teto = re.search(r"- No máximo uma rodada de correção só de `menor`[^\n]*", self.secao("Tetos")).group(0)
        self.assertPattern(teto, r"`ajuste review-NN \(piloto\)`[^\n]*sem `bloqueante`")
        self.assertPattern(teto, r"seguinte também sem `bloqueante` não vai ao Piloto[^\n]*gate `final`[^\n]*`menor` adiados")
        self.assertPattern(teto, r"Com algum `bloqueante`[^\n]*corrige todos, `menor` inclusive")
        self.assertPattern(self.secao("Política por gate"), r"revisão de código só com `menor`[^\n]*no máximo uma rodada")
        self.assertPattern(teto, r"grave `final \| inicio-etapa` com a decisão `menor adiado`")
        auto = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"segunda revisão só de `menor`, não apresente o gate ao Piloto")

    def test_sonda_claude_code_autodrive(self):
        claude_code = ADAPTER_FILES["claude-code"]
        self.assertIn("autodrive", claude_code)
        self.assertIn("código 0", claude_code)
        # Código 0 e `sonda.md` válido decidem sozinhos: recrutar um Piloto só repetiria a regra.
        self.assertPattern(claude_code, r"Orquestrador responde o gate `sonda` pela regra mecânica[^\n]*sem Piloto")
        self.assertPattern(self.secao("Política por gate"), r"\| `sonda` \| Não vai ao Piloto[^\n]*código 0[^\n]*caso mecânico")
        self.assertNotIn("`planejador`, `sonda` e `review-NN`", SKILL)


class FireAnaliseDoRunProj304Test(unittest.TestCase):
    """Regras que fecham os achados da análise do run PROJ-304 (autodrive, demo-ios)."""

    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(re.search(pattern, text, re.S), message or f"padrão ausente: {pattern}")

    def secao(self, titulo):
        return MODES["autodrive"].split(f"\n## {titulo}\n", 1)[1].split("\n## ", 1)[0]

    def test_m1_comando_do_perfil_que_nao_roda_vai_ao_gate_decisao(self):
        self.assertPattern(SKILL, r"Comando do perfil que não roda no repositório[^\n]*ninguém troca `teste_alvo` nem "
                                  r"`gate_canônico` por conta própria[^\n]*gate `decisao`")
        self.assertIn("`- <ISO> gate_canônico efetivo: <comando completo>`", SKILL)
        self.assertPattern(SKILL, r"\| `decisao` \|[^\n]*comando do perfil que não roda no repositório")
        # o QA e a validação do PASS aceitam o comando da nota, e só ele
        self.assertPattern(MODES["revisao"], r"com a nota `gate_canônico efetivo:` de `## Notas`, o comando dela")
        self.assertPattern(SKILL, r"daí em diante ele vale, em toda rodada, no lugar do campo do perfil, no pedido e na validação do `PASS`")
        self.assertIn("`teste_alvo efetivo:`", SKILL)

    def test_m2_harness_de_evidencia_fica_em_evidence_e_sai_da_worktree(self):
        qa = PEDIDOS["qa"]
        self.assertPattern(qa, r"Harness de evidência[^\n]*fonte também fica em `\{\{run_dir\}\}/\{\{prefixo\}\}<nome>`"
                               r"[^\n]*remove da worktree e `git status --porcelain` volta vazio com o mesmo `HEAD`")
        self.assertPattern(qa, r"`## Observações` diz que o harness não faz parte do commit")
        # o teste permanente continua exigindo commit do Programador
        self.assertPattern(qa, r"Teste novo, que você propõe como cobertura permanente[^\n]*só vale depois do "
                               r"Programador incluí-lo em commit")

    def test_m2_gerador_no_qa_volta_limpo(self):
        self.assertPattern(PEDIDOS["qa"], r"comando que regrava arquivo do repositório \(gerador de código\) é seguido de "
                                  r"`git status --porcelain`, que precisa voltar vazio")

    def test_m3_lista_de_testes_usa_regex_estendida_e_nome_previsivel(self):
        self.assertIn("`python3 <skill>/scripts/rodada.py antes <run_dir>`", SKILL)
        self.assertIn("`testes-antes-rNN.txt`", SKILL)

    def test_m4_lacuna_aberta_e_resolvida_tem_formato_proprio(self):
        for formato in ("`- lacuna aberta: <o que falta> (decide: <quem>)`",
                        "`- lacuna resolvida: <o que faltava> (leitura adotada: <qual>; motivo: <por quê>)`",
                        "`- nota: <texto>`"):
            with self.subTest(formato=formato):
                self.assertGreaterEqual(PEDIDOS["planejador"].count(formato), 2)  # literal e explicação do modelo
        self.assertIn("Só `lacuna aberta` exige decisão antes da aprovação do contrato.", SKILL)
        politica = self.secao("Política por gate")
        self.assertPattern(politica, r"nenhuma linha `lacuna aberta:`[^|]*`lacuna resolvida:` e `nota:` não bloqueiam")
        self.assertPattern(politica, r"leitura que amplia o escopo do ticket é `lacuna aberta` e vira Ajustar")
        self.assertPattern(self.secao("Piloto"), r"`## Lacunas` traz uma linha `\| lacuna \| classe \| decisão \|`")

    def test_m5_menor_documental_nao_abre_rodada(self):
        politica = self.secao("Política por gate")
        self.assertPattern(politica, r"`menor` puramente documental[^.]*não abre rodada[^.]*`pendente` com o motivo "
                                     r"`documental`[^.]*`menor` adiado")
        self.assertPattern(politica, r"menor` documental, nos termos do parágrafo acima, recebe `pendente`")
        self.assertPattern(self.secao("Piloto"), r"`pendente` leva o motivo `reescreve histórico` ou `documental` no `review-NN`")
        self.assertPattern(self.secao("Gate final"), r"os `menor` adiados \(os pendentes `documental` entram aqui\)")

    def test_gate_final_traz_as_observacoes_do_qa(self):
        self.assertPattern(self.secao("Gate final"), r"observações do QA da última rodada \(`## Observações` de "
                                                      r"`round-NN-qa.md`")

    def test_revisor_descreve_o_estado_final_e_o_programador_corrige_o_achado(self):
        revisao = MODES["revisao"]
        self.assertPattern(revisao, r"a Sugestão descreve o estado final do trecho[^\n]*com a Sugestão aplicada, o Achado "
                                    r"deixa de valer")
        self.assertPattern(revisao, r"Corrija o que o Achado descreve; a Sugestão é um caminho, não o limite")

    def test_revisor_cita_caminho_linha_e_inferido_fica_nas_observacoes(self):
        revisao = MODES["revisao"]
        self.assertPattern(revisao, r"Todo achado cita em `Local` o `caminho:linha`[^\n]*`- inferido: ")
        self.assertPattern(revisao, r"scripts/rodada\.py revisao <run_dir>")
        self.assertPattern(revisao, r"- inferido: <só quando houver")

    def test_b2_pedido_fica_guardado_e_a_conferencia_deixa_nota(self):
        self.assertIn("`<run_dir>/pedidos/<papel em minúsculas>-rNN.md`", SKILL)
        self.assertIn("o novo pedido leva `-retry` (Programador, Crítico, Revisor) ou `-reask` (QA) antes de `.md`", SKILL)
        self.assertIn("o script grava em `## Notas` a linha `- <ISO> pedido <papel>-rNN: pedido.py 0`", SKILL)
        self.assertNotIn("e registre em `## Notas` a linha `- <ISO> pedido", SKILL)

    def test_b2b_pedido_escrito_uma_vez_e_o_worker_le_do_arquivo(self):
        self.assertIn("imprime `envie: <caminho>`", SKILL)
        self.assertIn("`<insumos>/pedido-programador-rNN.md`", SKILL)
        claude_code = ADAPTER_FILES["claude-code"]
        self.assertNotIn("instrução inicial igual ao Pedido", claude_code)
        self.assertNotIn("Entregue um Pedido completo", claude_code)
        self.assertIn("`papel: <Papel>` e, na linha seguinte, \"Leia o arquivo <caminho> e siga o Pedido escrito nele.\"",
                      claude_code)
        self.assertPattern(claude_code, r"nunca copie o texto do Pedido no `prompt`")
        self.assertPattern(claude_code, r"Programador[^\n]*nunca[^\n]*`<run_dir>`")
        self.assertPattern(claude_code, r"Retry e reask[^\n]*`SendMessage`[^\n]*prompt curto")
        for host, texto in ADAPTER_FILES.items():
            self.assertNotIn("Pedido inteiro", texto, host)
            self.assertNotIn("pedido manual", texto, host)

    def test_b3_comando_exato_do_programador_com_o_recurso_da_execucao(self):
        self.assertPattern(PEDIDOS["programador"], r"Em `## Verificações`, escreva o comando exato de cada verificação, copiado do terminal")
        self.assertPattern(SKILL, r"destino desta execução \(o RUN_ID ou o UDID registrado em `ambiente.md`\) nos "
                                  r"comandos do `teste_alvo` e do `gate_canônico` em `## Verificações`, quando a "
                                  r"plataforma define placeholder de recurso")
        self.assertPattern(SKILL, r"os demais comandos de `## Verificações` \(item listado\): confira que usam o recurso "
                                  r"desta execução")

    def test_b5_plataforma_ios_declara_validacao_visual(self):
        texto = (ROOT / "skills/fire/plataformas/ios-simulator.md").read_text()
        secao = texto.split("## Validação visual", 1)[1].split("\n## ", 1)[0]
        for trecho in ("Harness de tela real", "Não dá `PASS` em expectativa de tela inteira", "alertas de permissão do sistema",
                       "xcresulttool get test-results summary", "- variantes reproduzíveis:", "fire-medidas/1"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, secao)
        self.assertIn("`## Validação visual` da plataforma", SKILL)


class AchadosAutodriveProj305Test(unittest.TestCase):
    """Guards das correções da análise do autodrive do PROJ-305."""

    def test_gate_final_sai_de_script_e_repete_o_que_decide_na_pergunta(self):
        final = MODES["autodrive"].split("## Gate final", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`python3 <skill>/scripts/final.py <run_dir>`", final)
        self.assertIn("Mostre a saída integral antes da pergunta", final)
        self.assertIn("Use a recomendação impressa", final)
        self.assertIn("Repita na própria pergunta", final)

    def test_corrigir_sem_orientacao_mantem_gate_aberto(self):
        modo = MODES["autodrive"]
        resposta = next(linha for linha in modo.splitlines() if linha.startswith("| Corrigir sem orientação |"))
        self.assertIn("`fase: aguardando-decisao`", resposta)
        self.assertIn("`próxima ação: orientar o ajuste final`", resposta)
        self.assertIn("somente depois de receber a orientação", resposta)
        retomada = modo.split("## Retomada", 1)[1]
        self.assertIn("`próxima ação: orientar o ajuste final`: retome a pergunta de orientação", retomada)
        # Queda entre a decisão final e o efeito: aplica o efeito pela linha já gravada, sem nova pergunta.
        self.assertIn("Uma resposta final já registrada em `final | fim` após a última abertura encerra a pergunta", retomada)
        self.assertIn("Se o efeito já deixou contrato ou rodada nova no disco, continue de lá", retomada)
        self.assertIn("Use `final-N-abertura` para a abertura e `final-N-resposta` para a resposta", modo)
        self.assertIn("scripts/registro.py retomar", SKILL)

    def test_qa_reduzido_so_para_ajuste_de_teste(self):
        self.assertIn("QA reduzido, só para ajuste que muda apenas teste", SKILL)
        self.assertIn("`git diff --name-only <commit do PASS>..HEAD` lista só caminhos de `testes_caminhos`", SKILL)
        self.assertIn("`- <ISO> qa reduzido rNN: <commit do PASS>..<HEAD>`", SKILL)
        self.assertIn("`evidence/rNN-discrimina.txt`", SKILL)
        self.assertIn("`herdada rMM` na evidência", SKILL)
        self.assertIn("Arquivo fora de `testes_caminhos` ou contraprova que não discrimina: QA completo", SKILL)

    def test_envio_por_pilha_fora_da_worktree_com_gate(self):
        modo = MODES["base-alternativa"]
        self.assertIn("Com `handoff_pilha: <prefixo>` no perfil, diferente de `-`, o envio é por pilha", modo)
        self.assertIn("todos fora da worktree e da branch do Fire", modo)
        self.assertIn("a partir de `origin/<prefixo>-<n anterior>`", modo)
        self.assertIn("Rode o `gate_canônico` do perfil na pilha. Só envie com código 0.", modo)
        self.assertIn("`- <ISO> publicação: <branch> <SHA de partida>..<SHA publicado>`", modo)
        self.assertIn("Na correção (`modos/correcao.md`), `<prefixo>-<n>` já existe", modo)
        self.assertIn("A nota de publicação repete o `<SHA de partida>` da nota da origem", modo)
        correcao = MODES["correcao"]
        self.assertIn("também é elegível pela prova por patch-id do passo 2 de `modos/teardown.md`", correcao)
        self.assertIn("Dispense o `fetch` e exija a branch local no `último commit validado` da origem", correcao)
        self.assertIn("Origem com envio por pilha segue a pilha de `modos/base-alternativa.md`", correcao)
        self.assertIn("ou a pilha de `handoff_pilha`", SKILL)

    def test_menor_so_de_teste_nao_abre_rodada(self):
        politica = MODES["autodrive"].split("## Política por gate", 1)[1].split("| Gate |", 1)[0]
        self.assertIn("título de teste ou código de teste, sem mudar código de produto", politica)
        self.assertIn("o QA da última rodada provou o comportamento com evidência própria", politica)

    def test_teste_novo_entra_no_gate_canonico(self):
        self.assertIn("`## Testes novos` da plataforma", SKILL)
        self.assertIn("o QA confere a seleção no arquivo e executa o teste novo, e o Revisor confere no log e nos artefatos que o gate "
                      "o executou", SKILL)
        self.assertIn("o teste novo roda no `gate_canônico`", MODES["revisao"])
        ios = (ROOT / "skills/fire/plataformas/ios-simulator.md").read_text()
        secao = ios.split("## Testes novos", 1)[1].split("\n## ", 1)[0]
        for trecho in ("DemoAppFastTests.xctestplan", "FAST_SWIFT_TESTING_SUITES", "`## Arquivos`"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, secao)

    def test_expectations_nao_prescreve_metodo_do_teste(self):
        self.assertIn("Expectations descreve comportamento observável e não prescreve o método do teste permanente", PEDIDOS["planejador"])
        self.assertIn("vai em Intent ou Context, que o Programador recebe", PEDIDOS["planejador"])
        self.assertIn("nunca o texto de uma expectativa como exigência sobre o método do teste", MODES["revisao"])

    def test_run_md_do_autodrive_e_gravado_por_caminho_literal_para_abrir_o_painel(self):
        ativacao = MODES["autodrive"].split("## Ativação", 1)[1].split("\n## ", 1)[0]
        self.assertIn("O painel `/fire-painel` abre sozinho quando a ferramenta `Write` ou `Edit` grava `run.md`", ativacao)
        self.assertIn("caminho absoluto literal", ativacao)
        self.assertIn("nunca por `cat > \"$RD/run.md\"`", ativacao)


class FireSondaRetornoTest(unittest.TestCase):
    def test_literal_da_sonda_pede_a_linha_de_retorno(self):
        self.assertIn("Execute, sem alterar nem reescrever, `sh '{{skill}}/scripts/sonda.sh' '{{worktree}}' '{{insumos}}' "
                      "'{{run_dir}}/sonda.md' {{sonda}}` e devolva a saída e o código de saída. Por fim, responda numa linha "
                      "só `FIRE-DONE {{run_dir}}/sonda.md`, ou `FIRE-BLOCKED {{run_dir}}/sonda.md <motivo>` se não "
                      "conseguiu executar o script.", PEDIDOS["sonda"])

class FireWrapperEtapaAdapterTest(unittest.TestCase):
    def test_claude_code_encadeia_o_script_seguinte_ao_espera(self):
        cc = ADAPTER_FILES["claude-code"]
        for trecho in ("espera.py --nome <nome> <saída> && python3 <skill>/scripts/insumos.py --checar <run_dir>/contract-rN.md && cat <saída>",
                       "espera.py --nome <nome> <saída> && python3 <skill>/scripts/rodada.py qa <run_dir>"):
            self.assertIn(trecho, cc)
        self.assertNotIn("&& python3 <skill>/scripts/etapa.py build", cc)
        # a frase que test_isolamento fixa continua
        self.assertIn("execute sem alterar nem reescrever `python3 <skill>/scripts/espera.py --nome <nome> <saída>`", cc)

    def test_claude_code_espera_no_mesmo_turno_do_pedido(self):
        cc = ADAPTER_FILES["claude-code"]
        self.assertIn("Na mesma mensagem do `Agent` ou do `SendMessage`", cc)
        self.assertNotIn("agentId", cc)
        self.assertNotIn("o caminho do transcript do worker", cc)
        self.assertIn("Código 3", cc)

    def test_claude_code_pede_antes_de_esperar(self):
        cc = ADAPTER_FILES["claude-code"]
        self.assertNotIn("chamada Bash paralela", cc)
        self.assertNotIn("mesmo antes de o `Agent` criá-lo", cc)
        self.assertIn("primeiro o `Agent` ou o `SendMessage`, depois a chamada Bash", cc)
        self.assertIn("O nome devolvido pelo `Agent` é o `name` passado", cc)

    def test_claude_code_so_para_worker_ativo(self):
        dispensar = ADAPTER_FILES["claude-code"].split("## Dispensar", 1)[1]
        self.assertIn("`worker: parado`", dispensar)
        self.assertIn("`worker: ativo`", dispensar)
        self.assertIn("TaskStop(<nome>)", dispensar)

class CandidatosDoAbrirTest(unittest.TestCase):
    def test_gate_projeto_usa_a_linha_candidato(self):
        self.assertIn("da linha `candidato:` do script", SKILL)
        self.assertIn("o gate só oferece projetos `suportado` na linha `candidato:`", SKILL)
        self.assertNotIn("lido do arquivo do candidato na pasta de perfis", SKILL)


class ArtefatosNaPlataformaTest(unittest.TestCase):
    def test_ios_diz_quem_copiou_os_resumos(self):
        ios = (ROOT / "skills/fire/plataformas/ios-simulator.md").read_text(encoding="utf-8")
        self.assertNotIn("que ele copiou", ios)
        self.assertIn("resumos de `xcresult` que o `etapa.py gate` copiou", ios)


if __name__ == "__main__":
    unittest.main()


class FirePedidoMontadoTest(unittest.TestCase):
    def test_skill_manda_montar_os_quatro_pedidos(self):
        self.assertIn("python3 <skill>/scripts/pedido.py montar <run_dir> <Papel>", SKILL)
        self.assertIn("na mesma chamada Bash", SKILL)
        for papel in ("Planejador", "Sonda", "Programador", "QA", "Crítico"):
            with self.subTest(papel=papel):
                self.assertIn(f"pedido.py montar <run_dir> {papel}", SKILL)
        self.assertIn("pedido.py montar <run_dir> Revisor", MODES["revisao"])
        self.assertIn("pedido.py montar <run_dir> Piloto --gate <gate>", MODES["autodrive"])

    def test_literais_dos_leitores_nas_docs_e_nos_modelos_sao_os_mesmos(self):
        # R3 do PROJ-202: o modelo é o que o worker lê; a doc diz o que ele leva, e os dois não podem divergir
        literal = re.compile(r'literalmente:? "([^"]+)"')
        piloto = MODES["autodrive"].split("\n## Piloto\n", 1)[1].split("\n## ", 1)[0]
        passo3 = MODES["revisao"].split("\n3. ", 1)[1].split("\n4. ", 1)[0]
        correcao = MODES["revisao"].split("## Revisão de correção", 1)[1].split("\n## ", 1)[0]
        passo5 = re.search(r"^   - Com `contexto_isolado: sim`, grave `fase: critica`[^\n]*", SKILL, re.M).group(0)
        for modelo, trecho, quantos in (("piloto", piloto, 1), ("revisor", passo3, 6), ("revisor", correcao, 1),
                                        ("critico", passo5, 1)):
            achados = literal.findall(trecho)
            self.assertEqual(len(achados), quantos, modelo)
            for frase in achados:
                with self.subTest(modelo=modelo, frase=frase[:50]):
                    self.assertIn(frase.replace("review-MM", "review-{{mm}}"), PEDIDOS[modelo])

    def test_skill_nao_tem_mais_os_literais_dos_workers(self):
        for literal in ("Trabalhe só em `diretório:`: entre nele", "Registre cada requisito uma vez",
                        "Não rode o gate canônico", "O shell dos seus comandos é zsh",
                        "Escreva o menor código que cumpre o contrato"):
            with self.subTest(literal=literal):
                self.assertNotIn(literal, SKILL)
                self.assertTrue(any(literal in texto for texto in (*PEDIDOS.values(), PEDIDO_PY)))

    def test_planejador_da_etapa_1_recebe_o_pedido_da_etapa_2(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("ao Planejador recrutado na etapa 1", etapa2)
        self.assertNotIn("recrute `fire-<RUN_ID>-planejador-rN`", etapa2)

    def test_gatilhos_do_modelo_do_planejador_mantem_sem_abrir_critica(self):
        self.assertIn("ou registre uma decisão técnica relevante sem abrir crítica.", PEDIDOS["planejador"])


class FireFichaAbrirTest(unittest.TestCase):
    """Alvo 12: o Orquestrador usa a ficha do `etapa.py abrir` em vez de explorar a skill e o ambiente."""

    def test_skill_nao_manda_ler_raizes_por_shell(self):
        self.assertNotIn("printf 'FIRE_OUT=", SKILL)

    def test_skill_usa_a_ficha_do_abrir(self):
        self.assertIn("`raízes:`", SKILL)
        self.assertIn("`suporte:`", SKILL)
        self.assertIn("não leia o perfil, a matriz nem as variáveis", SKILL)

    def test_adapter_aplica_a_linha_permissao(self):
        texto = ADAPTER_FILES["claude-code"]
        self.assertIn("`permissão:` do `etapa.py abrir`", texto)
        self.assertIn("printenv CLAUDE_PID", texto)

    def test_raizes_sem_o_abrir_por_shell(self):  # retomada, teardown e correção não rodam o abrir
        self.assertRegex(SKILL, r"Sem o `abrir`[^\n]*shell[^\n]*vazia")

    def test_repositorio_conferido_pela_ficha(self):
        self.assertIn("pelas linhas `repositório:` e `origin:` do `abrir`, sem outro comando", SKILL)

    def test_tamanho(self):
        self.assertLessEqual(len(SKILL.encode()), 73600)  # +100: ponteiro do QA proporcional para modos/revisao.md; +100: ponteiros do aceite visual para modos/ticket-visual.md; +600: Registrar errata no gate `decisao` (R6 do PROJ-202)
        self.assertLessEqual(len(ADAPTER_FILES["claude-code"].encode()), 10248)
