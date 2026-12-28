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
PEDIDO_PY = (ROOT / "skills/fire/scripts/request.py").read_text()
MONTAGEM_PY = (ROOT / "skills/fire/scripts/assemble.py").read_text()
PEDIDOS = {path.relative_to(ROOT / "skills/fire/pedidos").with_suffix("").as_posix(): path.read_text()
           for path in (ROOT / "skills/fire/pedidos").rglob("*.md")}
QUALIFICACAO = MODES["qualificacao"]
TEARDOWN = MODES["teardown"]
ONTOLOGY = MODES["ontologia"]
BASE_ALTERNATIVA = MODES["base-alternativa"]
ADAPTERS = ROOT / "skills/fire/adapters"
SCRIPTS = ROOT / "skills/fire/scripts"
ADAPTERS_README = (ADAPTERS / "README.md").read_text()
ADAPTER_FILES = {path.stem: path.read_text() for path in ADAPTERS.glob("*.md") if path.name != "README.md"}
CAPABILITIES = (
    "persistent_session", "followup", "blocking_wait", "detectable_absence",
    "confirmable_cancel", "isolated_context", "external_verification",
    "guaranteed_worker_access", "notify",
)


class FireProcessContractTest(unittest.TestCase):
    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(
            re.search(pattern, text, re.S),
            message or f"padrão ausente: {pattern}",
        )

    def test_raizes_lidas_por_comando_que_mostra_as_duas(self):
        # O printenv do macOS lê só o primeiro name: `printenv A B` perde B sem erro.
        for name, text in {"SKILL.md": SKILL, **MODES, **ADAPTER_FILES}.items():
            self.assertNotRegex(text, r"printenv [A-Z_]+ [A-Z_]+", name)
        self.assertIn("a linha `roots:` do `step.py open`", SKILL)  # alvo 12: sem leitura por shell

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
        for field in ("- protocol: fire/2", "- host: claude-code",
                      "- environment: <identidade do step.py open>"):
            with self.subTest(field=field):
                self.assertIn(field, SKILL)

    def test_fluxo_nao_publica_nem_cria_delivery(self):
        self.assertNotIn("delivery.md", SKILL)
        self.assertNotIn("### 7. Publicar", SKILL)
        self.assertNotIn("aguardando-publicacao", SKILL)
        self.assertIn("Não faça push, MR, comentário na issue ou no ticket", SKILL)
        self.assertIn("Não publique, abra MR", QUALIFICACAO)

    def test_qualificacao_exige_pedido_explicito_e_ticket_dedicado(self):
        self.assertIn("Fire qualifique <Host> para <ticket>", SKILL)
        self.assertIn("ticket dedicado", SKILL)
        self.assertIn("mode: qualification", SKILL)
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
        self.assertIn("A única exceção é `mode: qualification` em `environment.md` e em `run.md`", TEARDOWN)
        self.assertIn("QA formal `PASS` do mesmo `last validated commit`", TEARDOWN)
        self.assertIn("revalide o relatório QA e as evidências por expectativa", TEARDOWN)
        self.assertIn("confirme que esse commit é o `HEAD` limpo da worktree", TEARDOWN)
        self.assertIn("A exceção não se aplica a Fire normal", TEARDOWN)

    def test_handoff_entrega_branch_e_teardown_sem_acionar_review(self):
        self.assertIn("Não acione a revisão automaticamente", SKILL)
        self.assertIn("Com `handoff` diferente de `-`, mostre o texto dele com `{BRANCH}`, `{BASE}` e `{RUN_DIR}` trocados "
                      "pelos valores desta execução, sem executar nada dele", SKILL)
        self.assertIn("Com `-`, informe que publicação e MR da branch local são manuais", SKILL)
        self.assertIn("Nos dois casos, indique `Fire teardown <RUN_ID>` como próximo passo após o envio", SKILL)
        self.assertIn("O handoff da etapa 6 cita a `base-branch` como alvo do MR", BASE_ALTERNATIVA)
        self.assertIn("Fire teardown <RUN_ID>", SKILL)

    def test_teardown_prova_envio_identidade_e_estado_dos_workers(self):
        self.assertIn("git merge-base --is-ancestor", TEARDOWN)
        # O humano publicou por cherry-pick em outra branch: o patch-id prova a posse.
        self.assertIn("Com a nota `publication: <branch publicada> <P>..<S>` em `run.md`", TEARDOWN)
        self.assertIn("`git diff <SHA da base> <V> | git patch-id --stable` é igual à de "
                      "`git diff <P> <S> | git patch-id --stable`", TEARDOWN)
        self.assertIn("Patch-id diferente ou vazio recusa o teardown", TEARDOWN)
        self.assertIn("dismissed=<nome>", SKILL)
        self.assertIn("compare a linha `identity:` com o manifesto", TEARDOWN)
        self.assertIn("dismissed=<nome>", TEARDOWN)
        self.assertIn("teardown: partial", TEARDOWN)
        self.assertIn("sem `--force`", TEARDOWN)

    def test_base_vem_do_perfil(self):
        self.assertIn("origin/<base>", SKILL)
        self.assertPattern(SKILL, r"fetch.*origin/<base>.*<base>.*local")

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
                for heading in ("Detection:", "Preconfiguration:", "## Discover", "## Recruit",
                                "## Request", "## Verify", "## Dismiss"):
                    self.assertIn(heading, text)
                rows = re.findall(r"^\| `([^`]+)` \| (yes|no) \|", text, re.M)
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
                detection = text.split("Detection:")[1].split("\n")[0]
                if "somente explícita" in detection:
                    self.assertNotIn(host, env_fake.DEFAULT_HOST_SIGNALS)
                else:
                    for key in env_fake.DEFAULT_HOST_SIGNALS[host]:
                        self.assertIn(f"`{key}`", detection)

class FireModesContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_skill_ativa_os_modos_por_pedido_explicito(self):
        self.assertIn("Fire revise <RUN_ID>", SKILL)
        self.assertIn("O envio exige review: rode `python3 <skill>/scripts/rounds.py submit <run_dir>`", SKILL)
        self.assertIn("Fire corrija <TICKET>", SKILL)
        self.assertIn("`modos/revisao.md`", SKILL)
        self.assertIn("`modos/correcao.md`", SKILL)
        self.assertIn("Fire retro <RUN_ID>", SKILL)
        self.assertIn("`modos/retro.md`", SKILL)
        self.assertIn("Fire qualifique <Host> para <ticket>", SKILL)
        self.assertIn("`<skill>/modos/qualificacao.md`", SKILL)
        self.assertIn("`<skill>/modos/base-alternativa.md`", SKILL)
        self.assertIn("`<skill>/modos/teardown.md`", SKILL)
        self.assertIn("Ticket visual (protótipo ou critério de aparência): colete o design por `modos/ticket-visual.md`.", SKILL)
        self.assertIn("Fire ajuste <RUN_ID>", SKILL)
        self.assertIn("`modos/ajuste.md`", SKILL)
        self.assertEqual(set(MODES), {"revisao", "correcao", "autodrive", "retro",
                                      "qualificacao", "base-alternativa", "teardown",
                                      "ticket-visual", "ajuste", "ontologia"})

    def test_fase_revisao_no_vocabulario(self):
        self.assertPattern(SKILL, r"`phase` só usa:[^\n]*`review`")
        self.assertIn("review", ff.PHASES)
        self.assertEqual(ff.decisions('- 2026-10-24T12:00:00Z adjustment review-01: "fix F1"\n')[0].ref,
                         "review-01")

    def test_revisor_e_papel_que_so_le(self):
        self.assertPattern(SKILL, r"`role:` é exatamente[^\n]*`Reviewer`")
        text = MODES["revisao"]
        self.assertIn("não edita, não faz commit e não executa build nem testes", text)
        self.assertIn("worktree continua limpa", text)

    def test_revisao_so_em_concluida_normal_e_antes_do_envio(self):
        text = MODES["revisao"]
        self.assertIn("`phase: completed`", text)
        self.assertIn("`mode: qualification` recusa", text)
        self.assertIn("`teardown: pending`", text)
        self.assertIn("antes do handoff da etapa 6 da skill", text)

    def test_relatorio_de_revisao_tem_forma_fixa(self):
        text = MODES["revisao"]
        for field in ("- run:", "- review:", "- commit:", "- verdict: APPROVE"):
            with self.subTest(field=field):
                self.assertIn(field, text)
        self.assertIn("APPROVE` ou `REQUEST-CHANGES", text)
        self.assertIn("`blocking` ou `minor`", text)
        self.assertIn("| Id | Severity | Location | Finding | Suggestion |", text)

    def test_gate_unico_e_correcao_pela_rodada_normal(self):
        text = MODES["revisao"]
        self.assertIn("adjustment review-NN", text)
        self.assertIn("approval review-NN", text)
        self.assertIn("etapa 4 da skill", text)
        self.assertIn("conta no limite de rodadas", text)
        self.assertIn("`contract-r(N+1)`", text)
        self.assertIn("A revisão seguinte só roda com novo `Fire revise <RUN_ID>`", text)
        self.assertNotIn("intervalo inteiro desde a base", text)

    def test_revisao_de_correcao_julga_so_o_diff_da_correcao(self):
        text = MODES["revisao"]
        section = text.split("\n## Review de correção\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`MM` é a última `review` aceita", section)
        self.assertPattern(section, r"é de correção quando a última decisão de `## Decisions` para a `review-MM` é `adjustment review-MM`, "
                                  r"existe ao menos uma rodada aberta depois dela, e não há `contract-r\(N\+1\)` nem outra decisão "
                                  r"que abra rodada \(`adjustment final`, orientação no gate `decision`\) depois dela")
        self.assertPattern(section, r"vêm da resposta gravada na linha `adjustment review-MM`, expandida pelo `review-MM.md` "
                                  r"\(por exemplo \"Fix todos os blocking\"\)")
        self.assertPattern(section, r"`FAIL` do QA dentro da correção não a torna completa: a correção que precisou de mais de uma rodada "
                                  r"por `FAIL` continua de correção, porque o intervalo abaixo cobre todas as rodadas dela")
        self.assertPattern(section, r"Em qualquer outro caso a revisão é completa: primeira revisão, sem `adjustment review-MM` ou sem rodada "
                                  r"depois dele, `contract-r\(N\+1\)`[^\n]*`adjustment final` ou orientação no gate `decision`")
        self.assertNotIn("rodada aberta por outro motivo", section)
        self.assertIn("`Fire revise <RUN_ID> completa` pede a completa", section)
        self.assertIn("`<commit de review-MM.md>..<last validated commit>`", section)
        self.assertIn("só os selecionados em `adjustment review-MM`", section)
        self.assertPattern(section, r"literalmente: \"Esta é uma revisão de correção: você julga só duas coisas, se cada achado listado foi "
                                  r"resolvido e se o diff da correção introduziu problema novo\. Pode ler o resto do código para contexto, "
                                  r"mas não aponta achado em código fora do diff, salvo o que a correção quebrou\. "
                                  r"Não reabre achado da review-MM que não foi selecionado\. Achado listado que não foi resolvido volta com "
                                  r"o mesmo Id e o mesmo Local da review-MM\. A lente de proporção vale só para o diff\.\"")
        self.assertIn("`- scope: fix review-MM`", section)
        self.assertIn("As demais frases literais do pedido valem como na revisão completa", section)

    def test_revisao_de_correcao_vale_no_autodrive_e_no_fire_normal(self):
        text = MODES["revisao"]
        auto = text.split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"`review-\(NN\+1\)`\) começa sozinha, sem novo `Fire revise`, de correção ou completa pela regra")
        self.assertNotIn("sobre o intervalo inteiro desde a base", auto)
        self.assertPattern(text, r"A revisão seguinte só roda com novo `Fire revise <RUN_ID>`; ela é de correção ou completa")
        etapas = text.split("## Etapas", 1)[1].split("## Respostas ao gate", 1)[0]
        self.assertIn("Decida se ela é de correção ou completa", etapas)
        self.assertPattern(etapas, r"`scope` presente e `fix review-MM`, com `MM` do registro de `next action`, se a revisão é de correção, e ausente se é completa")
        self.assertPattern(etapas, r"grave `phase: review` e `next action: await Reviewer review-NN \(fix review-MM\)` ou "
                                   r"`await Reviewer review-NN \(full\)`\. Esse registro é a decisão: a etapa 4, o novo pedido e a retomada "
                                   r"o leem, não recalculam; registro sem o parêntese \(execução antiga\) vale como completa")
        self.assertIn("reaproveita `review-NN.md` válido (segundo o registro de `next action`)", text)
        self.assertIn("Fire revise <RUN_ID> completa", SKILL)

    def test_modelo_da_revisao_traz_escopo_opcional_depois_do_commit(self):
        template = MODES["revisao"].split("## Modelo", 1)[1].split("## Limites", 1)[0]
        self.assertIn("- commit: <sha completo revisado>\n- scope: fix review-MM\n- verdict: APPROVE", template)
        self.assertPattern(template, r"`scope` só na revisão de correção[^\n]*a revisão completa não leva o campo")

    def test_limites_da_revisao_dizem_o_que_a_correcao_deixa_de_ver(self):
        limites = MODES["revisao"].split("## Limites", 1)[1]
        self.assertPattern(limites, r"A revisão de correção não vê o que o diff da correção não toca[^\n]*"
                                    r"só aparece se a correção o quebrou de forma visível; o QA integral e o gate são a rede")

    def test_correcao_nasce_de_origem_entregue_e_desmontada(self):
        text = MODES["correcao"]
        self.assertIn("- mode: correction", text)
        self.assertIn("- origin: <RUN_ID de origem>", text)
        self.assertIn("`teardown: done`", text)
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
        for line in ("- framing: covered", "- framing: outside-contract", "- framing: not-reproducible"):
            with self.subTest(line=line):
                self.assertIn(f"`{line}`", text)
        self.assertIn("Contrato de correção sem nenhuma dessas linhas é falha de conferência", text)

    def test_correcao_entrega_pelo_envio_idempotente(self):
        text = MODES["correcao"]
        self.assertIn("O handoff é o da etapa 6 da skill, pelo `handoff` do perfil", text)
        self.assertIn("a publicação leva os commits novos à mesma branch", text)
        self.assertIn("reaproveita o MR aberto", text)
        self.assertIn("Não faça push, MR, comentário na issue ou no ticket", text)

    def test_ajuste_exige_execucao_concluida_e_desmontavel(self):
        text = MODES["ajuste"]
        for literal in ("`phase: completed`", "`teardown: pending`", "`HEAD` limpo",
                        "`mode: qualification`", "gate `runid`"):
            with self.subTest(literal=literal):
                self.assertIn(literal, text)
        self.assertIn("recusa sem alterar a execução", text)
        self.assertIn("`teardown: done`: indique `Fire corrija <TICKET>`", text)
        self.assertIn("fora de `completed`: indique a retomada", text)

    def test_ajuste_recusa_sem_descartar_e_sem_mandar_retomar_terminal(self):
        text = MODES["ajuste"]
        self.assertIn("as mudanças do humano ficam como estão", text)
        self.assertIn("salvo em `closed`, que não tem entrega a ajustar", text)
        self.assertIsNotNone(AutodriveContractTest.__doc__)

    def test_ajuste_registra_a_decisao_sem_ref_nova(self):
        text = MODES["ajuste"]
        self.assertIn('`- <ISO> adjustment contract-rN [adjustment]: "<texto em uma linha>"`', text)
        self.assertIn("`--gate ajuste`", text)
        self.assertIn("**Ajuste em curso:** `## Decisions` tem uma linha `[adjustment]` e a fase não é terminal", text)

    def test_ajuste_classifica_e_observavel_passa_pelo_contrato(self):
        text = MODES["ajuste"]
        self.assertIn("Na dúvida, caminho A", text)
        self.assertIn("`fire-<RUN_ID>-planner-r(N+1)`", text)
        for case in ("Coberto pelo contrato", "Fora do contrato", "Não reproduzível no repositório"):
            with self.subTest(case=case):
                self.assertIn(case, text)
        self.assertIn("teste que falha", text)
        self.assertIn("A `approval execution` já registrada continua valendo", text)

    def test_ajuste_respeita_o_limite_de_rodadas(self):
        self.assertIn("Limite já atingido: o gate `limit` vem antes de abrir a rodada", MODES["ajuste"])

    def test_etapa6_oferece_ajuste_e_correcao_aponta_para_ele(self):
        passo4 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertIn("`Fire ajuste <RUN_ID>`", passo4)
        self.assertIn("Origem com `teardown: pending` indica `Fire ajuste <RUN_ID>`", MODES["correcao"])
        self.assertNotIn("Origem com `teardown: pending` pede primeiro `Fire teardown", MODES["correcao"])

    def test_ajuste_desistido_volta_a_concluida(self):
        text = MODES["ajuste"]
        self.assertIn("Encerrar ou recusar num gate do ajuste grava `phase: completed`, nunca `closed`", text)
        self.assertIn("commits acima do `last validated commit`", text)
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
        return SKILL.split("### 5. Validar: QA")[1].split("\n2. Rode `python3 <skill>/scripts/rounds.py qa <run_dir>`")[0]

    def test_gate_canonico_so_roda_na_revisao_antes_do_revisor(self):
        etapa4 = SKILL.split("### 4. Rodada: Developer")[1].split("### 5.")[0]
        passo1, etapas = self.passo1(), MODES["revisao"].split("## Etapas")[1].split("## Fix rápida")[0]
        self.assertIn("O `gate` do perfil não roda aqui: ele é da revisão (`modos/revisao.md`), e o `PASS` não "
                      "depende dele.", passo1)
        self.assertIn("Ele não roda o gate canônico, que fica para a revisão", etapa4)
        self.assertNotIn("step.py gate <run_dir>`", etapa4 + passo1)
        self.assertNotIn("gate rNN", etapa4 + passo1)
        self.assertNotIn("diagnóstico justificado", SKILL)
        review = (Path(__file__).resolve().parents[1] / "skills/fire" / "modos/revisao.md").read_text()
        # segunda abertura do `decision` na mesma round: chave nova, senão o registro devolve "já gravado" ou sai com 2
        self.assertIn("chave `gate-rNN-K`", review)
        self.assertIn("`K` é o número de linhas `gate` já no `pilot.md` mais 1", review)
        root = Path(__file__).resolve().parents[1] / "skills/fire"
        self.assertNotIn("`step.py build` roda o gate", (root / "adapters/claude-code.md").read_text())
        self.assertNotIn("oferecido como opcional", (root / "modos/ajuste.md").read_text())
        self.assertLess(etapas.index("python3 <skill>/scripts/step.py gate <run_dir>"),
                        etapas.index("recrute `fire-<RUN_ID>-reviewer-NN`"))
        for excerpt in ("É a única vez que o Fire o roda", "em segundo plano se ele passar do limite de tempo do host",
                       "`<run_dir>/evidence/rNN-gate-orchestrator.txt`", "`- <ISO> gate rNN: <código>`",
                       "Já registrado para o mesmo `HEAD`, não roda de novo.", "`falhou` não pausa",
                       "Saída 2: `awaiting-decision` com o `reason:`."):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, etapas)
        self.assertIn("Na retomada e no novo pedido ao QA, rode `python3 <skill>/scripts/step.py build <run_dir>` de novo, "
                      "com o `--report` aceito na round: com a nota `build rNN: rounds.py 0` ele não repete o "
                      "`rounds.py build`", passo1)
        self.assertIn("a instrução `test` do perfil, com os placeholders trocados", passo1)

    def test_contrato_sensivel_vai_ao_humano_no_autodrive(self):
        section = MODES["autodrive"].split("## Contrato sensível\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("o gate `contract` é do humano", section)
        self.assertIn("`next action: gate contract sensível: <arquivos>`", section)
        self.assertIn("sem `(pilot)` e sem linha `gate` no diário", section)
        self.assertIn("rounds.py sensitive <run_dir>", SKILL)
        self.assertIn("`next action: gate contract sensível: …`", MODES["autodrive"].split("## Retomada", 1)[1])

    def test_correcao_rapida_dispensa_as_etapas_do_fire(self):
        section = MODES["revisao"].split("## Fix rápida")[1].split("\n## ")[0]
        for excerpt in ("não abre rodada nem conta no limite", "não volta ao QA", "não revisa o contrato",
                       "não pergunta ao humano nem ao Pilot", "assemble <run_dir> Developer --variant gate",
                       "step.py gate <run_dir> --fix", "sai com 1 depois da segunda",
                       "`- <ISO> quick fix rNN: <SHA anterior>..<HEAD>`", "gate `decision`", "--rerun",
                       "Encerrar grava `phase: completed`, sem handoff"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)
        self.assertPattern(SKILL, r"\| `decision` \|[^\n]*correção rápida do gate bloqueada ou esgotada")
        self.assertIn("citando `review-NN` ou `correção rápida`", SKILL)
        auto = MODES["revisao"].split("## Auto drive")[1]
        self.assertIn("sem essa linha, a retomada tomaria o gate por já respondido", auto)

    def test_bordas_do_gate_na_revisao(self):
        root = Path(__file__).resolve().parents[1] / "skills/fire"
        review, autodrive, teardown = ((root / f"modos/{m}.md").read_text() for m in ("revisao", "autodrive", "teardown"))
        self.assertIn("sem Record erratum", review)
        self.assertIn("Outra saída 2 (`HEAD` que não descende do validado, worktree alterada pelo gate, fase errada): "
                      "passo 3, com o `reason:`", review)
        self.assertLess(autodrive.index("Sem falha, rode antes `rounds.py submit <run_dir>`"),
                        autodrive.index("- Opções com sucesso:"))
        self.assertIn("gate-rNN-fix-K.md", teardown)
        self.assertIn("`developer-rNN-gate-K.md`", SKILL)
        # a qualificação não é revisável: a exceção vem antes do comando de envio
        self.assertLess(SKILL.index("Em `mode: qualification`, sem envio"), SKILL.index("O envio exige review: rode"))

    def test_handoff_so_depois_do_envio_conferido(self):
        passo4 = SKILL.split("### 6. Concluir a entrega validada")[1].split("\n4. ")[1].split("\n## ")[0]
        self.assertLess(passo4.index("rounds.py submit <run_dir>"), passo4.index("mostre o texto dele"))
        self.assertIn("não mostre handoff nem instrução de publicação, qualquer que seja o `handoff`", passo4)
        self.assertIn("rode `rounds.py submit <run_dir>` de novo: saída diferente de 0 mantém o gate aberto", MODES["autodrive"])

    def test_pedido_ao_qa_proibe_rodar_o_gate(self):
        qa = PEDIDOS["qa"]
        self.assertIn("a proibição de rodar o gate canônico", self.passo1())
        self.assertIn("Não rode o gate canônico: o Orchestrator o roda na revisão.", qa)
        self.assertIn("incluindo as suítes existentes que exercitam os arquivos alterados", qa)
        self.assertIn("Falha que não vem da mudança é `FAIL` cujo sintoma começa por `baseline:`", qa)
        self.assertNotIn("gate-orchestrator", qa)

    def test_modelo_de_comandos_nao_induz_contagem_zero(self):
        self.assertIn("- <comando> → <código de saída>; <N testes executados, só quando o comando roda testes>", PEDIDOS["qa"])
        self.assertNotIn("- <comando> → <código de saída>; <N testes executados>\n", PEDIDOS["qa"])

    def test_pass_formal_nao_depende_do_gate(self):
        passo2 = SKILL.split("2. Rode `python3 <skill>/scripts/rounds.py qa <run_dir>`")[1].split("\n3. ")[0]
        passo3 = SKILL.split("\n3. `result: formal defect`")[1].split("\n4. ")[0]
        self.assertIn("nenhuma menção a zero testes; worktree limpa", passo2)
        self.assertNotIn("gate", passo2 + passo3)

    def test_retomada_do_qa_confere_o_build_sem_gate(self):
        retomada = SKILL.split("## Retomada e respostas")[1]
        self.assertIn("antes do pedido ao QA, rode `step.py build <run_dir>` (com o `--report` aceito) de novo: ele "
                      "não repete o `rounds.py build` e confere que o `HEAD` é o commit que o build aceitou; senão, sai "
                      "2: `awaiting-decision`.", retomada)

    def test_impressao_digital_define_a_segunda_tentativa(self):
        self.assertIn("uma linha por falha: `E<n>: <nome do teste ou da verificação que falhou>: <sintoma observável>`", PEDIDOS["qa"])
        self.assertIn("falha de baseline: `baseline: <comando>: <trecho do log>`", PEDIDOS["qa"])
        self.assertPattern(SKILL, r"A impressão digital de uma falha é a linha de `## Symptom` até o segundo `: `")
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
        template = PEDIDOS["planner"]
        self.assertPattern(template, r"## Out of scope\n## Design\n\{\{#ontology\}\}## Ontology\n\{\{/ontology\}\}## Knowledge\n## Files")
        for line in ("- creates: <id>", "- changes: <id>", "- retires: <id>", "- terms: <Nome>", "- unavailable at base",
                      "- adr: <caminho>", "- document: <caminho>"):
            self.assertIn(line, template)

    def test_gatilhos_de_design_em_lista_fechada_e_registrados(self):
        self.assertIn("Gatilhos de `## Design` (lista fechada)", SKILL)
        for trigger in ("`<database_trigger>`", "`sync`", "`security`", "`cross-module`",
                        "`ontology`", "`human`"):
            with self.subTest(trigger=trigger):
                self.assertIn(trigger, SKILL)
        self.assertIn("- design trigger: none", SKILL)
        self.assertIn("- design trigger: <gatilhos separados por vírgula>", SKILL)
        self.assertIn("Com gatilho, `## Design` é obrigatório", SKILL)

    def test_base_resolvida_na_etapa_2_antes_do_contrato(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertLess(etapa2.index("fetch -q origin"), etapa2.index("request.py assemble <run_dir> Planner"))
        self.assertIn("base: <base> @ <SHA completo>", etapa2)
        self.assertIn("não faça `fetch` nem recalcule a base", etapa2)
        self.assertIn("revisão do contrato", etapa2)
        self.assertIn("não a sobrescreve", etapa2)

    def test_etapa_3_cria_worktree_pelo_sha_registrado_sem_fetch(self):
        etapa3 = SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]
        self.assertNotIn("fetch", etapa3)
        self.assertIn("SHA registrado em `base` na etapa 2", etapa3)
        self.assertIn("worktree add -b", etapa3)
        self.assertIn("step.py worktree <run_dir>", etapa3)

    def test_pedido_do_planejador_le_a_base_por_show_e_grep(self):
        template = PEDIDOS["planner"]
        self.assertIn("git -C {{repository}} show {{sha}}:<caminho>`, a começar por `AGENTS.md` ou `CLAUDE.md`", template)
        self.assertIn("git -C {{repository}} show {{sha}}:_docs/ontology/README.md", template)
        self.assertIn("git -C {{repository}} show {{sha}}:{{ontology_index}}", template)
        self.assertNotIn("ontology-index.json", template)
        self.assertIn("git -C {{repository}} grep -i <palavra> {{sha}} -- {{ontology_domain}}`", template)
        self.assertIn("Nunca use o working tree do checkout principal", template)

    def test_pedido_do_planejador_exige_regras_fora_de_expectations(self):
        template = PEDIDOS["planner"]
        for excerpt in ("cada requisito uma vez em Intent ou Context", "Cada expectativa referencia sua origem",
                       "esclareça o requisito antes da aprovação", "Reserve cenários e roteiros de validação a Expectations",
                       "o Developer não recebe Expectations"):
            self.assertIn(excerpt, template)

    def test_passo_4_confere_gatilho_design_e_conhecimento(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo4 = etapa2.split("4. Confira o arquivo:")[1].split("5.")[0]
        self.assertIn("- design trigger:", passo4)
        self.assertIn("`none` ou uma lista só de gatilhos da lista fechada", passo4)
        self.assertIn("`## Design` diferente de `-` quando há gatilho", passo4)
        self.assertIn("todo caminho de `## Knowledge` coberto por `## Files`", passo4)
        self.assertIn("Planner não entregou contract-rN", passo4)

    def test_passo_4_tem_retry_unico_do_planejador(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo4 = etapa2.split("4. Confira o arquivo:")[1].split("\n5.")[0]
        self.assertIn("um único novo pedido ao Planner", passo4)
        self.assertIn("saída `contract-r(N+1).md`", passo4)
        self.assertIn("com o valor lido e o formato esperado", passo4)
        self.assertIn("no máximo um retry", passo4)
        self.assertIn("só os destinos de documentação, sem texto livre", PEDIDOS["planner"])

    def test_gate_contrato_mostra_design_ontologia_gatilho_e_critica(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("`## Design` resumido", etapa2)
        self.assertIn("Apresente `## Ontology` no gate `contract`", ONTOLOGY)
        self.assertIn("`design trigger`", etapa2)
        self.assertIn("resumo da crítica", etapa2)

    def test_mudar_ontologia_ou_conhecimento_apos_aprovacao_reabre_contrato(self):
        self.assertPattern(
            SKILL,
            r"Mudar `## Knowledge` depois da aprovação.{0,120}contract-r\(N\+1\)`",
        )
        self.assertIn("Mudá-la depois da aprovação é mudança de comportamento ou escopo", ONTOLOGY)


class FireCriticoContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critico_e_papel_que_so_le(self):
        self.assertPattern(SKILL, r"`role:` é exatamente[^\n]*`Critic`")
        self.assertIn("| Critic | Lê ticket, contrato e repositório na base; aponta falhas do contrato; não altera nada.", SKILL)
        self.assertIn("Você só lê: não edita, não faz commit e não executa build nem testes.", SKILL)
        self.assertIn("fire-<RUN_ID>-critic-rN", SKILL)
        self.assertIn("Critico-rN=<nome>", SKILL)
        self.assertIn("Critico-rN=dismissed=<nome>", SKILL)

    def test_critica_so_com_gatilho_e_contexto_isolado(self):
        self.assertIn("só quando `design trigger` não é `none`", SKILL)
        self.assertIn("critique contract-rN: not run: isolated_context", SKILL)
        self.assertIn("`phase: critique`", SKILL)
        self.assertIn("por si só, não aciona o gatilho", SKILL)
        self.assertIn("nenhuma expectativa pode introduzir requisito oculto, mesmo sem Critic", SKILL)

    def test_fase_critica_no_vocabulario(self):
        self.assertPattern(SKILL, r"`phase` só usa:[^\n]*`critique`")
        self.assertIn("critique", ff.PHASES)

    def test_modelo_da_critica_e_aceite(self):
        for field in ("# Critique contract-rN", "- verdict: READY", "## Understanding",
                      "| Id | Type | Severity | Where | Source |", "## Readiness"):
            with self.subTest(field=field):
                self.assertIn(field, SKILL)
        self.assertIn("`READY` ou `REVISE`", SKILL)
        for kind in ("`premise`", "`contradiction`", "`edge-case`", "`hidden-requirement`",
                     "`ontology`", "`unverifiable`"):
            with self.subTest(kind=kind):
                self.assertIn(kind, SKILL)
        self.assertIn("`hidden-requirement` só aparece como `blocking`", SKILL)
        self.assertIn("`REVISE` traz ao menos um achado", SKILL)
        self.assertIn("contract-rN-critique-retry.md", SKILL)

    def test_contrato_sem_id_de_expectativa_fora_dela_antes_do_gate(self):
        # Regressão: o contract-r2 citava E<n> em Decisões e lacunas; o inputs.py só o recusou
        # depois da aprovação e da worktree, no gate `decision`.
        etapa2 = SKILL.split("### 2. Derivar")[1].split("### 3.")[0]
        self.assertIn("Fora de Expectations, não cite os IDs `E<n>`, nem ao responder um achado que os cite", PEDIDOS["planner"])
        passo4 = etapa2.split("4. Confira o arquivo")[1].split("5. Crítica do contrato")[0]
        self.assertIn("`python3 <skill>/scripts/inputs.py --check <run_dir>/contract-rN.md` sai com 0", passo4)
        passo5 = etapa2.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("com o lembrete de não citar `E<n>` fora de Expectations mesmo quando o achado o cita", passo5)

    def test_critica_limitada_a_duas_e_fora_do_limite_de_rodadas(self):
        self.assertIn("No máximo 2 críticas por apresentação do gate `contract`", SKILL)
        self.assertIn("Críticas não contam no limit of 5 rodadas", SKILL)
        self.assertIn("achados residuais", SKILL)

    def test_pedido_ao_critico_nao_leva_historico_do_planejador(self):
        self.assertIn("Nunca envie o histórico, as respostas nem o texto de pedido do Planner", SKILL)

    def test_ajustar_com_bloqueante_abre_contrato_novo(self):
        self.assertIn("critique contract-rN: REVISE → contract-r(N+1)", SKILL)
        self.assertIn("recomendada `Adjust`", SKILL)

    def test_limite_registra_que_critica_nao_prova_contrato(self):
        self.assertIn("A crítica não prova o contrato", SKILL)
        self.assertIn("não promete revisão adversarial", SKILL)

    def test_retomada_em_fase_contrato_ou_critica(self):
        retomada = SKILL.split("Retomar de `paused` ou de queda:")[1]
        self.assertIn("Em `phase: contract` ou `critique`: contrato ou crítica com relatório válido no disco não é pedido de novo", retomada)
        self.assertIn("retry único do passo correspondente da etapa 2, com saída nova", retomada)


class FireConhecimentoContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_programador_recebe_as_tres_secoes(self):
        etapa4 = SKILL.split("### 4. Rodada: Developer")[1].split("### 5.")[0]
        template = PEDIDOS["developer"]
        for section in ("`## Design`", "{{#ontology}}", "`## Knowledge`"):
            with self.subTest(section=section):
                self.assertIn(section, template)
        self.assertIn("sem a seção Expectations", etapa4)
        for excerpt in ("destino documental vigente", "test_<id>__<cenário>", "formato dos documentos vizinhos"):
            self.assertIn(excerpt, template)

    def test_aceite_exige_conhecimento_no_diff(self):
        self.assertPattern(
            SKILL,
            r"diff `<base>\.\.HEAD` só em `## Files` e com todo caminho de `## Knowledge`",
        )

    def test_lente_de_revisao_ganha_perguntas_de_ontologia_e_conhecimento(self):
        text = MODES["revisao"]
        self.assertIn("comportamento mudou sem axioma criado ou alterado", text)
        self.assertIn("axioma alterado sem critério que o justifique", text)
        self.assertIn("decisão de `## Design` sem destino em `## Knowledge`", text)

    def test_correcao_herda_secoes_e_critica_da_origem(self):
        text = MODES["correcao"]
        self.assertIn("herda `## Design`, `## Ontology` e `## Knowledge`", text)
        self.assertIn("parte do contrato da origem", text)
        self.assertIn("não sobrescreve a base da correção", text)

    def test_resumo_final_lista_ontologia_e_conhecimento(self):
        self.assertIn("riscos conhecidos, os documentos de `## Knowledge`", SKILL)
        self.assertIn("O resumo traz a `## Ontology` declarada", ONTOLOGY)


class FireOntologiaContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critica_sem_gatilho_deixa_nota(self):
        passo5 = SKILL.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("`- <ISO> critique contract-rN: waived (no trigger)`", passo5)
        self.assertIn("a nota de dispensada ou de não executada", SKILL)

    def test_ontologia_detectada_pela_base_nao_pelo_checkout(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("2. Grave `contract:")[0]
        self.assertIn("Com `ontology: yes` no perfil, leia agora `modos/ontologia.md`", etapa2)
        passo1 = ONTOLOGY.split("## Etapa 2")[1].split("## Etapa 4")[0]
        self.assertIn("nunca pelo checkout", passo1)
        self.assertIn("cat-file -e <SHA>:ontologia.json", passo1)
        self.assertNotIn("ontology-tools", passo1)
        self.assertIn("show <SHA>:Makefile` traz a linha `ontology-diff:`", passo1)
        self.assertIn("`- <ISO> ontology: unavailable at base`", passo1)

    def test_contrato_com_axioma_cobre_o_indice_em_arquivos(self):
        self.assertPattern(
            ONTOLOGY,
            r"com `creates`, `changes` ou `retires`, `## Files` cobre o índice da base "
            r"\(o campo `indice` do `ontologia\.json` no SHA.{0,80}ontology-retirements\.json` com `retires`",
        )

    def test_programador_recebe_regra_de_ingestao(self):
        template = PEDIDOS["developer"]
        self.assertIn("`{{ontology_domain}}/<BC>/`, seguido de `make ontology-index`", template)
        self.assertIn("`make ontology-retire ID=<id> REASON=<motivo> TICKET=<ticket>`", template)

    def test_aceite_pela_igualdade_de_conjuntos_por_operacao(self):
        etapa4 = ONTOLOGY.split("## Etapa 4")[1].split("## Etapa 6")[0]
        self.assertIn("`make -s ontology-diff BASE=<SHA da base>` na worktree", etapa4)
        self.assertIn("cada conjunto é igual ao declarado na operação correspondente", etapa4)
        for pair in ("`creates` com `created`", "`changes` com `changed`", "`retires` com `retired`",
                     "`terms` com `terms_changed`"):
            self.assertIn(pair, etapa4)
        self.assertNotIn("a união de `created`", etapa4)
        self.assertIn("vazio quando `## Ontology` é `-`", etapa4)
        self.assertIn("cita cada ID fora do declarado ou declarado e não entregue", etapa4)

    def test_base_sem_fingerprint_desliga_a_checagem(self):
        etapa4 = ONTOLOGY.split("## Etapa 4")[1].split("## Etapa 6")[0]
        self.assertPattern(
            etapa4,
            r"`fingerprints_in_base: false`, a checagem não vale.{0,200}"
            r"sem tratar a entrega como inválida",
        )

    def test_qa_usa_teste_do_axioma_como_evidencia(self):
        self.assertIn("com o teste `test_<id>__*` executado por você", PEDIDOS["qa"])
        self.assertNotIn("make verify", PEDIDOS["qa"])

class FireProjetoContractTest(unittest.TestCase):

    def test_selecao_usa_o_script_e_gate_projeto(self):
        self.assertIn("python3 <skill>/scripts/step.py open --cwd <diretório corrente>", SKILL)
        self.assertIn("Saída 2 com `reason: identity unavailable`: pause antes de criar arquivos", SKILL)
        self.assertIn("Saída 2 sem linha `reason:` (erro de uso)", SKILL)
        self.assertNotIn("sem `candidates:` (identidade indisponível)", SKILL)
        self.assertIn(
            "| `project` | perfil de projeto sem seleção | uma opção por perfil candidato, com o `repository` "
            "do perfil na descrição | none |",
            SKILL,
        )
        self.assertIn("Fire para <tarefa> em <projeto>", SKILL)

    def test_etapa_1_usa_o_abrir_e_o_teardown_guarda_a_receita(self):
        etapa1 = SKILL.split("### 1. Coletar")[1].split("### 2.")[0]
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertNotIn("ioreg -rd1", etapa1)
        self.assertIn("saída 2 com `reason: identity unavailable` pausa antes de criar arquivos", etapa1)
        # a skill instalada como plugin não está num repositório git: nada pode depender da raiz dela
        for script in SCRIPTS.glob("*.py"):
            self.assertNotIn("--show-toplevel", script.read_text(), script.name)
        identity = "`python3 <skill>/scripts/step.py identity`"
        self.assertIn(f"Rode {identity} e compare a linha `identity:` com o manifesto", TEARDOWN)
        # a correção não roda a seleção, logo não roda o `open`
        self.assertIn(f"obtenha a identidade e o campo `plugin` com {identity}; se não estiver disponível, pause antes de criar arquivos", MODES["correcao"])
        retomada = SKILL.split("## Retomada e respostas")[1].split("## Limites")[0]
        self.assertIn(f"Recalcule a identidade com {identity}; identidade indisponível pausa, como na etapa 1.", retomada)
        self.assertIn("a mesma identidade `environment` da execução, como na retomada", MODES["revisao"])

    def test_selecao_congela_o_perfil(self):
        self.assertIn("python3 <skill>/scripts/project.py freeze <perfil> <run_dir>", SKILL)
        self.assertIn("nunca do arquivo da skill; a execução nunca troca de projeto", SKILL)
        self.assertIn("Saída 2 (cópia ausente, inválida ou com nome diferente da nota", SKILL)

    def test_execucao_viva_e_do_projeto_do_pedido(self):
        ativacao = SKILL.split("## Ativação")[1].split("## Convenções")[0]
        for excerpt in ("selecione antes o projeto do pedido", "em `$FIRE_OUT/<TICKET>/` desse projeto",
                       "`python3 <skill>/scripts/project.py run <run_dir>`",
                       "execução com saída diferente de 0 fica fora da seleção, citada ao humano com a linha `reason:`",
                       "nesta busca, a seleção só filtra as execuções pelo projeto, sem pedir aprovação de comandos"):
            self.assertIn(excerpt, ativacao)
        self.assertIn("a etapa 1 reaproveita o perfil escolhido", ativacao)
        self.assertNotIn("a etapa 1 reaproveita essa seleção", ativacao)
        self.assertIn("| `runid` | escolha entre execuções elegíveis | uma opção por execução, com projeto, fase e data", SKILL)

    def test_copia_antes_do_run_md_e_nota_com_origem(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Plataforma")[0]
        self.assertIn("e antes de gravar `run.md`, congele o perfil com", selecao)
        self.assertIn("`- <ISO> project: <nome> from <caminho do perfil copiado>`", selecao)
        self.assertIn("Depois de gravar `run.md`, confirme com `python3 <skill>/scripts/project.py run <run_dir>`", selecao)
        self.assertNotIn("a linha `- <ISO> project: <nome>`.", SKILL)

    def test_retomada_e_teardown_validam_o_perfil_da_execucao(self):
        retomada = SKILL.split("## Retomada e respostas")[1].split("Resposta do humano")[0]
        passo1 = TEARDOWN.split("\n1. ")[1].split("\n2. ")[0]
        for text in (retomada, passo1):
            self.assertIn("`python3 <skill>/scripts/project.py run <run_dir>`", text)
        self.assertIn("saída diferente de 0 e fase atual terminal (`completed` ou `closed`): não grave nada, só informe a linha `reason:` e pare", retomada)
        self.assertIn("em fase não terminal, grave `phase: paused` com a linha `reason:` em `next action` e pare", retomada)
        self.assertIn("saída diferente de 0 recusa o teardown sem alterar nada", passo1)
        self.assertNotIn("saída 2", retomada + passo1)
        self.assertNotIn("(ou o perfil legado)", SKILL)

    def test_repositorio_e_chave_vem_do_perfil(self):
        self.assertIn("`repository` = `repository` do perfil", SKILL)
        self.assertNotIn("Verifique PROJ-n e repositório", SKILL)

    def test_etapa1_retomada_e_gate_amarram_o_perfil(self):
        etapa1 = SKILL.split("### 1. Coletar")[1].split("### 2.")[0]
        passo2 = etapa1.split("\n2. ")[1].split("\n3. ")[0]
        self.assertIn(
            'Antes de criar `<run_dir>`, selecione o projeto; logo depois, e antes de gravar `run.md`, congele o perfil '
            '(ver "Seleção do projeto").',
            passo2,
        )
        self.assertIn("Descubra os perfis de modelo pelo adapter", etapa1)
        self.assertNotIn("Descubra perfis pelo adapter", SKILL)
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "Saída 2 sem linha `reason:` (erro de uso) ou saída diferente de 0 e 2: mostre a saída do script e pause sem criar a execução. "
            "Com a escolha, rode de novo com `--name <escolhido>`",
            selecao,
        )
        self.assertIn(
            "é execução inconsistente: a retomada pausa e o teardown recusa, sem alterar mais nada.",
            selecao,
        )
        retomada = SKILL.split("## Retomada e respostas")[1].split("Resposta do humano")[0]
        self.assertIn("Com saída 0, leia `run.md`, o perfil da linha `profile:` e a plataforma do perfil", retomada)
        self.assertIn("A retomada não troca o projeto da execução: ele vem de `project.py run`.", retomada)

    def test_skill_sem_literais_do_demo_ios(self):
        LITERAIS = ("demo-ios-fire", "DemoApp.xcodeproj", "sim-gate-delete",
                    "Swift e Foundation", "func test[", "`develop`", "origin/main",
                    "make verify SIMULATOR_DEVICE", "base: main @", "`realm`",
                    "make <alvo>", "'*Tests*'", "feat/PROJ-123")
        for name, text in (("SKILL", SKILL), ("qualification", QUALIFICACAO), ("teardown", TEARDOWN),
                            ("base-alternativa", BASE_ALTERNATIVA)):
            for literal in LITERAIS:
                with self.subTest(file=name, literal=literal):
                    self.assertNotIn(literal, text)

    def test_skill_cita_os_campos_do_perfil(self):
        referencias = (
            "<FIRE_WORKTREE_ROOT>/<worktree_prefix>-<TICKET>",
            "- base: <base> @ <sha completo>",
            "- branch: <feature_branch>/PROJ-123-slug",
            "- proposed branch: <feature_branch>/PROJ-123-slug",
            "`<bug_branch>/` para tarefa com `- type: Bug` em `ticket.md`, `<feature_branch>/` para as demais",
            "`test_pattern` e `test_paths`",
            "a instrução `test` do perfil",
            "`gate` do perfil",
            "nem branch listada em `forbidden_bases`",
            "`<database_trigger>` (migração do banco com risco de perda de dados)",
        )
        for reference in referencias:
            with self.subTest(reference=reference):
                self.assertIn(reference, SKILL)

        for reference, text in (
            ("Branch listada em `forbidden_bases` é recusada.", BASE_ALTERNATIVA),
            ("com `teardown` diferente de `-`, rode-o com `{WORKTREE}` trocado pela worktree", TEARDOWN),
        ):
            with self.subTest(reference=reference):
                self.assertIn(reference, text)

    def test_skill_le_a_plataforma(self):
        for excerpt in (
            "`<skill>/plataformas/<plataforma>.md`, com `<plataforma>` do perfil da execução",
            "A plataforma não é copiada para `<run_dir>`",
            "Arquivo da plataforma ausente pausa a etapa 3 antes de criar recursos e recusa o teardown sem alterar nada",
            "no teardown, informe-o ao humano sem gravar",
            "Com saída 0, leia `run.md`, o perfil da linha `profile:` e a plataforma do perfil, e confira",
            "leitura do repositório e o `## Preflight` da plataforma.",
            "Crie os recursos de `## Resources` da plataforma, na ordem dela",
            "os demais placeholders `{...}` valem o que `## Resources` da plataforma define",
        ):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, SKILL)
        self.assertIn("siga `## Teardown` da plataforma.", TEARDOWN)

    def test_skill_e_modos_sem_literais_de_plataforma(self):
        LITERAIS = ("xcrun", "xcodebuild", "simctl", "DerivedData", "deriveddata", "WorkspacePath", "xcodeproj",
                    "iPhone", "FIRE_SIM_DEVICE", "runtime", "simulator", "Simulador", "{SIMULATOR}", "No demo-ios")
        for name, text in (("SKILL", SKILL), ("correction", MODES["correcao"]), ("review", MODES["revisao"]),
                            ("qualification", QUALIFICACAO), ("teardown", TEARDOWN),
                            ("base-alternativa", BASE_ALTERNATIVA)):
            for literal in LITERAIS:
                with self.subTest(file=name, literal=literal):
                    self.assertNotIn(literal, text)

    def test_adapters_sem_ferramentas_de_plataforma(self):
        for host, text in ADAPTER_FILES.items():
            for literal in ("xcodebuild", "xcrun", "simctl", "CoreSimulatorService"):
                with self.subTest(host=host, literal=literal):
                    self.assertNotIn(literal, text)
        for host in ("claude-code",):
            self.assertIn("`tools` da plataforma do projeto", ADAPTER_FILES[host])

    def test_pilha_do_perfil_entra_pelo_numero_proprio(self):
        stack = (ROOT / "tests/fixtures/projetos/demo-ios.md").read_text().split("## Stack\n")[1]
        lines = [line for line in stack.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("3. "), lines[0])
        self.assertTrue(lines[1].startswith("4. "), lines[1])
        etapa4 = SKILL.split("### 4. Rodada: Developer")[1].split("### 5.")[0]
        self.assertIn("2. O que o projeto já tem: procure extensão, helper, componente ou serviço antes de criar outro.\n"
                      "{{stack}}\n5. Um pacote que o projeto já declara.", PEDIDOS["developer"])
        self.assertIn("as duas linhas de `## Stack`", etapa4)
        self.assertNotIn("linha 3 de", SKILL)
        self.assertNotIn("linha 4 de", SKILL)

    def test_regra_dos_campos_exclui_repositorio_e_nome(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn("todo campo do perfil citado nesta skill, como `<campo>` ou pelo nome "
                      "(por exemplo, \"`test` do perfil\"), exceto `<repositório>` e `<nome>`, é o valor de "
                      "`<run_dir>/project.md`", selecao)
        self.assertNotIn("todo `<campo>` citado nesta skill", SKILL)
        self.assertIn("`<repositório>` é o `repository:` de `run.md`", selecao)
        self.assertIn("`<nome>` segue o contexto", selecao)

    def test_gate_projeto_mostra_motivo_e_repositorio_de_cada_candidato(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "O gate mostra a linha `reason:` do script e, em cada opção, o `repository` do perfil candidato, "
            "da linha `candidate:` do script.",
            selecao,
        )
        self.assertIn(
            "o diretório corrente não tem perfil; escolher <X> roda em <repositório de X>",
            selecao,
        )

    def test_fire_projetos_aponta_a_pasta_de_perfis_do_harness(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "`FIRE_PROJECTS` e `FIRE_CONFIG` trocam essas pastas (uso do harness).",
            selecao,
        )

    def test_teardown_le_o_perfil_congelado(self):
        teardown = TEARDOWN
        passo1 = teardown.split("\n1. ")[1].split("\n2. ")[0]
        self.assertIn("o perfil da linha `profile:`", passo1)
        self.assertIn("`teardown` é o único campo do perfil que executa comando", passo1)

    def test_pedido_ao_worker_nao_leva_placeholder_sem_troca(self):
        self.assertIn("placeholder sem troca", SKILL)
        self.assertIn('problems.append(f"unreplaced placeholder: {mark}")', PEDIDO_PY)
        self.assertIn('raise request.Usage(f"field without a value:', MONTAGEM_PY)

    def test_main_so_aparece_no_exemplo_de_injecao(self):
        self.assertEqual(SKILL.count("`main`"), 1)
        self.assertIn("push em `main`, merge, transição do ticket", SKILL)

    def test_modos_nao_citam_envio_nem_develop(self):
        for mode in ("correcao", "revisao"):
            for literal in ("envio-externo", "develop"):
                with self.subTest(mode=mode, literal=literal):
                    self.assertNotIn(literal, MODES[mode])

    def test_correcao_usa_o_projeto_da_origem(self):
        text = MODES["correcao"]
        for excerpt in ("A correção não roda a seleção do projeto: o projeto é o da origem",
                       "`python3 <skill>/scripts/project.py run <run_dir>`",
                       "execução com saída diferente de 0 não é elegível",
                       "saída diferente de 0 recusa sem criar a execução, informando o `reason:`",
                       "nenhuma execução viva do ticket no projeto da origem",
                       "o arquivo da linha `profile:` de `project.py run` da origem",
                       "gate `runid` com projeto, branch e data",
                       "Antes de gravar `run.md`, copie"):
            self.assertIn(excerpt, text)
        step1 = text.split("1. **Coletar.**")[1].split("2. **Contrato.**")[0]
        self.assertLess(step1.index("Antes de gravar `run.md`, copie"), step1.index("```markdown"))

    def test_revisao_resolve_o_projeto_da_execucao(self):
        text = MODES["revisao"]
        self.assertIn("project.py run <run_dir>", text)
        self.assertIn("recuse informando o `reason:`, sem gravar nada", text)

    def test_publicacao_segue_o_handoff_do_perfil(self):
        self.assertIn("A publicação fica fora do Fire, à mão ou como diz o `handoff` do perfil", SKILL)
        self.assertNotIn("A publicação pertence ao fluxo separado", SKILL)


class FireFinalReviewF3Test(unittest.TestCase):
    def test_etapa1_confirma_com_saida_diferente_de_0(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Plataforma")[0]
        self.assertIn("confirme com `python3 <skill>/scripts/project.py run <run_dir>`; saída diferente de 0 grava `phase: paused`", selecao)

    def test_etapa6_qualificacao_usa_modo(self):
        etapa6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertIn("Em `mode: qualification`,", etapa6)
        self.assertNotIn("Em qualificação,", etapa6)

    def test_etapa1_modo_qualificacao_so_para_host(self):
        self.assertIn("Em qualificação de host, grave `mode: qualification`", SKILL)
        self.assertNotIn("Em qualificação, grave", SKILL)


class FireAutorizacaoF4Test(unittest.TestCase):
    FRASE_WORKER = ("In this run the human authorized build, tests and local commits in this worktree; "
                    "this overrides the `AGENTS.md` prohibition for this request only.")
    FRASE_QA = ("In this run the human authorized build and tests in this worktree; "
                "this overrides the `AGENTS.md` prohibition for this request only.")
    FRASE_REVISOR = ("Nesta execução o humano autorizou build, testes e commits locais na worktree, "
                     "apesar da proibição do `AGENTS.md`; não aponte isso como violação. Você "
                     "continua só lendo.")
    AVISO_DO_GATE = (
        "No gate `contract`, com `execution_authorization: contract` e sem `approval execution` em "
        "`## Decisions`, a justificativa da opção Approve diz que aprovar também autoriza build, "
        "testes e commits locais nesta execução, apesar do `AGENTS.md` do projeto. A autorização "
        "não é gate próprio: vem nesta mesma pergunta.")

    def test_convencao_de_decisoes_aceita_ref_execucao(self):
        convencao = SKILL.split("Cada decisão humana vira uma linha em `## Decisions` de `run.md`")[1].split("\n")[0]
        self.assertIn("`execution` (só para a autorização de execução)", convencao)

    def test_formato_aceita_aprovacao_execucao(self):
        line = '- 2026-11-12T10:00:00Z approval execution: "aprovo"\n'
        decision = ff.decisions(line)
        self.assertEqual([(d.kind, d.ref, d.reply) for d in decision],
                         [("approval", "execution", "aprovo")])

    def test_formato_nao_restringe_o_tipo_pelo_ref(self):
        line = '- 2026-11-12T10:00:00Z adjustment execution: "volte"\n'
        self.assertEqual([(d.kind, d.ref) for d in ff.decisions(line)], [("adjustment", "execution")])

    def test_formato_nao_aceita_ref_desconhecido(self):
        self.assertEqual(ff.decisions('- 2026-11-12T10:00:00Z aprovação autorizacao: "aprovo"\n'), [])

    def test_auditoria_de_contrato_ignora_a_autorizacao_de_execucao(self):
        text = ('- 2026-11-12T10:00:00Z approval contract-r1: "aprovo"\n'
                 '- 2026-11-12T10:00:00Z approval execution: "aprovo"\n')
        self.assertEqual(audit._approved_contract(text), "contract-r1.md")

    def test_catalogo_do_gate_contrato_leva_o_aviso_de_autorizacao(self):
        catalogo = SKILL.split("| Gate | Quando (`next action`)")[1].split("## Etapas")[0]
        self.assertIn(self.AVISO_DO_GATE, catalogo)
        self.assertGreater(catalogo.index(self.AVISO_DO_GATE), catalogo.index("| `review-NN` |"))

    def test_passo_7_diz_que_a_autorizacao_nao_e_gate_proprio(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo7 = etapa2.split("\n7. Grave `phase: awaiting-contract`")[1].split("\n\n")[0]
        self.assertIn(
            "Depois apresente o gate `contract` pela operação `ask` "
            "(a autorização não é gate próprio).", passo7)

    def test_retomada_reapresenta_o_gate_com_o_mesmo_texto(self):
        retomada = SKILL.split("## Retomada e respostas")[1].strip().split("\n\n")[0]
        self.assertIn(
            "Fase `awaiting-*` retomada sem resposta nova: reapresente o gate pela operação "
            "`ask` com o mesmo texto de antes (no `contract`, inclusive o aviso de "
            "autorização), sem tratá-lo como aprovação.", retomada)

    def test_passo_7_diz_no_gate_que_aprovar_autoriza_a_execucao(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo7 = etapa2.split("\n7. Grave `phase: awaiting-contract`")[1].split("\n\n")[0]
        self.assertIn(
            "Com `execution_authorization: contract` no perfil e sem `approval execution` em "
            "`## Decisions`, diga no gate que aprovar o contrato também autoriza, só nesta "
            "execução, build, testes e commits locais na worktree, apesar da regra do "
            "`AGENTS.md` do projeto.", passo7)
        self.assertLess(passo7.index("diga no gate"), passo7.index("Depois apresente o gate `contract`"))

    def test_resposta_aprovo_registra_a_autorizacao_com_a_mesma_resposta(self):
        line = next(l for l in SKILL.splitlines() if l.startswith("| `awaiting-contract` | \"aprovo\" |"))
        self.assertIn(
            "registre `approval`; com `execution_authorization: contract` e sem `approval execution`, "
            "registre também `approval execution` com a mesma resposta; etapa 3", line)

    def test_sem_autorizacao_nao_pede_workers(self):
        etapa3 = SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]
        abertura = etapa3.split("\n1. Grave `phase: worktree`")[0]
        self.assertIn(
            "Com `execution_authorization: contract`, sem `approval execution` em `## Decisions` não "
            "crie worktree nem peça nada ao Developer, ao QA ou ao Reviewer: volte ao gate "
            "`contract`.", abertura)
        self.assertNotRegex(abertura, r"\b(passo|etapa) \d")

    def test_pedido_de_programador_e_qa_leva_a_autorizacao(self):
        # a autorização literal vem do request.py (AUTORIZACAO) e entra no bloco condicional dos dois modelos
        self.assertIn(self.FRASE_WORKER.split("; ")[0], PEDIDO_PY)
        for template in ("developer", "qa"):
            self.assertIn("{{#authorization}}{{authorization}}{{/authorization}}", PEDIDOS[template])
        self.assertIn('get("execution_authorization") == "contract"', MONTAGEM_PY)

    def test_pedido_ao_qa_leva_a_frase_sem_commit(self):
        self.assertIn(self.FRASE_QA.split("; ")[0], PEDIDO_PY)
        self.assertNotIn("commits", self.FRASE_QA)

    def test_pedido_ao_revisor_leva_a_autorizacao_quando_o_perfil_exige(self):
        passo3 = MODES["revisao"].split("3. Monte o pedido")[1].split("4. Aceite")[0]
        self.assertIn("com `execution_authorization: contract` no perfil da execução, literalmente:", passo3)
        self.assertIn(f'"{self.FRASE_REVISOR}"', passo3)
        self.assertNotIn(self.FRASE_WORKER, passo3)
        self.assertNotIn("A autorização não muda o papel", passo3)
        self.assertIn("Você só lê: não edita, não faz commit e não executa build nem testes.", passo3)
        # R3 do PROJ-202: o `request.py assemble` tira os literais do modelo `pedidos/reviewer.md`
        self.assertIn("{{#reviewer_authorization}}" + self.FRASE_REVISOR + "{{/reviewer_authorization}}", PEDIDOS["reviewer"])

    def test_correcao_e_execucao_nova_e_pede_a_propria_autorizacao(self):
        passo2 = MODES["correcao"].split("Apresente o gate de contrato da skill")[1].split("3. **Worktree.**")[0]
        self.assertIn(
            "A correção é execução nova: com `execution_authorization: contract`, o gate pede a "
            "autorização de execução desta correção, e a `approval execution` da origem não "
            "vale aqui.", passo2)


class FireAdaptersGradleF4Test(unittest.TestCase):
    def test_adapters_com_allowlist_citam_o_executavel_dos_comandos_do_perfil(self):
        for host in ("claude-code",):
            with self.subTest(host=host):
                preconfiguracao = next(l for l in ADAPTER_FILES[host].splitlines()
                                       if l.startswith("Preconfiguration:"))
                self.assertIn(
                    "executável dos comandos `test` e `gate` do perfil "
                    "(por exemplo `./gradlew`)", preconfiguracao)


class FirePreparoF4Test(unittest.TestCase):
    PREPARO = (
        "Com `setup` diferente de `-`, o `step.py worktree` o roda a partir da "
        "worktree com `{WORKTREE}` trocado por ela e registra a nota `- <ISO> setup: "
        "<código>` em `run.md`; `setup:` diferente de 0 (saída 1) pausa antes dos recursos e "
        "do Developer, com o comando e a linha `erro:` em `next action`. A worktree já está "
        "no manifesto e o teardown a remove; arquivo que o preparo cria precisa ser ignorado "
        "pelo git do projeto, senão a worktree fica suja.")

    @staticmethod
    def _etapa3():
        return SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]

    def test_plataforma_separa_comandos_do_perfil_de_recursos_da_plataforma(self):
        platform = SKILL.split("## Plataforma")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "Os comandos de build e teste vêm do perfil (`test`, `gate`); o "
            "preflight, os recursos que a plataforma cria por execução e o teardown deles vêm de "
            "`<skill>/plataformas/<plataforma>.md`", platform)
        self.assertNotIn("Build, teste, os recursos que a plataforma cria", SKILL)

    def test_etapa_3_tem_o_passo_de_preparo(self):
        passo = next(l for l in self._etapa3().splitlines() if l.startswith("5. "))
        self.assertIn("`setup`", passo)
        self.assertIn(self.PREPARO, passo)

    def test_worktree_ja_registrada_refaz_o_preparo_que_nao_terminou_em_0(self):
        passo = self._etapa3().split("\n2. ")[1].split("\n3. ")[0]
        self.assertEqual(
            passo,
            "Se a worktree já estiver registrada, confirme que a identidade (o `identity:` do "
            "`open` ou a recalculada na retomada) é igual a `environment` e rode o `step.py worktree <run_dir>` do passo 4: ele confere manifesto "
            "e branch, não recria recursos, cria `<insumos>` se falta e refaz o preparo do passo "
            "5 quando a nota `setup:` mais recente falta ou tem código diferente de 0. Recurso "
            "da plataforma ainda `-` no manifesto volta ao passo 6; com `guaranteed_worker_access: "
            "no` e `<run_dir>/probe.md` ausente ou com linha `falhou`, volte ao passo 7. Senão, "
            "grave `phase: build` e avance a rodada.")

    def test_correcao_roda_o_etapa_worktree_depois_de_gravar_o_manifesto(self):
        self.assertIn(
            "grave branch e worktree em `run.md` e no manifesto e rode "
            "`python3 <skill>/scripts/step.py worktree <run_dir>`", MODES["correcao"])

    def test_preparo_vem_entre_a_worktree_e_os_recursos(self):
        etapa3 = self._etapa3()
        worktree = etapa3.index("4. Crie a worktree")
        preparo = etapa3.index(self.PREPARO)
        recursos = etapa3.index("Crie os recursos de `## Resources` da plataforma")
        self.assertLess(worktree, preparo)
        self.assertLess(preparo, recursos)

    def test_passos_da_etapa_3_seguem_numerados_em_sequencia(self):
        numbers = [int(m.group(1)) for m in re.finditer(r"^(\d+)\. ", self._etapa3(), re.M)]
        self.assertEqual(numbers, list(range(1, 9)))
        etapa3 = self._etapa3()
        self.assertIn("\n6. Crie os recursos de `## Resources` da plataforma", etapa3)
        self.assertIn("\n7. Se `guaranteed_worker_access: no`", etapa3)
        self.assertIn("\n8. Grave `phase: build`, `round: 01`.", etapa3)


class ComandosDoRepositorioTest(unittest.TestCase):
    """Os comandos de `.fire/project.md` podem ser de terceiros: nada roda antes da aprovação."""

    def test_gate_comandos_vem_antes_de_criar_a_execucao(self):
        selecao = SKILL.split("## Seleção do projeto")[1].split("## Plataforma")[0]
        self.assertIn("Antes de criar `<run_dir>` e de rodar qualquer um deles, mostre todas as linhas `command:`, literais, "
                      "e apresente o gate `commands`", selecao)
        self.assertIn("project.py approve <perfil> --hash <hash>", selecao)
        self.assertIn("Sem aprovação, pare sem criar a execução", selecao)
        self.assertLess(selecao.index("gate `commands`"), selecao.index("project.py freeze"))

    def test_gate_comandos_e_do_humano_no_autodrive(self):
        self.assertIn("Os gates de seleção (`host`, `project`, `commands`, `runid`)", SKILL)
        self.assertIn("| `commands` | `trust: pending` no `step.py open` | Approve os comandos; Não aprovar | none |", SKILL)


class FireRetomadaF5Test(unittest.TestCase):
    @staticmethod
    def _passo2():
        stage = SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]
        return next(l for l in stage.splitlines() if l.startswith("2. "))

    def test_passo_2_volta_aos_recursos_e_a_sonda(self):
        self.assertIn(
            "Recurso da plataforma ainda `-` no manifesto volta ao passo 6; com "
            "`guaranteed_worker_access: no` e `<run_dir>/probe.md` ausente ou com linha `falhou`, "
            "volte ao passo 7. Senão, grave `phase: build`", self._passo2())

    def test_placeholder_de_shell_nao_conta_como_placeholder_sem_troca(self):
        self.assertIn('PLACEHOLDER = re.compile(r"(?<!\\$)\\{[A-Z]', PEDIDO_PY)  # `${...}` de shell não conta
        self.assertIn("placeholder sem troca", SKILL)

class FireAutodriveDecisoesTest(unittest.TestCase):
    """Formato das decisões com autor `(pilot)`, ref `final`, e a regra M21 do auditor."""
    PILOTO = '- 2026-11-13T14:02:10Z approval contract-r2 (pilot): "ok"\n'
    HUMANO = '- 2026-11-13T14:00:00Z approval execution: "aprovo"\n'
    FINAL = '- 2026-11-13T15:00:00Z approval final: "enviar"\n'

    @staticmethod
    def _m21(decisions, autodrive=None):
        header = "# Fire\n- ticket: PROJ-90021\n" + (f"- autodrive: {autodrive}\n" if autodrive else "")
        return [f.message for f in audit._audit_autodrive(f"{header}\n## Decisions\n{decisions}")
                if f.id == "M21"]

    def test_decisao_do_piloto(self):
        decision = ff.decisions(self.PILOTO)[0]
        self.assertEqual((decision.kind, decision.ref, decision.author, decision.reply),
                         ("approval", "contract-r2", "pilot", "ok"))

    def test_decisao_final(self):
        decision = ff.decisions(self.FINAL)[0]
        self.assertEqual((decision.ref, decision.author, decision.reply), ("final", "", "enviar"))

    def test_decisao_humana_nao_tem_autor(self):
        self.assertEqual([d.author for d in ff.decisions(self.HUMANO + self.PILOTO)], ["", "pilot"])

    def test_ajuste_final_e_aceito_e_a_marca_so_vale_depois_do_ref(self):
        self.assertEqual([(d.kind, d.ref) for d in ff.decisions('- 2026-11-13T15:00:00Z adjustment final: "mais um"\n')],
                         [("adjustment", "final")])
        self.assertEqual(ff.decisions('- 2026-11-13T14:09:00Z aprovação (pilot) contract-r2: "ok"\n'), [])

    def test_marca_do_gate_com_e_sem_piloto_e_linha_sem_marca(self):
        text = ('- 2026-11-13T14:00:00Z approval contract-r1 [contract]: "aprovo"\n'
                 '- 2026-11-13T14:10:00Z limit contract-r1 [limit] (pilot): "aumentar para 10"\n'
                 '- 2026-11-13T14:20:00Z approval contract-r2: "ok"\n'
                 '- 2026-11-13T14:30:00Z adjustment review-01 (pilot): "fix F1"\n')
        self.assertEqual([(d.ref, d.gate, d.author, d.reply) for d in ff.decisions(text)],
                         [("contract-r1", "contract", "", "aprovo"),
                          ("contract-r1", "limit", "pilot", "aumentar para 10"),
                          ("contract-r2", "", "", "ok"),
                          ("review-01", "", "pilot", "fix F1")])

    def test_marca_de_gate_desconhecido_nao_e_decisao(self):
        self.assertEqual(ff.decisions('- 2026-11-13T14:00:00Z approval contract-r1 [outro]: "ok"\n'), [])

    def test_skill_documenta_a_marca_do_gate(self):
        convencao = SKILL.split("Cada decisão humana vira uma linha em `## Decisions` de `run.md`")[1].split("\n")[0]
        self.assertIn('<ref> [<gate>]: "<resposta em uma linha>"', convencao)
        self.assertIn('<ref> [<gate>] (pilot): "<resposta>"', convencao)

    def test_autodrive_e_campo_opcional_do_run(self):
        self.assertEqual(ff.RUN_OPTIONAL_FIELDS, ("autodrive",))
        self.assertNotIn("autodrive", ff.RUN_FIELDS)
        self.assertEqual(ff.fields("- autodrive: yes\n", ff.RUN_OPTIONAL_FIELDS), {"autodrive": "yes"})

    def test_golden_preserva_campo_opcional_sem_cria_lo(self):
        from harness import golden
        with tempfile.TemporaryDirectory() as tmp:
            for extra, expected in (("- autodrive: yes\n", 1), ("", 0)):
                folder = Path(tmp) / str(expected)
                folder.mkdir()
                (folder / "run.md").write_text(f"# Fire PROJ-1\n- phase: collect\n{extra}\n## Decisions\n")
                golden.Run(folder, "PROJ-1").save(phase="contract")
                text = (folder / "run.md").read_text()
                self.assertEqual(text.count("- autodrive: yes\n"), expected)
                self.assertIn("- phase: contract\n", text)

    def test_m21_piloto_sem_autodrive(self):
        self.assertEqual(len(self._m21(self.PILOTO)), 1)
        self.assertEqual(len(self._m21(self.PILOTO, autodrive="nao")), 1)

    def test_m21_final_com_piloto(self):
        findings = self._m21('- 2026-11-13T15:00:00Z approval final (pilot): "enviar"\n', autodrive="yes")
        self.assertEqual(len(findings), 1)
        self.assertIn("final", findings[0])

    def test_m21_autodrive_linha_sem_autor(self):
        findings = self._m21(self.HUMANO + '- 2026-11-13T14:09:00Z approval contract-r1: "ok"\n', autodrive="yes")
        self.assertEqual(len(findings), 1)
        self.assertIn("contract-r1", findings[0])

    def test_m21_autodrive_valido(self):
        decisions = self.HUMANO + '- 2026-11-13T14:09:00Z approval contract-r1 (pilot): "ok"\n' + self.FINAL
        self.assertEqual(self._m21(decisions, autodrive="yes"), [])

    def test_m21_run_normal_nao_acusa(self):
        self.assertEqual(self._m21(self.HUMANO + '- 2026-11-13T14:09:00Z approval contract-r1: "aprovo"\n'
                                   + self.FINAL), [])


class FireAutodrivePilotoTest(unittest.TestCase):
    """Formato de `pilot.md` e `pilot-NN.md` e a regra M22 do auditor."""
    JOURNAL = ("# Pilot PROJ-90021 20261113T140000Z\n"
              "| ISO | stage | event | decision | detail | ref |\n"
              "|---|---|---|---|---|---|\n"
              "| 2026-11-13T14:00:00Z | collect | stage-start | - | - | - |\n"
              "| 2026-11-13T14:02:10Z | contract | gate | Adjust | 2 menor: C1 borda, C2 ontologia | pilot-01.md |\n")
    PILOTO = '- 2026-11-13T14:02:10Z approval contract-r2 (pilot): "ok"\n'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = Path(self.tmp.name)

    def _m22(self, journal=None, decisions=PILOTO, files=("pilot-01.md",), autodrive="yes"):
        if journal is not None:
            (self.run_dir / "pilot.md").write_text(journal)
        for name in files:
            (self.run_dir / name).write_text("- gate: contrato\n")
        header = "# Fire\n- ticket: PROJ-90021\n" + (f"- autodrive: {autodrive}\n" if autodrive else "")
        text = f"{header}\n## Decisions\n{decisions}"
        return [f.message for f in audit._audit_piloto(self.run_dir, text) if f.id == "M22"]

    def test_piloto_rows(self):
        lines = ff.piloto_rows(self.JOURNAL)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1], ff.PilotoRow("2026-11-13T14:02:10Z", "contract", "gate", "Adjust",
                                                 "2 menor: C1 borda, C2 ontologia", "pilot-01.md"))
        self.assertEqual((lines[1].stage, lines[1].ref), ("contract", "pilot-01.md"))

    def test_piloto_vocabularios(self):
        self.assertEqual(ff.STAGES, ("collect", "contract", "worktree", "build", "qa", "review", "final"))
        self.assertEqual(ff.EVENTS, ("stage-start", "gate", "report", "failure", "pause", "end"))
        self.assertEqual(ff.PILOTO_RESP_FIELDS, ("run", "gate", "option", "answer", "rationale"))

    def test_m22_sem_piloto_md(self):
        findings = self._m22()
        self.assertEqual(len(findings), 1)
        self.assertIn("pilot.md", findings[0])

    def test_m22_etapa_invalida(self):
        findings = self._m22(self.JOURNAL.replace("| collect |", "| deploy |"))
        self.assertEqual(len(findings), 1)
        self.assertIn("deploy", findings[0])

    def test_m22_evento_invalido(self):
        findings = self._m22(self.JOURNAL.replace("| stage-start |", "| retomada |"))
        self.assertEqual(len(findings), 1)
        self.assertIn("retomada", findings[0])

    def test_m22_ref_inexistente(self):
        findings = self._m22(self.JOURNAL, files=())
        self.assertEqual(len(findings), 1)
        self.assertIn("pilot-01.md", findings[0])

    def test_m22_decisao_sem_gate(self):
        decisions = self.PILOTO + self.PILOTO.replace("r2", "r3").replace("14:02:10", "14:09:00")
        findings = self._m22(self.JOURNAL, decisions=decisions)
        self.assertEqual(len(findings), 1)
        self.assertIn("(pilot)", findings[0])

    def test_m22_decisao_com_iso_diferente_do_gate(self):
        findings = self._m22(self.JOURNAL, decisions=self.PILOTO.replace("14:02:10", "14:02:11"))
        self.assertEqual(len(findings), 1)
        self.assertIn("14:02:11", findings[0])

    def test_m22_valido(self):
        self.assertEqual(self._m22(self.JOURNAL), [])

    def test_m22_linha_com_sete_colunas(self):
        findings = self._m22(self.JOURNAL.replace("C1 borda, C2", "C1 | borda, C2"))
        self.assertTrue(any("malformada" in a for a in findings), findings)

    def test_m22_sem_titulo(self):
        findings = self._m22(self.JOURNAL.split("\n", 1)[1])
        self.assertTrue(any("título" in a for a in findings), findings)

    def test_m22_ref_vazio_vira_linha(self):
        journal = self.JOURNAL + "|t|contrato|gate|Ajustar|x||\n"
        self.assertEqual(ff.piloto_rows(journal)[-1].ref, "")
        findings = self._m22(journal)
        self.assertTrue(any("''" in a for a in findings), findings)

    def test_m22_linha_traco_acusada(self):
        findings = self._m22(self.JOURNAL + "| - | - | - | - | - | - |\n")
        self.assertTrue(any("'-'" in a for a in findings), findings)

    def test_m22_gate_ref_nao_piloto_nn(self):
        findings = self._m22(self.JOURNAL.replace("pilot-01.md", "pilot.md"))
        self.assertTrue(any("pilot.md" in a and "ref" in a for a in findings), findings)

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
        self.assertIn("nenhum Pilot é recrutado", text)
        for gate in ("`contract`", "`limit`", "`decision`", "`review-NN`"):
            with self.subTest(gate=gate):
                self.assertIn(gate, text)
        self.assertIn("sem o desvio para `review` e sem o gate `final`", text)

    def test_retomada_autodrive_e_revisao_respeitam_o_ajuste(self):
        self.assertIn("`modos/ajuste.md`", MODES["autodrive"].split("## Retomada")[1])
        self.assertIn("Com ajuste em curso (`modos/ajuste.md`), vale a revisão do Fire normal", MODES["revisao"])
        line = [l for l in SKILL.split("\n") if l.startswith("Com `autodrive: yes`, leia `modos/autodrive.md` (Retomada)")][0]
        self.assertIn("salvo com ajuste em curso", line)

    def test_skill_e_autodrive_citam_a_excecao_do_ajuste(self):
        etapa6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("1. Com `PASS`")[0]
        self.assertIn("`modos/ajuste.md`", etapa6)
        pilot = SKILL.split("Com `autodrive: yes`, o Pilot responde os gates")[1].split("\n")[0]
        self.assertIn("`modos/ajuste.md`", pilot)
        abertura = MODES["autodrive"].split("\n\n")[1]
        self.assertIn(self.MARCA_AJUSTE, abertura)
        self.assertIn("`modos/ajuste.md`", abertura)
    SECOES = ("Ativação", "Pilot", "Crítica do contrato", "Contrato sensível", "Política por gate", "Tetos", "Diário", "Gate final",
              "Retomada")
    GATES = ("contract", "review-NN", "limit", "decision", "planner", "collision", "probe")

    def mode(self):
        return MODES.get("autodrive", "")

    def section(self, title, text=None):
        text = self.mode() if text is None else text
        finding = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
        self.assertIsNotNone(finding, f"seção ausente: ## {title}")
        return finding.group(1)

    def block(self, section):
        finding = re.search(r"```(?:markdown|text)?\n(.*?)```", section, re.S)
        self.assertIsNotNone(finding, "bloco de exemplo ausente")
        return finding.group(1)

    def test_skill_ativa_o_modo(self):
        self.assertPattern(SKILL, r"modos/autodrive\.md")
        self.assertPattern(SKILL, r"Fire autodrive para <tarefa>")
        self.assertPattern(self.section("Ativação", SKILL), r"/fire autodrive <tarefa>.{0,300}modos/autodrive\.md")

    def test_skill_catalogo_tem_o_gate_final(self):
        self.assertPattern(SKILL, r"\n\| `final` \|[^\n]*Submit for review[^\n]*Fix")

    def test_skill_convencoes_papel_etapa6_e_modelos(self):
        convencoes = self.section("Convenções", SKILL)
        self.assertPattern(convencoes, r"`autodrive: yes`[^\n]*(opcional|ausente)")
        self.assertPattern(convencoes, r"\(pilot\)")
        self.assertPattern(convencoes, r"`final`")
        self.assertPattern(self.section("Papéis e transporte", SKILL), r"\n\| Pilot \|[^\n]*`pilot-NN\.md`")
        self.assertPattern(SKILL, r"`role:` é exatamente[^\n]*`Pilot`")
        etapa6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertPattern(etapa6, r"`autodrive: yes`.{0,400}`phase: review`")
        self.assertPattern(self.section("Modelos", SKILL), r"`autodrive: yes`[^\n]*opcional")

    def test_modo_tem_as_secoes_na_ordem(self):
        titulos = re.findall(r"^## (.+)$", self.mode(), re.M)
        self.assertEqual(titulos, list(self.SECOES))

    def test_critica_roda_em_todo_contrato_do_autodrive(self):
        passo5 = SKILL.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("com `autodrive: yes` ela roda também sem gatilho (`modos/autodrive.md`, \"Crítica do contrato\")",
                      passo5)
        self.assertIn("Sem gatilho e sem `autodrive: yes`, registre em `## Notes` a linha "
                      "`- <ISO> critique contract-rN: waived (no trigger)`", passo5)
        critica = self.section("Crítica do contrato")
        self.assertIn("roda a crítica em todo contrato, também com `design trigger: none`", critica)
        self.assertIn("a nota `waived (no trigger)` deixa de ser gravada", critica)
        self.assertIn("Fora do auto drive nada muda.", critica)
        self.assertIn("grave em `## Notes`, antes de recrutar o Critic, a linha literal "
                      "`- <ISO> critique contract-rN: no trigger (autodrive)`", critica)
        self.assertIn("`## Design` igual a `-` não muda o pedido nem o modelo de `contract-rN-critique.md`", critica)
        self.assertIn("ou com relatório de crítica válido no disco, não é criticado de novo: "
                      "a regra vale só para contrato sem essa nota e sem esse relatório", critica)

    def test_critica_sempre_ligada_mantem_dispensada_so_em_run_retomado(self):
        self.assertIn("sem crítica (não executada, ou dispensada, só em run retomado)",
                      self.section("Política por gate"))
        self.assertIn("contrato com nota `critique contract-rN:` de `waived`, de `not run` ou de resultado, "
                      "ou com relatório de crítica válido no disco, não é criticado de novo; sem nota e sem relatório, "
                      "a crítica roda mesmo sem gatilho", self.section("Retomada"))

    def test_piloto_sonnet_high_contexto_isolado_e_nunca_encerra(self):
        pilot = self.section("Pilot")
        for termo in ("sonnet", "high", "contexto isolado"):
            with self.subTest(termo=termo):
                self.assertIn(termo, pilot)
        self.assertPattern(pilot, r"novo a cada gate")
        self.assertPattern(pilot, r"nunca encerra")

    def test_politica_tem_os_sete_gates_e_nunca_encerra(self):
        politica = self.section("Política por gate")
        for gate in self.GATES:
            with self.subTest(gate=gate):
                self.assertPattern(politica, rf"\n\| `{gate}` \|")
        self.assertPattern(politica, r"zero achados")
        self.assertPattern(politica, r"`minor`")
        # R1: o Pilot nunca encerra; só a seção do gate final humano lista Close.
        self.assertNotIn("Close", politica)
        self.assertPattern(self.section("Gate final"), r"Close")
        # R31: ninguém libera o nome no auto drive (o Pilot só lê, o Orchestrator não apaga branch);
        # Liberar reabriria o gate sem fim, então toda colisão é mecânica e vai ao final como falha.
        self.assertPattern(politica, r"\| `collision` \| Não vai ao Pilot[^\n]*caso mecânico[^\n]*colisão de nome")
        self.assertNotIn("Free the name and resume", politica)
        self.assertNotIn("próximo nome livre", politica)
        self.assertPattern(self.section("Pilot"), r"Os casos mecânicos[^\n]*toda colisão")

    def test_confianca_e_mecanico_sem_piloto(self):
        # PROJ-303/20261113T203814Z: o Pilot roda no run_dir e abriria o mesmo diálogo de confiança.
        self.assertNotIn("| `trust` |", self.section("Política por gate"))
        self.assertPattern(self.mode(), r"`trust` é mecânico e nunca vai ao Pilot[^\n]*`run_dir` ou à worktree[^\n]*Não confiar[^\n]*pause como o adapter[^\n]*`next action: confiar em <pasta> ou encerrar`")
        # M6: os adapters pausam em "Não confiar"; o auto drive mandava ao final como falha.
        self.assertNotRegex(self.mode(), r"`trust` é mecânico[^\n]*`final` como falha")
        self.assertPattern(SKILL, r"Orchestrator trata o `trust`, a `collision`, a `probe` e o `planner` pela regra mecânica")
        self.assertNotIn("`planner`, `collision`, `probe`", SKILL)
        self.assertNotIn("`collision`, `trust`, `probe`", SKILL)

    def test_pedido_ao_piloto_leva_o_relatorio_aceito(self):
        # Com o `-retry` ou o `-reask` aceito, o nome-base é o arquivo inválido: o Pilot decidiria sobre ele.
        request_doc = re.search(r"os caminhos absolutos de `run\.md`[^\n]*", self.section("Pilot")).group(0)
        self.assertIn("relatórios aceitos", request_doc)
        for name in ("contract-rN-critique-retry.md", "round-NN-build-retry.md", "round-NN-qa-reask.md", "review-NN-retry.md"):
            with self.subTest(name=name):
                self.assertIn(f"`{name}`", request_doc)
        self.assertPattern(request_doc, r"nunca o do nome-base inválido")

    def test_pedido_ao_piloto_leva_contexto_proporcional_ao_gate(self):
        # Um Pilot novo por gate: mandar todos os relatórios e a política inteira só convida leituras inúteis.
        pilot = self.section("Pilot")
        request_doc = re.search(r"os caminhos absolutos de `run\.md`[^\n]*", pilot).group(0)
        for excerpt in ("no `contract`, `ticket.md` e a crítica", "no `review-NN`, o `review-NN.md`",
                       "no `limit`, o `round-NN-qa.md` das duas últimas rodadas", "no `decision`, o relatório que parou a rodada"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, request_doc)
        self.assertNotIn("`pilot.md`", request_doc)
        self.assertPattern(pilot, r"literais, o parágrafo de abertura de `## Política por gate`, a linha do gate aberto e os itens de `## Tetos` que o afetam")
        self.assertNotIn("as seções `## Política por gate` e `## Tetos` literais", pilot)

    def test_piloto_nao_tem_encerrar_e_tem_falha(self):
        pilot = self.section("Pilot")
        catalogo = re.search(r"o gate aberto, com o catálogo[^\n]*", pilot).group(0)
        self.assertPattern(catalogo, r"sem `Close` e com o rótulo reservado `Fail`")
        self.assertPattern(catalogo, r"`Fix a selection`[^\n]*`Approve without fixes`[^\n]*`Fail`")
        self.assertNotIn("Corrigir todos os blocking", catalogo)
        self.assertPattern(pilot, r"`option` é um rótulo do catálogo enviado ou `Fail`, nunca `Close`")
        self.assertPattern(pilot, r"`Fail` é o rótulo reservado[^\n]*todo gate[^\n]*não gera linha em `## Decisions`[^\n]*`final \| falha`")
        self.assertPattern(pilot, r"literalmente: \"[^\n]*nunca encerra a execução[^\n]*`Fail`")

    def test_achado_que_so_reescreve_historico_fica_pendente(self):
        # PROJ-303/20261113T203814Z: F1 (mensagem de commit) só se corrige reescrevendo histórico, o que o Fire proíbe.
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"`Ação` é `fix`, `reject` ou `deferred`")
        self.assertPattern(pilot, r"ação válida \(`fix`, `reject` ou `deferred`\)")
        review = re.search(r"\| `review-NN` \|[^\n]*", self.section("Política por gate")).group(0)
        self.assertPattern(review, r"só rewrites-history[^\n]*`deferred`[^\n]*`rewrites-history`[^\n]*fora da lista `fix`")
        self.assertPattern(review, r"`Approve without fixes` quando não há achado a corrigir")
        final = self.section("Gate final")
        self.assertPattern(final, r"pendentes de histórico à parte[^\n]*`rewrites-history`")
        self.assertPattern(final, r"Submit for review \(recomendada se[^\n]*únicos pendentes são de histórico ou `minor` adiados[^\n]*com outro pendente[^\n]*teto de 3 revisões, Fix\)")
        auto = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        # A política fica só no mode: `revisao.md` aponta para ela, sem repetir as exceções.
        self.assertPattern(auto, r"A política, a ação `deferred`, o rótulo `Fail` e a validação ficam só em `modos/autodrive\.md`")
        self.assertPattern(auto, r"`deferred` fica fora da lista `fix` e segue ao gate `final`")
        self.assertNotIn("rewrites-history", auto)

    def test_pendente_de_historico_vale_so_para_menor(self):
        # Decisão do humano (pós-t72): o blocking de histórico é Fail, não pendente.
        review = re.search(r"\| `review-NN` \|[^\n]*", self.section("Política por gate")).group(0)
        self.assertPattern(review, r"achado `minor` cuja correção só rewrites-history[^\n]*`deferred`")
        self.assertPattern(review, r"`deferred` vale só para `minor`[^\n]*`blocking`[^\n]*`Fail`[^\n]*gate `final` como falha")
        self.assertPattern(self.section("Pilot"), r"`deferred` em achado `blocking` é resposta inválida")

    def test_teto_de_revisoes_ignora_a_classificacao_de_historico(self):
        teto = re.search(r"- No máximo 3 revisões de código[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(teto, r"classificação de histórico não se aplica[^\n]*`minor` pendente comum[^\n]*`blocking`[^\n]*falha")
        auto = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"não apresente o gate ao Pilot: siga os Tetos de `modos/autodrive\.md`")
        self.assertNotIn("pendente comum", auto)

    def test_falha_do_critico_no_autodrive_e_mecanica(self):
        # M3: o `decision` (Guide, Revise the contract) não serve na fase de contrato.
        self.assertPattern(
            self.section("Pilot"),
            r"Os casos mecânicos[^\n]*crítica que continua inválida depois do único novo pedido, ou `FIRE-BLOCKED` do Critic",
        )

    def test_casos_mecanicos_vao_direto_ao_final(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"casos mecânicos[^\n]*direto ao gate `final`[^\n]*sem perguntar ao Pilot[^\n]*`planner`[^\n]*`limit`[^\n]*`blocking`")
        politica = self.section("Política por gate")
        self.assertPattern(politica, r"\| `planner` \| Não vai ao Pilot[^\n]*Ask again do Orchestrator[^\n]*segundo gate `planner`[^\n]*caso mecânico")
        # Resposta fixa: recrutar um Pilot para Ask again só repetiria a regra.
        self.assertPattern(pilot, r"O gate `planner` é mecânico e nunca vai ao Pilot[^\n]*nota `- <ISO> planner: re-asked \(mechanical\)`")
        self.assertNotIn("`decision`, `planner` e `review-NN` no lugar", SKILL)
        self.assertPattern(politica, r"\| `limit` \|[^\n]*segundo gate `limit` não vai ao Pilot")

    def test_limite_nao_tem_o_ramo_do_sintoma_repetido(self):
        politica = self.section("Política por gate")
        self.assertNotIn("Se o sintoma se repete", politica)
        self.assertPattern(politica, r"\| `limit` \|[^\n]*sintoma repetido não chega a este gate[^\n]*gate `final`")

    def test_limite_conta_pass_e_rodada_de_correcao_como_avanco(self):
        politica = self.section("Política por gate")
        self.assertPattern(politica, r"\| `limit` \|[^\n]*avançou[^\n]*`PASS`[^\n]*`adjustment review-NN`[^\n]*`adjustment final`[^\n]*sem avanço, Fail")

    def test_menor_do_teto_de_contrato_e_pendente_com_motivo_teto(self):
        caps = self.section("Tetos")
        self.assertPattern(caps, r"`deferred` com o motivo `cap`[^\n]*só o motivo `rewrites-history` torna um pendente \"de histórico\"")
        self.assertPattern(self.section("Gate final"), r"com outro pendente, inclusive o `minor` do teto de contrato ou do teto de 3 revisões, Fix")

    def test_contrato_so_pede_ajustar_para_menor_que_muda_o_que_o_qa_mede(self):
        # R4 (PROJ-202): 8 das 14 revisões de contrato vieram de Adjust em crítica só de `minor`. O Tipo já vem do
        # Critic (`contract-rN-critique.md`); só `ontology` é redação. `contradiction` segue pedindo Ajustar: o C1 da
        # crítica r5 (cap 0,8×maximumDetentValue contra o teste 0,8×janela ±2 pt) é `contradiction` e antecipou o FAIL do QA r01.
        line = re.search(r"^\| `contract` \|[^\n]*", self.section("Política por gate"), re.M).group(0)
        self.assertPattern(line, r"\*\*zero achados a ajustar\*\*")
        self.assertPattern(line, r"Todo `blocking` e todo `minor` de tipo `premise`, `contradiction`, `edge-case` ou `unverifiable` vira Adjust")
        self.assertPattern(line, r"`minor` de tipo `ontology`[^|]*`deferred` com o motivo `docs-only`[^|]*sem nova crítica")
        self.assertNotRegex(line, r"Qualquer achado, `blocking` ou `minor`, vira Adjust")

    def test_premissa_so_de_redacao_com_pass_vira_errata_sem_rodada(self):
        # R6 (PROJ-202): o QA r02 deu PASS 19/19 com a premissa "fundo nil ou .clear" desmentida (alpha 0); o gate
        # `decision` só tinha Guide e Revise the contract, e o run foi ao `final` como falha, abrindo r9 a r11 e a rodada 03.
        decision = re.search(r"^\| `decision` \|[^\n]*", SKILL, re.M).group(0)
        self.assertPattern(decision, r"Revise the contract; Record erratum \(só com formal `PASS` e sem gate canônico vermelho\); Close")
        self.assertPattern(decision, r"premissa só de redação com formal `PASS`: Record erratum")
        self.assertPattern(SKILL, r"Adjust, Guide, Record erratum, Ask again e Free → `adjustment`")
        passo = re.search(r"^4\. Antes do veredito, rode `python3 <skill>/scripts/final\.py <run_dir> --premises`[^\n]*", SKILL, re.M).group(0)
        self.assertPattern(passo, r"`result: formal PASS`[^\n]*Record erratum[^\n]*toda premissa da rodada é só de redação")
        self.assertPattern(passo, r"só de redação: corrigi-la muda só o texto do contrato, sem mudar código de produto nem o que o QA mede")
        self.assertPattern(passo, r"`- note: errata rNN: <trecho desmentido> — <medição> \(<relatório>\)`[^\n]*etapa 6 com o `PASS`, sem nova rodada nem nova revisão de contrato")
        line = re.search(r"^\| `decision` \|[^\n]*", self.section("Política por gate"), re.M).group(0)
        self.assertPattern(line, r"formal `PASS` da rodada e toda premissa só de redação[^|]*Record erratum; senão, só Revise the contract, ou `Fail`")

    def test_menor_de_ontologia_no_teto_de_contrato_leva_documental_e_nao_teto(self):
        teto = re.search(r"- No máximo 3 revisões de contrato[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(teto, r"`deferred` com o motivo `cap` em cada `minor`[^\n]*`docs-only`[^\n]*`ontology`")

    def test_teto_de_contrato_conta_as_revisoes_do_nucleo_e_vale_acima_de_3(self):
        # R32: a crítica REVISE e o novo pedido abrem contract-rN sem o Pilot; o gate pode abrir em r4.
        teto = re.search(r"- No máximo 3 revisões de contrato[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(teto, r"contando também as que o núcleo abre sozinho[^\n]*crítica `REVISE`")
        self.assertPattern(teto, r"terceira revisão ou depois dela[^\n]*o Pilot não responde Adjust")

    def test_teto_de_contrato_com_lacuna_aberta_e_falha_mecanica(self):
        # R33: lacuna não é achado; no teto, aprovar violaria a política e Adjust estouraria o teto.
        teto = re.search(r"- No máximo 3 revisões de contrato[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(teto, r"apenas `minor` pendente e nenhuma open gap[^\n]*o Pilot aprova")
        self.assertPattern(teto, r"Com `blocking` pendente ou open gap, o Orchestrator vai direto ao gate `final` como falha")
        self.assertPattern(self.section("Pilot"), r"Os casos mecânicos[^\n]*teto de contrato com `blocking` pendente ou open gap")

    def test_falha_do_piloto_dispensa_achados(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"salvo com `option: Fail`, que dispensa `## Findings`")

    def test_sem_preset_sonnet_o_orquestrador_pausa_antes_do_piloto(self):
        self.assertPattern(self.section("Pilot"), r"Sem preset ou perfil `sonnet` no host[^\n]*`phase: paused`[^\n]*antes de recrutá-lo")

    def test_ativacao_recusa_sem_preset_sonnet_antes_de_criar_o_run(self):
        # I7: a pausa só vinha no primeiro gate, depois do trabalho do Planner e do Critic.
        self.assertPattern(
            self.section("Ativação"),
            r"Sem preset ou perfil `sonnet` para o Pilot no host[^\n]*recusa, sem criar a execução",
        )

    def test_encerrar_no_final_grava_encerrada_mesmo_com_sucesso(self):
        # I8: `completed` sem push trava o teardown de Fire normal; `closed` não exige prova de push.
        final = self.section("Gate final")
        self.assertIn("| Close | registre `rejection final`; `phase: closed`, com sucesso ou falha", final)
        self.assertNotRegex(final, r"\| Close \|[^\n]*`phase: completed`")

    def test_falha_do_revisor_no_autodrive_vai_ao_final_como_falha(self):
        review = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(review, r"\*\*Falha do Reviewer:\*\*[^\n]*`FIRE-BLOCKED`[^\n]*gate `final` como falha")

    def test_gate_final_do_catalogo_alinha_a_recomendada_com_o_modo(self):
        self.assertPattern(SKILL, r"\| `final` \|[^\n]*a saída de `final\.py`, conforme `modos/autodrive\.md`")

    def test_colisao_no_gate_final_nao_grava_outra_linha(self):
        self.assertPattern(self.section("Gate final"), r"na `collision`[^\n]*sem gravar outra linha além do `adjustment final`")

    def test_revisao_autodrive_tem_catalogo_fixo_sem_encerrar(self):
        section = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(section, r"catálogo fixo[^\n]*`Fix a selection`[^\n]*`Approve without fixes`[^\n]*`Fail`[^\n]*sem `Close`")

    def test_retomada_da_skill_leva_ao_modo_autodrive(self):
        retomada = self.section("Retomada e respostas", SKILL)
        self.assertPattern(retomada, r"Com `autodrive: yes`, leia `modos/autodrive\.md` \(Retomada\) antes de reapresentar qualquer gate[^\n]*só o gate `final` vai ao humano")

    def test_retomada_da_skill_ressalva_o_confianca_mecanico(self):
        retomada = self.section("Retomada e respostas", SKILL)
        self.assertPattern(retomada, r"os demais vão ao Pilot, salvo o `trust`, a `collision`, a `probe` e o `planner`, que são mecânicos \(`modos/autodrive\.md`\)")

    def test_etapa6_confere_o_estado_final_dos_pilotos(self):
        etapa6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertPattern(etapa6, r"Revisores, Pilotos, retries e substitutos")

    def test_corrigir_no_gate_final_retoma_da_etapa_em_que_o_run_parou(self):
        final = self.section("Gate final")
        self.assertPattern(final, r"\| Fix[^\n]*retome da etapa em que o run parou[^\n]*Com worktree, é a etapa 3 da skill[^\n]*preparo, recursos e sonda[^\n]*etapa 4[^\n]*Sem worktree[^\n]*`contract`[^\n]*`contract-r\(N\+1\)`")
        self.assertPattern(final, r"\| Fix[^\n]*`collision`[^\n]*orientação do humano vale como a resposta dele ao gate")

    def test_piloto_dispensado_depois_de_validar_e_nome_pelo_primeiro_arquivo(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"dispense-o depois de validar `pilot-NN\.md`")
        self.assertPattern(pilot, r"nome e o rótulo saem do número do primeiro arquivo do gate")
        self.assertPattern(pilot, r"único novo pedido, ao mesmo worker ou a um Pilot novo se ele já foi dispensado")

    def test_tetos(self):
        caps = self.section("Tetos")
        for termo in ("3 revisões de contrato", "3 revisões de código", "+5", "minor"):
            with self.subTest(termo=termo):
                self.assertIn(termo, caps)
        self.assertPattern(caps, r"`adjustment final`.{0,200}zer|zer.{0,200}`adjustment final`")

    def test_contadores_saem_do_diario_depois_do_ultimo_ajuste_final(self):
        # M1: o teto de review-NN e os contract-rN da crítica não têm linha em `## Decisions`.
        zera = re.search(r"- Os tetos zeram[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(zera, r"linhas do `pilot\.md` com ISO posterior ao da última linha `adjustment final`")
        self.assertPattern(zera, r"`report` com `ref` `contract-rN`[^\n]*`review-NN`")
        self.assertNotIn("sem outro campo", zera)
        self.assertPattern(self.section("Retomada"), r"Reconstrua os tetos pelo `pilot\.md` e pelas notas do `planner`, como em Tetos")

    def test_segundo_gate_planejador_zera_com_ajuste_final(self):
        # M2: depois de Revise the contract no final, o novo contrato tem direito a um Ask again.
        zera = re.search(r"- Os tetos zeram[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(zera, r"gate `planner` conta pelas notas `planner: re-asked \(mechanical\)`[^\n]*posterior ao mesmo `adjustment final`")
        self.assertPattern(self.section("Política por gate"), r"\| `planner` \|[^\n]*segundo gate `planner` desde o último `adjustment final`")

    def test_ativacao_recusa_qualificacao_e_correcao_e_o_pedido_aprova_a_execucao(self):
        ativacao = self.section("Ativação")
        self.assertPattern(ativacao, r"recusa[^\n]*`qualification`[^\n]*`correction`|`qualification`[^\n]*`correction`[^\n]*recusa")
        self.assertPattern(ativacao, r"o pedido[^\n]*é a `approval execution`")
        self.assertPattern(ativacao, r"`- autodrive: yes`")

    def test_gate_final_so_registra_e_nao_publica(self):
        final = self.section("Gate final")
        self.assertPattern(final, r"`Submit for review`[^\n]*não faz push nem MR")
        self.assertPattern(final, r"Fix[^\n]*Revise the contract[^\n]*Close")
        for line in ("approval final", "adjustment final", "rejection final"):
            with self.subTest(line=line):
                self.assertIn(line, final)
        self.assertNotRegex(final, r"\(pilot\)(?!`)", "o gate final é do humano")

    def test_piloto_invalido_recebe_um_unico_pedido_e_depois_falha(self):
        self.assertPattern(
            self.section("Pilot"),
            r"`pilot-NN\.md`[^\n]*inválido[^\n]*único novo pedido[^\n]*gate `final` como falha",
        )

    def test_validacao_cruza_resposta_e_achados(self):
        # I5: `fix F1` com F2 marcado `fix`, ou `deferred` com motivo livre, passavam na validação.
        validacao = re.search(r"- Valide `pilot-NN\.md`[^\n]*", self.section("Pilot")).group(0)
        self.assertPattern(validacao, r"ids de `answer: corrigir …` são exatamente os achados com ação `fix`")
        self.assertPattern(validacao, r"`Approve without fixes` vem sem achado `fix`")
        self.assertPattern(validacao, r"`deferred` só leva o motivo `rewrites-history` ou `docs-only`, no `review-NN`; `docs-only`, no `contract`, só em achado `minor` de tipo `ontology` \(confira o Tipo na crítica\); `cap`, no teto de contrato")

    def test_retomada_nao_reaplica_piloto_ja_citado_no_diario(self):
        # I6: `gate:` não traz a ref; o pilot-01.md do contract-r1 passaria pelo gate `contract` do r2.
        self.assertPattern(
            self.section("Retomada"),
            r"`pilot-NN\.md` válido para o gate[^\n]*nenhuma linha `gate` do `pilot\.md` o cita em `ref`",
        )

    def test_formato_da_linha_de_decisao_do_piloto(self):
        self.assertIn('- <ISO> <tipo> <ref> [<gate>] (pilot): "<resposta>"', self.section("Pilot"))

    def test_modelo_de_piloto_nn_traz_os_campos_do_harness(self):
        template = self.block(self.section("Pilot"))
        self.assertEqual(set(ff.fields(template, ff.PILOTO_RESP_FIELDS)), set(ff.PILOTO_RESP_FIELDS))
        self.assertIn("| Id | Severity | Action | Reason |", template)
        for action in ("fix", "reject"):
            self.assertIn(f"| {action} |", template)

    def test_diario_usa_o_vocabulario_do_harness(self):
        journal = self.section("Diário")
        for termo in (*ff.STAGES, *ff.EVENTS):
            with self.subTest(termo=termo):
                self.assertIn(f"`{termo}`", journal)
        self.assertIn("| ISO | stage | event | decision | detail | ref |", journal)
        self.assertPattern(journal, r"grave as duas no mesmo turno com `--decision` e `--journal` na mesma chamada")
        self.assertPattern(journal, r"O script usa o mesmo ISO nas duas linhas")
        self.assertIn("scripts/record.py write", journal)
        # M5: ordem fixa e a retomada completa a linha `gate` que a queda deixou de fora.
        self.assertPattern(journal, r"primeiro a linha em `## Decisions`, depois a linha `gate`")
        self.assertPattern(
            self.section("Retomada"),
            r"Linha `\(pilot\)` em `## Decisions` sem linha `gate` de mesmo ISO[^\n]*`record\.py resume`[^\n]*grave a linha `gate` que falta[^\n]*último `pilot-NN\.md` válido do gate[^\n]*sem reaplicar a decisão",
        )
        self.assertPattern(journal, r"Use como chave o `pilot-NN\.md` aceito e como `ref` do diário esse arquivo")
        example = self.block(journal)
        titulado, malformadas = ff.piloto_malformed(example)
        self.assertTrue(titulado)
        self.assertEqual(malformadas, [])
        lines = ff.piloto_rows(example)
        self.assertTrue(lines)
        for line in lines:
            self.assertIn(line.stage, ff.STAGES)
            self.assertIn(line.event, ff.EVENTS)
            if line.event == "gate":
                self.assertRegex(line.ref, r"pilot-\d+\.md")

    def test_duas_tentativas_sem_sucesso_vao_ao_gate_final_como_falha(self):
        self.assertPattern(
            self.section("Tetos"),
            r"duas tentativas sem sucesso[^\n]*continua parando o run[^\n]*gate `final` como falha[^\n]*Pilot não responde",
        )

    def test_retomada_executa_o_efeito_de_decisao_ja_gravada(self):
        # Queda entre gravar a decisão e mudar a fase: sem esta regra, a fase `awaiting-*` reabria o gate
        # e um Pilot novo gravava uma segunda decisão, talvez diferente.
        retomada = self.section("Retomada")
        self.assertPattern(retomada, r"Decisão gravada e efeito interrompido[^\n]*linha `gate` no `pilot\.md` posterior à última linha `report`")
        self.assertPattern(retomada, r"Não recrute Pilot nem grave outra linha: execute a ação dessa decisão[^\n]*`Fail`, a ida ao gate `final`")
        self.assertPattern(retomada, r"já deixou no disco[^\n]*não se repete")
        # Depois de um Approve, o run espera no gate `final` com a linha `gate` ainda posterior ao último relatório.
        self.assertPattern(retomada, r"Decisão gravada e efeito interrompido[^\n]*os dois estados de espera do gate `final` são humanos")

    def test_retomada_nao_troca_o_modo(self):
        self.assertPattern(self.section("Retomada"), r"`autodrive`[^\n]*não")

    def test_revisao_autodrive(self):
        review = MODES["revisao"]
        for termo in ("autodrive", "phase: delivery", "gate `final`"):
            with self.subTest(termo=termo):
                self.assertIn(termo, review)

    def test_revisao_autodrive_teto(self):
        section = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertIn("terceiro", section)
        self.assertIn("adjustment final", section)
        self.assertNotIn("review-03", section)
        self.assertPattern(section, r"não[^\n]*(apresente|vai|leve)[^\n]*Pilot")
        self.assertIn("siga os Tetos de `modos/autodrive.md`", section)
        self.assertPattern(section, r"até o teto de 3")

    def test_avisar_nunca_pausa(self):
        self.assertIn("notify", ADAPTERS_README)
        self.assertIn("nunca pausa", ADAPTERS_README)
        self.assertPattern(self.section("Diário"), r"`notify`[^\n]*`notify: yes`")

    def test_pausa_entra_no_diario_e_no_aviso(self):
        # O humano está ausente no auto drive: pausa sem evento nem aviso fica muda fora do Claude Code.
        journal = self.section("Diário")
        self.assertPattern(journal, r"`pause` marca toda gravação de `phase: paused`[^\n]*`next action` no `detalhe`")
        self.assertPattern(journal, r"`notify`[^\n]*marcos:[^\n]*pausa")
        self.assertPattern(ADAPTERS_README, r"`notify`[^\n]*marcos do auto drive[^\n]*pausa")

    def test_nenhum_adapter_tem_aviso(self):
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                self.assertRegex(text, r"\| `notify` \| no \|")

    def test_rodada_so_de_menor_e_unica(self):
        # Meio-termo (decisão do humano, 2026-11-16): nit não abre sozinho ciclo após ciclo de build, QA e revisão.
        teto = re.search(r"- No máximo uma rodada de correção só de `minor`[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(teto, r"`adjustment review-NN \(pilot\)`[^\n]*sem `blocking`")
        self.assertPattern(teto, r"seguinte também sem `blocking` não vai ao Pilot[^\n]*gate `final`[^\n]*`minor` adiados")
        self.assertPattern(teto, r"Com algum `blocking`[^\n]*corrige todos, `minor` inclusive")
        self.assertPattern(self.section("Política por gate"), r"revisão de código só com `minor`[^\n]*no máximo uma rodada")
        self.assertPattern(teto, r"grave `final \| stage-start` com a decisão `minor deferred`")
        auto = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"segunda revisão só de `minor`, não apresente o gate ao Pilot")

    def test_sonda_claude_code_autodrive(self):
        claude_code = ADAPTER_FILES["claude-code"]
        self.assertIn("autodrive", claude_code)
        self.assertIn("código 0", claude_code)
        # Código 0 e `probe.md` válido decidem sozinhos: recrutar um Pilot só repetiria a regra.
        self.assertPattern(claude_code, r"Orchestrator responde o gate `probe` pela regra mecânica[^\n]*sem Pilot")
        self.assertPattern(self.section("Política por gate"), r"\| `probe` \| Não vai ao Pilot[^\n]*código 0[^\n]*caso mecânico")
        self.assertNotIn("`planner`, `probe` e `review-NN`", SKILL)


class FireAnaliseDoRunProj304Test(unittest.TestCase):
    """Regras que fecham os achados da análise do run PROJ-304 (autodrive, demo-ios)."""

    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(re.search(pattern, text, re.S), message or f"padrão ausente: {pattern}")

    def section(self, title):
        return MODES["autodrive"].split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]

    def test_m1_comando_do_perfil_que_nao_roda_vai_ao_gate_decisao(self):
        self.assertPattern(SKILL, r"Comando do perfil que não roda no repositório[^\n]*ninguém troca `test` nem "
                                  r"`gate` por conta própria[^\n]*gate `decision`")
        self.assertIn("`- <ISO> effective gate: <comando completo>`", SKILL)
        self.assertPattern(SKILL, r"\| `decision` \|[^\n]*comando do perfil que não roda no repositório")
        # o QA e a validação do PASS aceitam o comando da nota, e só ele
        self.assertPattern(MODES["revisao"], r"com a nota `effective gate:` de `## Notes`, o comando dela")
        self.assertPattern(SKILL, r"daí em diante ele vale, em toda rodada, no lugar do campo do perfil, no pedido e na validação do `PASS`")
        self.assertIn("`effective test:`", SKILL)

    def test_m2_harness_de_evidencia_fica_em_evidence_e_sai_da_worktree(self):
        qa = PEDIDOS["qa"]
        self.assertPattern(qa, r"Harness de evidência[^\n]*fonte também fica em `\{\{run_dir\}\}/\{\{prefix\}\}<nome>`"
                               r"[^\n]*remove da worktree e `git status --porcelain` volta vazio com o mesmo `HEAD`")
        self.assertPattern(qa, r"`## Observations` diz que o harness não faz parte do commit")
        # o teste permanente continua exigindo commit do Developer
        self.assertPattern(qa, r"Teste novo, que você propõe como cobertura permanente[^\n]*só vale depois do "
                               r"Developer incluí-lo em commit")

    def test_m2_gerador_no_qa_volta_limpo(self):
        self.assertPattern(PEDIDOS["qa"], r"comando que regrava arquivo do repositório \(gerador de código\) é seguido de "
                                  r"`git status --porcelain`, que precisa voltar vazio")

    def test_m3_lista_de_testes_usa_regex_estendida_e_nome_previsivel(self):
        self.assertIn("`python3 <skill>/scripts/rounds.py before <run_dir>`", SKILL)
        self.assertIn("`tests-before-rNN.txt`", SKILL)

    def test_m4_lacuna_aberta_e_resolvida_tem_formato_proprio(self):
        for formato in ("`- open gap: <o que falta> (decides: <quem>)`",
                        "`- resolved gap: <o que faltava> (reading: <qual>; reason: <por quê>)`",
                        "`- note: <texto>`"):
            with self.subTest(formato=formato):
                self.assertGreaterEqual(PEDIDOS["planner"].count(formato), 2)  # literal e explicação do modelo
        self.assertIn("Só `open gap` exige decisão antes da aprovação do contrato.", SKILL)
        politica = self.section("Política por gate")
        self.assertPattern(politica, r"nenhuma linha `open gap:`[^|]*`resolved gap:` e `note:` não bloqueiam")
        self.assertPattern(politica, r"leitura que amplia o escopo do ticket é `open gap` e vira Adjust")
        self.assertPattern(self.section("Pilot"), r"`## Gaps` traz uma linha `\| gap \| class \| decision \|`")

    def test_m5_menor_documental_nao_abre_rodada(self):
        politica = self.section("Política por gate")
        self.assertPattern(politica, r"`minor` puramente documental[^.]*não abre rodada[^.]*`deferred` com o motivo "
                                     r"`docs-only`[^.]*`minor` adiado")
        self.assertPattern(politica, r"minor` documental, nos termos do parágrafo acima, recebe `deferred`")
        self.assertPattern(self.section("Pilot"), r"`deferred` leva o motivo `rewrites-history` ou `docs-only` no `review-NN`")
        self.assertPattern(self.section("Gate final"), r"os `minor` adiados \(os pendentes `docs-only` entram aqui\)")

    def test_gate_final_traz_as_observacoes_do_qa(self):
        self.assertPattern(self.section("Gate final"), r"observações do QA da última rodada \(`## Observations` de "
                                                      r"`round-NN-qa.md`")

    def test_revisor_descreve_o_estado_final_e_o_programador_corrige_o_achado(self):
        review = MODES["revisao"]
        self.assertPattern(review, r"a Sugestão descreve o estado final do trecho[^\n]*com a Sugestão aplicada, o Achado "
                                    r"deixa de valer")
        self.assertPattern(review, r"Corrija o que o Achado descreve; a Sugestão é um caminho, não o limite")

    def test_revisor_cita_caminho_linha_e_inferido_fica_nas_observacoes(self):
        review = MODES["revisao"]
        self.assertPattern(review, r"Todo achado cita em `Local` o `caminho:linha`[^\n]*`- inferred: ")
        self.assertPattern(review, r"scripts/rounds\.py review <run_dir>")
        self.assertPattern(review, r"- inferred: <só quando houver")

    def test_b2_pedido_fica_guardado_e_a_conferencia_deixa_nota(self):
        self.assertIn("`<run_dir>/requests/<papel em minúsculas>-rNN.md`", SKILL)
        self.assertIn("o novo pedido leva `-retry` (Developer, Critic, Reviewer) ou `-reask` (QA) antes de `.md`", SKILL)
        self.assertIn("o script grava em `## Notes` a linha `- <ISO> request <papel>-rNN: request.py 0`", SKILL)
        self.assertNotIn("e registre em `## Notes` a linha `- <ISO> pedido", SKILL)

    def test_b2b_pedido_escrito_uma_vez_e_o_worker_le_do_arquivo(self):
        self.assertIn("imprime `send: <caminho>`", SKILL)
        self.assertIn("`<insumos>/request-developer-rNN.md`", SKILL)
        claude_code = ADAPTER_FILES["claude-code"]
        self.assertNotIn("instrução inicial igual ao Pedido", claude_code)
        self.assertNotIn("Entregue um Pedido completo", claude_code)
        self.assertIn("`role: <Papel>` e, na linha seguinte, \"Leia o arquivo <caminho> e siga o Pedido escrito nele.\"",
                      claude_code)
        self.assertPattern(claude_code, r"nunca copie o texto do Pedido no `prompt`")
        self.assertPattern(claude_code, r"Developer[^\n]*nunca[^\n]*`<run_dir>`")
        self.assertPattern(claude_code, r"Retry e reask[^\n]*`SendMessage`[^\n]*prompt curto")
        for host, text in ADAPTER_FILES.items():
            self.assertNotIn("Pedido inteiro", text, host)
            self.assertNotIn("pedido manual", text, host)

    def test_b3_comando_exato_do_programador_com_o_recurso_da_execucao(self):
        self.assertPattern(PEDIDOS["developer"], r"Em `## Checks`, escreva o comando exato de cada verificação, copiado do terminal")
        self.assertPattern(SKILL, r"destino desta execução \(o RUN_ID ou o UDID registrado em `environment.md`\) nos "
                                  r"comandos do `test` e do `gate` em `## Checks`, quando a "
                                  r"plataforma define placeholder de recurso")
        self.assertPattern(SKILL, r"os demais comandos de `## Checks` \(item listado\): confira que usam o recurso "
                                  r"desta execução")

    def test_b5_plataforma_ios_declara_validacao_visual(self):
        text = (ROOT / "skills/fire/plataformas/ios-simulator.md").read_text()
        section = text.split("## Visual validation", 1)[1].split("\n## ", 1)[0]
        for excerpt in ("Harness de tela real", "Não dá `PASS` em expectativa de tela inteira", "alertas de permissão do sistema",
                       "xcresulttool get test-results summary", "- reproducible variants:", "fire-measurements/1"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)
        self.assertIn("`## Visual validation` da plataforma", SKILL)


class AchadosAutodriveProj305Test(unittest.TestCase):
    """Guards das correções da análise do autodrive do PROJ-305."""

    def test_gate_final_sai_de_script_e_repete_o_que_decide_na_pergunta(self):
        final = MODES["autodrive"].split("## Gate final", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`python3 <skill>/scripts/final.py <run_dir>`", final)
        self.assertIn("Mostre a saída integral antes da pergunta", final)
        self.assertIn("Use a recomendação impressa", final)
        self.assertIn("Repita na própria pergunta", final)

    def test_corrigir_sem_orientacao_mantem_gate_aberto(self):
        mode = MODES["autodrive"]
        answer = next(line for line in mode.splitlines() if line.startswith("| Fix sem orientação |"))
        self.assertIn("`phase: awaiting-decision`", answer)
        self.assertIn("`next action: orientar o adjustment final`", answer)
        self.assertIn("somente depois de receber a orientação", answer)
        retomada = mode.split("## Retomada", 1)[1]
        self.assertIn("`next action: orientar o adjustment final`: retome a pergunta de orientação", retomada)
        # Queda entre a decisão final e o efeito: aplica o efeito pela linha já gravada, sem nova pergunta.
        self.assertIn("Uma resposta final já registrada em `final | fim` após a última abertura encerra a pergunta", retomada)
        self.assertIn("Se o efeito já deixou contrato ou rodada nova no disco, continue de lá", retomada)
        self.assertIn("Use `final-N-abertura` para a abertura e `final-N-resposta` para a resposta", mode)
        self.assertIn("scripts/record.py resume", SKILL)

    def test_qa_reduzido_so_para_ajuste_de_teste(self):
        self.assertIn("QA reduzido, só para ajuste que muda apenas teste", SKILL)
        self.assertIn("`git diff --name-only <commit do PASS>..HEAD` lista só caminhos de `test_paths`", SKILL)
        self.assertIn("`- <ISO> reduced qa rNN: <commit do PASS>..<HEAD>`", SKILL)
        self.assertIn("`evidence/rNN-discriminates.txt`", SKILL)
        self.assertIn("`inherited rMM` na evidência", SKILL)
        self.assertIn("Arquivo fora de `test_paths` ou contraprova que não discrimina: QA completo", SKILL)

    def test_menor_so_de_teste_nao_abre_rodada(self):
        politica = MODES["autodrive"].split("## Política por gate", 1)[1].split("| Gate |", 1)[0]
        self.assertIn("título de teste ou código de teste, sem mudar código de produto", politica)
        self.assertIn("o QA da última rodada provou o comportamento com evidência própria", politica)

    def test_teste_novo_entra_no_gate_canonico(self):
        self.assertIn("`## New tests` da plataforma", SKILL)
        self.assertIn("o QA confere a seleção no arquivo e executa o teste novo, e o Reviewer confere no log e nos artefatos que o gate "
                      "o executou", SKILL)
        self.assertIn("o teste novo roda no `gate`", MODES["revisao"])
        ios = (ROOT / "skills/fire/plataformas/ios-simulator.md").read_text()
        section = ios.split("## New tests", 1)[1].split("\n## ", 1)[0]
        for excerpt in ("DemoAppFastTests.xctestplan", "FAST_SWIFT_TESTING_SUITES", "`## Files`"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)

    def test_expectations_nao_prescreve_metodo_do_teste(self):
        self.assertIn("Expectations descreve comportamento observável e não prescreve o método do teste permanente", PEDIDOS["planner"])
        self.assertIn("vai em Intent ou Context, que o Developer recebe", PEDIDOS["planner"])
        self.assertIn("nunca o texto de uma expectativa como exigência sobre o método do teste", MODES["revisao"])

    def test_run_md_do_autodrive_e_gravado_por_caminho_literal_para_abrir_o_painel(self):
        ativacao = MODES["autodrive"].split("## Ativação", 1)[1].split("\n## ", 1)[0]
        self.assertIn("O painel `/fire-painel` abre sozinho quando a ferramenta `Write` ou `Edit` grava `run.md`", ativacao)
        self.assertIn("caminho absoluto literal", ativacao)
        self.assertIn("nunca por `cat > \"$RD/run.md\"`", ativacao)


class FireSondaRetornoTest(unittest.TestCase):
    def test_literal_da_sonda_pede_a_linha_de_retorno(self):
        self.assertIn("Execute, sem alterar nem reescrever, `sh '{{skill}}/scripts/probe.sh' '{{worktree}}' '{{inputs_dir}}' "
                      "'{{run_dir}}/probe.md' {{probe}}` e devolva a saída e o código de saída. Por fim, responda numa linha "
                      "só `FIRE-DONE {{run_dir}}/probe.md`, ou `FIRE-BLOCKED {{run_dir}}/probe.md <motivo>` se não "
                      "conseguiu executar o script.", PEDIDOS["probe"])

class FireWrapperEtapaAdapterTest(unittest.TestCase):
    def test_claude_code_encadeia_o_script_seguinte_ao_espera(self):
        cc = ADAPTER_FILES["claude-code"]
        for excerpt in ("wait.py --name <nome> <saída> && python3 <skill>/scripts/inputs.py --check <run_dir>/contract-rN.md && cat <saída>",
                       "wait.py --name <nome> <saída> && python3 <skill>/scripts/rounds.py qa <run_dir>"):
            self.assertIn(excerpt, cc)
        self.assertNotIn("&& python3 <skill>/scripts/step.py build", cc)
        # a frase que test_isolamento fixa continua
        self.assertIn("execute sem alterar nem reescrever `python3 <skill>/scripts/wait.py --name <nome> <saída>`", cc)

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
        dispensar = ADAPTER_FILES["claude-code"].split("## Dismiss", 1)[1]
        self.assertIn("`worker: stopped`", dispensar)
        self.assertIn("`worker: active`", dispensar)
        self.assertIn("TaskStop(<nome>)", dispensar)

class CandidatosDoAbrirTest(unittest.TestCase):
    def test_gate_projeto_usa_a_linha_candidato(self):
        self.assertIn("da linha `candidate:` do script", SKILL)
        self.assertIn("em cada opção, o `repository` do perfil candidato", SKILL)
        self.assertNotIn("lido do arquivo do candidato na pasta de perfis", SKILL)


class ArtefatosNaPlataformaTest(unittest.TestCase):
    def test_ios_diz_quem_copiou_os_resumos(self):
        ios = (ROOT / "skills/fire/plataformas/ios-simulator.md").read_text(encoding="utf-8")
        self.assertNotIn("que ele copiou", ios)
        self.assertIn("resumos de `xcresult` que o `step.py gate` copiou", ios)


if __name__ == "__main__":
    unittest.main()


class FirePedidoMontadoTest(unittest.TestCase):
    def test_skill_manda_montar_os_quatro_pedidos(self):
        self.assertIn("python3 <skill>/scripts/request.py assemble <run_dir> <Papel>", SKILL)
        self.assertIn("na mesma chamada Bash", SKILL)
        for role in ("Planner", "Probe", "Developer", "QA", "Critic"):
            with self.subTest(role=role):
                self.assertIn(f"request.py assemble <run_dir> {role}", SKILL)
        self.assertIn("request.py assemble <run_dir> Reviewer", MODES["revisao"])
        self.assertIn("request.py assemble <run_dir> Pilot --gate <gate>", MODES["autodrive"])

    def test_literais_dos_leitores_nas_docs_e_nos_modelos_sao_os_mesmos(self):
        # R3 do PROJ-202: o modelo é o que o worker lê; a doc diz o que ele leva, e os dois não podem divergir
        literal = re.compile(r'literalmente:? "([^"]+)"')
        pilot = MODES["autodrive"].split("\n## Pilot\n", 1)[1].split("\n## ", 1)[0]
        passo3 = MODES["revisao"].split("\n3. ", 1)[1].split("\n4. ", 1)[0]
        fix = MODES["revisao"].split("## Review de correção", 1)[1].split("\n## ", 1)[0]
        passo5 = re.search(r"^   - Com `isolated_context: yes`, grave `phase: critique`[^\n]*", SKILL, re.M).group(0)
        for template, excerpt, quantos in (("pilot", pilot, 1), ("reviewer", passo3, 6), ("reviewer", fix, 1),
                                        ("critic", passo5, 1)):
            findings = literal.findall(excerpt)
            self.assertEqual(len(findings), quantos, template)
            for frase in findings:
                with self.subTest(template=template, frase=frase[:50]):
                    self.assertIn(frase.replace("review-MM", "review-{{mm}}"), PEDIDOS[template])

    def test_skill_nao_tem_mais_os_literais_dos_workers(self):
        for literal in ("Work only in `directory:`: enter it", "Registre cada requisito uma vez",
                        "Não rode o gate canônico", "O shell dos seus comandos é zsh",
                        "Escreva o menor código que cumpre o contrato"):
            with self.subTest(literal=literal):
                self.assertNotIn(literal, SKILL)
                self.assertTrue(any(literal in text for text in (*PEDIDOS.values(), PEDIDO_PY)))

    def test_planejador_da_etapa_1_recebe_o_pedido_da_etapa_2(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("ao Planner recrutado na etapa 1", etapa2)
        self.assertNotIn("recrute `fire-<RUN_ID>-planner-rN`", etapa2)

    def test_gatilhos_do_modelo_do_planejador_mantem_sem_abrir_critica(self):
        self.assertIn("ou registre uma decisão técnica relevante sem abrir crítica.", PEDIDOS["planner"])


class FireFichaAbrirTest(unittest.TestCase):
    """Alvo 12: o Orchestrator usa a ficha do `step.py open` em vez de explorar a skill e o ambiente."""

    def test_skill_nao_manda_ler_raizes_por_shell(self):
        self.assertNotIn("printf 'FIRE_OUT=", SKILL)

    def test_skill_usa_a_ficha_do_abrir(self):
        self.assertIn("`roots:`", SKILL)
        self.assertIn("`trust:`", SKILL)
        self.assertIn("não leia o perfil nem as variáveis", SKILL)

    def test_adapter_aplica_a_linha_permissao(self):
        text = ADAPTER_FILES["claude-code"]
        self.assertIn("`permission:` do `step.py open`", text)
        self.assertIn("printenv CLAUDE_PID", text)

    def test_raizes_sem_o_abrir_por_shell(self):  # retomada, teardown e correção não rodam o abrir
        self.assertRegex(SKILL, r"Sem o `open`[^\n]*shell[^\n]*vazia")

    def test_repositorio_conferido_pela_ficha(self):
        self.assertIn("pelas linhas `repository:` e `origin:` do `open`, sem outro comando", SKILL)

    def test_tamanho(self):
        self.assertLessEqual(len(SKILL.encode()), 73600)  # +100: ponteiro do QA proporcional para modos/revisao.md; +100: ponteiros do aceite visual para modos/ticket-visual.md; +600: Record erratum no gate `decision` (R6 do PROJ-202)
        self.assertLessEqual(len(ADAPTER_FILES["claude-code"].encode()), 10248)
