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
REQUEST_PY = (ROOT / "skills/fire/scripts/request.py").read_text()
ASSEMBLE_PY = (ROOT / "skills/fire/scripts/assemble.py").read_text()
REQUESTS = {path.relative_to(ROOT / "skills/fire/pedidos").with_suffix("").as_posix(): path.read_text()
           for path in (ROOT / "skills/fire/pedidos").rglob("*.md")}
QUALIFICATION = MODES["qualificacao"]
TEARDOWN = MODES["teardown"]
ONTOLOGY = MODES["ontologia"]
ALTERNATE_BASE = MODES["base-alternativa"]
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

    def test_roots_read_by_a_command_that_shows_both(self):
        # O printenv do macOS lê só o primeiro name: `printenv A B` perde B sem erro.
        for name, text in {"SKILL.md": SKILL, **MODES, **ADAPTER_FILES}.items():
            self.assertNotRegex(text, r"printenv [A-Z_]+ [A-Z_]+", name)
        self.assertIn("a linha `roots:` do `step.py open`", SKILL)  # alvo 12: sem leitura por shell

    def test_ambiguous_live_runs_require_run_id(self):
        self.assertPattern(
            SKILL,
            r"mais de uma execução viva.{0,300}RUN_ID.{0,300}(exigir|obrigat|paus|selecion)",
        )

    def test_behavior_change_in_decision_reopens_the_contract(self):
        self.assertIn(
            "Orientação que muda comportamento ou escopo abre `contract-r(N+1)`",
            SKILL,
        )

    def test_run_records_version_host_and_environment(self):
        for field in ("- protocol: fire/2", "- host: claude-code",
                      "- environment: <identidade do step.py open>"):
            with self.subTest(field=field):
                self.assertIn(field, SKILL)

    def test_flow_does_not_publish_or_create_delivery(self):
        self.assertNotIn("delivery.md", SKILL)
        self.assertNotIn("### 7. Publicar", SKILL)
        self.assertNotIn("aguardando-publicacao", SKILL)
        self.assertIn("Não faça push, MR, comentário na issue ou no ticket", SKILL)
        self.assertIn("Não publique, abra MR", QUALIFICATION)

    def test_qualification_requires_explicit_request_and_dedicated_ticket(self):
        self.assertIn("Fire qualifique <Host> para <ticket>", SKILL)
        self.assertIn("ticket dedicado", SKILL)
        self.assertIn("mode: qualification", SKILL)
        self.assertIn("workers conforme a semântica do adapter selecionado", QUALIFICATION)
        self.assertIn("sonda de acesso na worktree e em `run_dir`", QUALIFICATION)
        self.assertIn("Não altere runs existentes ao retomá-las", SKILL)
        self.assertIn("O status do adapter não muda até QA e teardown", QUALIFICATION)

    def test_qualification_requires_a_selected_unsupported_host(self):
        self.assertIn("Para Fire normal, exija `suportado`", SKILL)
        self.assertIn("aceite somente o host selecionado ainda não `suportado`", SKILL)
        self.assertIn("Um host `suportado` não usa a exceção", SKILL)
        self.assertIn("A qualificação não autoriza suporte para outros hosts", QUALIFICATION)

    def test_teardown_without_push_is_exclusive_to_qualification_with_qa(self):
        self.assertIn("A única exceção é `mode: qualification` em `environment.md` e em `run.md`", TEARDOWN)
        self.assertIn("QA formal `PASS` do mesmo `last validated commit`", TEARDOWN)
        self.assertIn("revalide o relatório QA e as evidências por expectativa", TEARDOWN)
        self.assertIn("confirme que esse commit é o `HEAD` limpo da worktree", TEARDOWN)
        self.assertIn("A exceção não se aplica a Fire normal", TEARDOWN)

    def test_handoff_delivers_branch_and_teardown_without_calling_review(self):
        self.assertIn("Não acione a revisão automaticamente", SKILL)
        self.assertIn("Com `handoff` diferente de `-`, mostre o texto dele com `{BRANCH}`, `{BASE}` e `{RUN_DIR}` trocados "
                      "pelos valores desta execução, sem executar nada dele", SKILL)
        self.assertIn("Com `-`, informe que publicação e MR da branch local são manuais", SKILL)
        self.assertIn("Nos dois casos, indique `Fire teardown <RUN_ID>` como próximo passo após o envio", SKILL)
        self.assertIn("O handoff da etapa 6 cita a `base-branch` como alvo do MR", ALTERNATE_BASE)
        self.assertIn("Fire teardown <RUN_ID>", SKILL)

    def test_teardown_proves_submission_identity_and_worker_state(self):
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

    def test_base_comes_from_the_profile(self):
        self.assertIn("origin/<base>", SKILL)
        self.assertPattern(SKILL, r"fetch.*origin/<base>.*<base>.*local")

    def test_slug_is_deterministic_and_ascii(self):
        self.assertPattern(SKILL, r"NFKD")
        self.assertPattern(SKILL, r"ASCII")
        self.assertPattern(SKILL, r"[a-z0-9].{0,80}40")
        self.assertIn("fallback `ticket`", SKILL)

    def test_core_points_to_the_chosen_adapter(self):
        self.assertIn("operações de transporte e as capabilities da execução", SKILL)
        self.assertIn("`adapters/<host>.md`", SKILL)
        self.assertIn("Exatamente um sinal seleciona seu host.", SKILL)
        self.assertIn("Para Fire normal, exija `suportado`", SKILL)
        self.assertIn("host detectado e não `suportado` não pausa", SKILL)

    def test_contract_lists_the_nine_capabilities(self):
        for capability in CAPABILITIES:
            with self.subTest(capability=capability):
                self.assertIn(f"`{capability}`", ADAPTERS_README)

    def test_every_adapter_has_fixed_form_and_the_nine_capabilities(self):
        self.assertEqual(set(ADAPTER_FILES), {"claude-code"})
        self.assertEqual(set(ff.HOSTS), set(ADAPTER_FILES))  # o auditor não acusa M03 em host instalado
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                for heading in ("Detection:", "Preconfiguration:", "## Discover", "## Recruit",
                                "## Request", "## Verify", "## Dismiss"):
                    self.assertIn(heading, text)
                rows = re.findall(r"^\| `([^`]+)` \| (yes|no) \|", text, re.M)
                self.assertEqual([name for name, _ in rows], list(CAPABILITIES))

    def test_matrix_records_evidence_for_each_supported_host(self):
        for line in ADAPTERS_README.splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) >= 4 and cells[2] == "suportado":
                self.assertIn("Qualificado", cells[3], line)
        self.assertIn("| `claude-code` | suportado |", ADAPTERS_README)

    def test_harness_signals_match_the_adapter_detection(self):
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

    def test_skill_activates_the_modes_by_explicit_request(self):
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

    def test_review_phase_in_the_vocabulary(self):
        self.assertPattern(SKILL, r"`phase` só usa:[^\n]*`review`")
        self.assertIn("review", ff.PHASES)
        self.assertEqual(ff.decisions('- 2026-10-24T12:00:00Z adjustment review-01: "fix F1"\n')[0].ref,
                         "review-01")

    def test_reviewer_is_a_read_only_role(self):
        self.assertPattern(SKILL, r"`role:` é exatamente[^\n]*`Reviewer`")
        text = MODES["revisao"]
        self.assertIn("não edita, não faz commit e não executa build nem testes", text)
        self.assertIn("worktree continua limpa", text)

    def test_review_only_in_normal_completed_and_before_the_submission(self):
        text = MODES["revisao"]
        self.assertIn("`phase: completed`", text)
        self.assertIn("`mode: qualification` recusa", text)
        self.assertIn("`teardown: pending`", text)
        self.assertIn("antes do handoff da etapa 6 da skill", text)

    def test_review_report_has_a_fixed_form(self):
        text = MODES["revisao"]
        for field in ("- run:", "- review:", "- commit:", "- verdict: APPROVE"):
            with self.subTest(field=field):
                self.assertIn(field, text)
        self.assertIn("APPROVE` ou `REQUEST-CHANGES", text)
        self.assertIn("`blocking` ou `minor`", text)
        self.assertIn("| Id | Severity | Location | Finding | Suggestion |", text)

    def test_single_gate_and_fix_through_the_normal_round(self):
        text = MODES["revisao"]
        self.assertIn("adjustment review-NN", text)
        self.assertIn("approval review-NN", text)
        self.assertIn("etapa 4 da skill", text)
        self.assertIn("conta no limite de rodadas", text)
        self.assertIn("`contract-r(N+1)`", text)
        self.assertIn("A revisão seguinte só roda com novo `Fire revise <RUN_ID>`", text)
        self.assertNotIn("intervalo inteiro desde a base", text)

    def test_fix_review_judges_only_the_fix_diff(self):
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

    def test_fix_review_applies_in_autodrive_and_normal_fire(self):
        text = MODES["revisao"]
        auto = text.split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"`review-\(NN\+1\)`\) começa sozinha, sem novo `Fire revise`, de correção ou completa pela regra")
        self.assertNotIn("sobre o intervalo inteiro desde a base", auto)
        self.assertPattern(text, r"A revisão seguinte só roda com novo `Fire revise <RUN_ID>`; ela é de correção ou completa")
        stages = text.split("## Etapas", 1)[1].split("## Respostas ao gate", 1)[0]
        self.assertIn("Decida se ela é de correção ou completa", stages)
        self.assertPattern(stages, r"`scope` presente e `fix review-MM`, com `MM` do registro de `next action`, se a revisão é de correção, e ausente se é completa")
        self.assertPattern(stages, r"grave `phase: review` e `next action: await Reviewer review-NN \(fix review-MM\)` ou "
                                   r"`await Reviewer review-NN \(full\)`\. Esse registro é a decisão: a etapa 4, o novo pedido e a retomada "
                                   r"o leem, não recalculam; registro sem o parêntese \(execução antiga\) vale como completa")
        self.assertIn("reaproveita `review-NN.md` válido (segundo o registro de `next action`)", text)
        self.assertIn("Fire revise <RUN_ID> completa", SKILL)

    def test_review_template_carries_optional_scope_after_the_commit(self):
        template = MODES["revisao"].split("## Modelo", 1)[1].split("## Limites", 1)[0]
        self.assertIn("- commit: <sha completo revisado>\n- scope: fix review-MM\n- verdict: APPROVE", template)
        self.assertPattern(template, r"`scope` só na revisão de correção[^\n]*a revisão completa não leva o campo")

    def test_review_limits_say_what_the_fix_review_stops_seeing(self):
        limits = MODES["revisao"].split("## Limites", 1)[1]
        self.assertPattern(limits, r"A revisão de correção não vê o que o diff da correção não toca[^\n]*"
                                    r"só aparece se a correção o quebrou de forma visível; o QA integral e o gate são a rede")

    def test_correction_starts_from_a_delivered_and_dismantled_origin(self):
        text = MODES["correcao"]
        self.assertIn("- mode: correction", text)
        self.assertIn("- origin: <RUN_ID de origem>", text)
        self.assertIn("`teardown: done`", text)
        self.assertIn("`git merge-base --is-ancestor`", text)
        self.assertIn("mais de uma origem elegível", text)
        self.assertIn("nenhuma execução viva do ticket", text)

    def test_correction_adopts_only_the_origin_branch_without_divergence(self):
        self.assertIn("A única branch existente que o Fire adota", SKILL)
        text = MODES["correcao"]
        self.assertIn("mesmo SHA de `origin/<branch>`", text)
        self.assertIn("sem `-b`", text)
        self.assertIn("nunca crie branch nova", text)
        self.assertIn("`base` da origem", text)

    def test_correction_advances_local_branch_behind_the_remote(self):
        # Depois da entrega, outra pessoa pode publicar na branch (o merge da base feito no teste,
        # por exemplo). A local atrás do remoto avança; só divergência pausa.
        text = MODES["correcao"]
        self.assertIn("ancestral de `origin/<branch>`", text)
        self.assertIn('`git -C "<repo>" branch -f "<branch>" "origin/<branch>"`', text)
        self.assertIn("commit que não está em `origin/<branch>`", text)

    def test_correction_is_classified_by_the_contract_gate(self):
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

    def test_correction_is_delivered_by_the_idempotent_submission(self):
        text = MODES["correcao"]
        self.assertIn("O handoff é o da etapa 6 da skill, pelo `handoff` do perfil", text)
        self.assertIn("a publicação leva os commits novos à mesma branch", text)
        self.assertIn("reaproveita o MR aberto", text)
        self.assertIn("Não faça push, MR, comentário na issue ou no ticket", text)

    def test_adjustment_requires_a_completed_run_that_can_be_dismantled(self):
        text = MODES["ajuste"]
        for literal in ("`phase: completed`", "`teardown: pending`", "`HEAD` limpo",
                        "`mode: qualification`", "gate `runid`"):
            with self.subTest(literal=literal):
                self.assertIn(literal, text)
        self.assertIn("recusa sem alterar a execução", text)
        self.assertIn("`teardown: done`: indique `Fire corrija <TICKET>`", text)
        self.assertIn("fora de `completed`: indique a retomada", text)

    def test_adjustment_refuses_without_discarding_or_ordering_terminal_resume(self):
        text = MODES["ajuste"]
        self.assertIn("as mudanças do humano ficam como estão", text)
        self.assertIn("salvo em `closed`, que não tem entrega a ajustar", text)
        self.assertIsNotNone(AutodriveContractTest.__doc__)

    def test_adjustment_records_the_decision_without_a_new_ref(self):
        text = MODES["ajuste"]
        self.assertIn('`- <ISO> adjustment contract-rN [adjustment]: "<texto em uma linha>"`', text)
        self.assertIn("`--gate ajuste`", text)
        self.assertIn("**Ajuste em curso:** `## Decisions` tem uma linha `[adjustment]` e a fase não é terminal", text)

    def test_adjustment_classifies_and_observable_goes_through_the_contract(self):
        text = MODES["ajuste"]
        self.assertIn("Na dúvida, caminho A", text)
        self.assertIn("`fire-<RUN_ID>-planner-r(N+1)`", text)
        for case in ("Coberto pelo contrato", "Fora do contrato", "Não reproduzível no repositório"):
            with self.subTest(case=case):
                self.assertIn(case, text)
        self.assertIn("teste que falha", text)
        self.assertIn("A `approval execution` já registrada continua valendo", text)

    def test_adjustment_respects_the_round_limit(self):
        self.assertIn("Limite já atingido: o gate `limit` vem antes de abrir a rodada", MODES["ajuste"])

    def test_stage_6_offers_adjustment_and_correction_points_to_it(self):
        passo4 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertIn("`Fire ajuste <RUN_ID>`", passo4)
        self.assertIn("Origem com `teardown: pending` indica `Fire ajuste <RUN_ID>`", MODES["correcao"])
        self.assertNotIn("Origem com `teardown: pending` pede primeiro `Fire teardown", MODES["correcao"])

    def test_abandoned_adjustment_returns_to_completed(self):
        text = MODES["ajuste"]
        self.assertIn("Encerrar ou recusar num gate do ajuste grava `phase: completed`, nunca `closed`", text)
        self.assertIn("commits acima do `last validated commit`", text)
        self.assertIn("etapa 6, passos 2 a 4", text)
        self.assertIn("o \"aprovo\" segue para a etapa 4", text)

    def test_resume_reads_the_adjustment_mode(self):
        resume = SKILL.split("## Retomada e respostas")[1]
        self.assertIn("ajuste em curso", resume)
        self.assertIn("`modos/ajuste.md`", resume)

    def test_skill_stays_self_contained(self):
        self.assertIn("Fire é autocontido", SKILL)
        self.assertIn("nem como fallback", SKILL)


class FireQaVerifyContractTest(unittest.TestCase):
    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(re.search(pattern, text, re.S), message or f"padrão ausente: {pattern}")

    def passo1(self):
        return SKILL.split("### 5. Validar: QA")[1].split("\n2. Rode `python3 <skill>/scripts/rounds.py qa <run_dir>`")[0]

    def test_canonical_gate_only_runs_in_the_review_before_the_reviewer(self):
        stage4 = SKILL.split("### 4. Rodada: Developer")[1].split("### 5.")[0]
        passo1, stages = self.passo1(), MODES["revisao"].split("## Etapas")[1].split("## Fix rápida")[0]
        self.assertIn("O `gate` do perfil não roda aqui: ele é da revisão (`modos/revisao.md`), e o `PASS` não "
                      "depende dele.", passo1)
        self.assertIn("Ele não roda o gate canônico, que fica para a revisão", stage4)
        self.assertNotIn("step.py gate <run_dir>`", stage4 + passo1)
        self.assertNotIn("gate rNN", stage4 + passo1)
        self.assertNotIn("diagnóstico justificado", SKILL)
        review = (Path(__file__).resolve().parents[1] / "skills/fire" / "modos/revisao.md").read_text()
        # segunda abertura do `decision` na mesma round: chave nova, senão o registro devolve "já gravado" ou sai com 2
        self.assertIn("chave `gate-rNN-K`", review)
        self.assertIn("`K` é o número de linhas `gate` já no `pilot.md` mais 1", review)
        root = Path(__file__).resolve().parents[1] / "skills/fire"
        self.assertNotIn("`step.py build` roda o gate", (root / "adapters/claude-code.md").read_text())
        self.assertNotIn("oferecido como opcional", (root / "modos/ajuste.md").read_text())
        self.assertLess(stages.index("python3 <skill>/scripts/step.py gate <run_dir>"),
                        stages.index("recrute `fire-<RUN_ID>-reviewer-NN`"))
        for excerpt in ("É a única vez que o Fire o roda", "em segundo plano se ele passar do limite de tempo do host",
                       "`<run_dir>/evidence/rNN-gate-orchestrator.txt`", "`- <ISO> gate rNN: <código>`",
                       "Já registrado para o mesmo `HEAD`, não roda de novo.", "`falhou` não pausa",
                       "Saída 2: `awaiting-decision` com o `reason:`."):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, stages)
        self.assertIn("Na retomada e no novo pedido ao QA, rode `python3 <skill>/scripts/step.py build <run_dir>` de novo, "
                      "com o `--report` aceito na round: com a nota `build rNN: rounds.py 0` ele não repete o "
                      "`rounds.py build`", passo1)
        self.assertIn("a instrução `test` do perfil, com os placeholders trocados", passo1)

    def test_sensitive_contract_goes_to_the_human_in_autodrive(self):
        section = MODES["autodrive"].split("## Contrato sensível\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("o gate `contract` é do humano", section)
        self.assertIn("`next action: gate contract sensível: <arquivos>`", section)
        self.assertIn("sem `(pilot)` e sem linha `gate` no diário", section)
        self.assertIn("rounds.py sensitive <run_dir>", SKILL)
        self.assertIn("`next action: gate contract sensível: …`", MODES["autodrive"].split("## Retomada", 1)[1])

    def test_quick_fix_waives_the_fire_stages(self):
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

    def test_gate_edges_in_the_review(self):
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

    def test_handoff_only_after_the_verified_submission(self):
        passo4 = SKILL.split("### 6. Concluir a entrega validada")[1].split("\n4. ")[1].split("\n## ")[0]
        self.assertLess(passo4.index("rounds.py submit <run_dir>"), passo4.index("mostre o texto dele"))
        self.assertIn("não mostre handoff nem instrução de publicação, qualquer que seja o `handoff`", passo4)
        self.assertIn("rode `rounds.py submit <run_dir>` de novo: saída diferente de 0 mantém o gate aberto", MODES["autodrive"])

    def test_qa_request_forbids_running_the_gate(self):
        qa = REQUESTS["qa"]
        self.assertIn("a proibição de rodar o gate canônico", self.passo1())
        self.assertIn("Não rode o gate canônico: o Orchestrator o roda na revisão.", qa)
        self.assertIn("incluindo as suítes existentes que exercitam os arquivos alterados", qa)
        self.assertIn("Falha que não vem da mudança é `FAIL` cujo sintoma começa por `baseline:`", qa)
        self.assertNotIn("gate-orchestrator", qa)

    def test_command_template_does_not_induce_a_zero_count(self):
        self.assertIn("- <comando> → <código de saída>; <N testes executados, só quando o comando roda testes>", REQUESTS["qa"])
        self.assertNotIn("- <comando> → <código de saída>; <N testes executados>\n", REQUESTS["qa"])

    def test_formal_pass_does_not_depend_on_the_gate(self):
        passo2 = SKILL.split("2. Rode `python3 <skill>/scripts/rounds.py qa <run_dir>`")[1].split("\n3. ")[0]
        passo3 = SKILL.split("\n3. `result: formal defect`")[1].split("\n4. ")[0]
        self.assertIn("nenhuma menção a zero testes; worktree limpa", passo2)
        self.assertNotIn("gate", passo2 + passo3)

    def test_qa_resume_checks_the_build_without_the_gate(self):
        resume = SKILL.split("## Retomada e respostas")[1]
        self.assertIn("antes do pedido ao QA, rode `step.py build <run_dir>` (com o `--report` aceito) de novo: ele "
                      "não repete o `rounds.py build` e confere que o `HEAD` é o commit que o build aceitou; senão, sai "
                      "2: `awaiting-decision`.", resume)

    def test_fingerprint_defines_the_second_attempt(self):
        self.assertIn("uma linha por falha: `E<n>: <nome do teste ou da verificação que falhou>: <sintoma observável>`", REQUESTS["qa"])
        self.assertIn("falha de baseline: `baseline: <comando>: <trecho do log>`", REQUESTS["qa"])
        self.assertPattern(SKILL, r"A impressão digital de uma falha é a linha de `## Symptom` até o segundo `: `")
        self.assertPattern(SKILL, r"o script marca a que já apareceu num `FAIL` anterior\. Impressão digital marcada, ou "
                                  r"sintoma equivalente ao de uma rodada anterior \(a equivalência é sua\), é a segunda "
                                  r"tentativa da mesma correção")

    def test_verify_baseline_failure_goes_to_the_human(self):
        self.assertIn("sintoma começa por `baseline:`", SKILL)
        self.assertPattern(SKILL, r"`FAIL` de baseline ou ambiente também pede decisão")

    assertPattern = FireProcessContractTest.assertPattern


class FireContractDesignOntologyTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_contract_template_has_the_three_sections_in_order(self):
        template = REQUESTS["planner"]
        self.assertPattern(template, r"## Out of scope\n## Design\n\{\{#ontology\}\}## Ontology\n\{\{/ontology\}\}## Knowledge\n## Files")
        for line in ("- creates: <id>", "- changes: <id>", "- retires: <id>", "- terms: <Nome>", "- unavailable at base",
                      "- adr: <caminho>", "- document: <caminho>"):
            self.assertIn(line, template)

    def test_design_triggers_in_a_closed_list_and_recorded(self):
        self.assertIn("Gatilhos de `## Design` (lista fechada)", SKILL)
        for trigger in ("`<database_trigger>`", "`sync`", "`security`", "`cross-module`",
                        "`ontology`", "`human`"):
            with self.subTest(trigger=trigger):
                self.assertIn(trigger, SKILL)
        self.assertIn("- design trigger: none", SKILL)
        self.assertIn("- design trigger: <gatilhos separados por vírgula>", SKILL)
        self.assertIn("Com gatilho, `## Design` é obrigatório", SKILL)

    def test_base_resolved_in_stage_2_before_the_contract(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertLess(stage2.index("fetch -q origin"), stage2.index("request.py assemble <run_dir> Planner"))
        self.assertIn("base: <base> @ <SHA completo>", stage2)
        self.assertIn("não faça `fetch` nem recalcule a base", stage2)
        self.assertIn("revisão do contrato", stage2)
        self.assertIn("não a sobrescreve", stage2)

    def test_stage_3_creates_worktree_from_the_recorded_sha_without_fetch(self):
        stage3 = SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]
        self.assertNotIn("fetch", stage3)
        self.assertIn("SHA registrado em `base` na etapa 2", stage3)
        self.assertIn("worktree add -b", stage3)
        self.assertIn("step.py worktree <run_dir>", stage3)

    def test_planner_request_reads_the_base_with_show_and_grep(self):
        template = REQUESTS["planner"]
        self.assertIn("git -C {{repository}} show {{sha}}:<caminho>`, a começar por `AGENTS.md` ou `CLAUDE.md`", template)
        self.assertIn("git -C {{repository}} show {{sha}}:_docs/ontology/README.md", template)
        self.assertIn("git -C {{repository}} show {{sha}}:{{ontology_index}}", template)
        self.assertNotIn("ontology-index.json", template)
        self.assertIn("git -C {{repository}} grep -i <palavra> {{sha}} -- {{ontology_domain}}`", template)
        self.assertIn("Nunca use o working tree do checkout principal", template)

    def test_planner_request_requires_rules_outside_expectations(self):
        template = REQUESTS["planner"]
        for excerpt in ("cada requisito uma vez em Intent ou Context", "Cada expectativa referencia sua origem",
                       "esclareça o requisito antes da aprovação", "Reserve cenários e roteiros de validação a Expectations",
                       "o Developer não recebe Expectations"):
            self.assertIn(excerpt, template)

    def test_step_4_checks_design_trigger_and_knowledge(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo4 = stage2.split("4. Confira o arquivo:")[1].split("5.")[0]
        self.assertIn("- design trigger:", passo4)
        self.assertIn("`none` ou uma lista só de gatilhos da lista fechada", passo4)
        self.assertIn("`## Design` diferente de `-` quando há gatilho", passo4)
        self.assertIn("todo caminho de `## Knowledge` coberto por `## Files`", passo4)
        self.assertIn("Planner não entregou contract-rN", passo4)

    def test_step_4_has_a_single_planner_retry(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo4 = stage2.split("4. Confira o arquivo:")[1].split("\n5.")[0]
        self.assertIn("um único novo pedido ao Planner", passo4)
        self.assertIn("saída `contract-r(N+1).md`", passo4)
        self.assertIn("com o valor lido e o formato esperado", passo4)
        self.assertIn("no máximo um retry", passo4)
        self.assertIn("só os destinos de documentação, sem texto livre", REQUESTS["planner"])

    def test_contract_gate_shows_design_ontology_trigger_and_critique(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("`## Design` resumido", stage2)
        self.assertIn("Apresente `## Ontology` no gate `contract`", ONTOLOGY)
        self.assertIn("`design trigger`", stage2)
        self.assertIn("resumo da crítica", stage2)

    def test_changing_ontology_or_knowledge_after_approval_reopens_the_contract(self):
        self.assertPattern(
            SKILL,
            r"Mudar `## Knowledge` depois da aprovação.{0,120}contract-r\(N\+1\)`",
        )
        self.assertIn("Mudá-la depois da aprovação é mudança de comportamento ou escopo", ONTOLOGY)


class FireCriticContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critic_is_a_read_only_role(self):
        self.assertPattern(SKILL, r"`role:` é exatamente[^\n]*`Critic`")
        self.assertIn("| Critic | Lê ticket, contrato e repositório na base; aponta falhas do contrato; não altera nada.", SKILL)
        self.assertIn("Você só lê: não edita, não faz commit e não executa build nem testes.", SKILL)
        self.assertIn("fire-<RUN_ID>-critic-rN", SKILL)
        self.assertIn("Critico-rN=<nome>", SKILL)
        self.assertIn("Critico-rN=dismissed=<nome>", SKILL)

    def test_critique_only_with_trigger_and_isolated_context(self):
        self.assertIn("só quando `design trigger` não é `none`", SKILL)
        self.assertIn("critique contract-rN: not run: isolated_context", SKILL)
        self.assertIn("`phase: critique`", SKILL)
        self.assertIn("por si só, não aciona o gatilho", SKILL)
        self.assertIn("nenhuma expectativa pode introduzir requisito oculto, mesmo sem Critic", SKILL)

    def test_critique_phase_in_the_vocabulary(self):
        self.assertPattern(SKILL, r"`phase` só usa:[^\n]*`critique`")
        self.assertIn("critique", ff.PHASES)

    def test_critique_template_and_acceptance(self):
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

    def test_contract_without_expectation_id_outside_it_before_the_gate(self):
        # Regressão: o contract-r2 citava E<n> em Decisões e lacunas; o inputs.py só o recusou
        # depois da aprovação e da worktree, no gate `decision`.
        stage2 = SKILL.split("### 2. Derivar")[1].split("### 3.")[0]
        self.assertIn("Fora de Expectations, não cite os IDs `E<n>`, nem ao responder um achado que os cite", REQUESTS["planner"])
        passo4 = stage2.split("4. Confira o arquivo")[1].split("5. Crítica do contrato")[0]
        self.assertIn("`python3 <skill>/scripts/inputs.py --check <run_dir>/contract-rN.md` sai com 0", passo4)
        passo5 = stage2.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("com o lembrete de não citar `E<n>` fora de Expectations mesmo quando o achado o cita", passo5)

    def test_critique_capped_at_two_and_outside_the_round_limit(self):
        self.assertIn("No máximo 2 críticas por apresentação do gate `contract`", SKILL)
        self.assertIn("Críticas não contam no limit of 5 rodadas", SKILL)
        self.assertIn("achados residuais", SKILL)

    def test_critic_request_does_not_carry_the_planner_history(self):
        self.assertIn("Nunca envie o histórico, as respostas nem o texto de pedido do Planner", SKILL)

    def test_adjusting_with_a_blocking_finding_opens_a_new_contract(self):
        self.assertIn("critique contract-rN: REVISE → contract-r(N+1)", SKILL)
        self.assertIn("recomendada `Adjust`", SKILL)

    def test_limit_records_that_the_critique_does_not_prove_the_contract(self):
        self.assertIn("A crítica não prova o contrato", SKILL)
        self.assertIn("não promete revisão adversarial", SKILL)

    def test_resume_in_contract_or_critique_phase(self):
        resume = SKILL.split("Retomar de `paused` ou de queda:")[1]
        self.assertIn("Em `phase: contract` ou `critique`: contrato ou crítica com relatório válido no disco não é pedido de novo", resume)
        self.assertIn("retry único do passo correspondente da etapa 2, com saída nova", resume)


class FireKnowledgeContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_developer_receives_the_three_sections(self):
        stage4 = SKILL.split("### 4. Rodada: Developer")[1].split("### 5.")[0]
        template = REQUESTS["developer"]
        for section in ("`## Design`", "{{#ontology}}", "`## Knowledge`"):
            with self.subTest(section=section):
                self.assertIn(section, template)
        self.assertIn("sem a seção Expectations", stage4)
        for excerpt in ("destino documental vigente", "test_<id>__<cenário>", "formato dos documentos vizinhos"):
            self.assertIn(excerpt, template)

    def test_acceptance_requires_knowledge_in_the_diff(self):
        self.assertPattern(
            SKILL,
            r"diff `<base>\.\.HEAD` só em `## Files` e com todo caminho de `## Knowledge`",
        )

    def test_review_lens_gains_ontology_and_knowledge_questions(self):
        text = MODES["revisao"]
        self.assertIn("comportamento mudou sem axioma criado ou alterado", text)
        self.assertIn("axioma alterado sem critério que o justifique", text)
        self.assertIn("decisão de `## Design` sem destino em `## Knowledge`", text)

    def test_correction_inherits_sections_and_critique_from_the_origin(self):
        text = MODES["correcao"]
        self.assertIn("herda `## Design`, `## Ontology` e `## Knowledge`", text)
        self.assertIn("parte do contrato da origem", text)
        self.assertIn("não sobrescreve a base da correção", text)

    def test_final_summary_lists_ontology_and_knowledge(self):
        self.assertIn("riscos conhecidos, os documentos de `## Knowledge`", SKILL)
        self.assertIn("O resumo traz a `## Ontology` declarada", ONTOLOGY)


class FireOntologyContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critique_without_trigger_leaves_a_note(self):
        passo5 = SKILL.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("`- <ISO> critique contract-rN: waived (no trigger)`", passo5)
        self.assertIn("a nota de dispensada ou de não executada", SKILL)

    def test_ontology_detected_from_the_base_not_the_checkout(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("2. Grave `contract:")[0]
        self.assertIn("Com `ontology: yes` no perfil, leia agora `modos/ontologia.md`", stage2)
        passo1 = ONTOLOGY.split("## Etapa 2")[1].split("## Etapa 4")[0]
        self.assertIn("nunca pelo checkout", passo1)
        self.assertIn("cat-file -e <SHA>:ontologia.json", passo1)
        self.assertNotIn("ontology-tools", passo1)
        self.assertIn("show <SHA>:Makefile` traz a linha `ontology-diff:`", passo1)
        self.assertIn("`- <ISO> ontology: unavailable at base`", passo1)

    def test_contract_with_axiom_covers_the_index_in_files(self):
        self.assertPattern(
            ONTOLOGY,
            r"com `creates`, `changes` ou `retires`, `## Files` cobre o índice da base "
            r"\(o campo `indice` do `ontologia\.json` no SHA.{0,80}ontology-retirements\.json` com `retires`",
        )

    def test_developer_receives_the_ingestion_rule(self):
        template = REQUESTS["developer"]
        self.assertIn("`{{ontology_domain}}/<BC>/`, seguido de `make ontology-index`", template)
        self.assertIn("`make ontology-retire ID=<id> REASON=<motivo> TICKET=<ticket>`", template)

    def test_acceptance_by_set_equality_per_operation(self):
        stage4 = ONTOLOGY.split("## Etapa 4")[1].split("## Etapa 6")[0]
        self.assertIn("`make -s ontology-diff BASE=<SHA da base>` na worktree", stage4)
        self.assertIn("cada conjunto é igual ao declarado na operação correspondente", stage4)
        for pair in ("`creates` com `created`", "`changes` com `changed`", "`retires` com `retired`",
                     "`terms` com `terms_changed`"):
            self.assertIn(pair, stage4)
        self.assertNotIn("a união de `created`", stage4)
        self.assertIn("vazio quando `## Ontology` é `-`", stage4)
        self.assertIn("cita cada ID fora do declarado ou declarado e não entregue", stage4)

    def test_base_without_fingerprint_turns_off_the_check(self):
        stage4 = ONTOLOGY.split("## Etapa 4")[1].split("## Etapa 6")[0]
        self.assertPattern(
            stage4,
            r"`fingerprints_in_base: false`, a checagem não vale.{0,200}"
            r"sem tratar a entrega como inválida",
        )

    def test_qa_uses_the_axiom_test_as_evidence(self):
        self.assertIn("com o teste `test_<id>__*` executado por você", REQUESTS["qa"])
        self.assertNotIn("make verify", REQUESTS["qa"])

class FireProjectContractTest(unittest.TestCase):

    def test_selection_uses_the_script_and_the_project_gate(self):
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

    def test_stage_1_uses_open_and_teardown_keeps_the_recipe(self):
        stage1 = SKILL.split("### 1. Coletar")[1].split("### 2.")[0]
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertNotIn("ioreg -rd1", stage1)
        self.assertIn("saída 2 com `reason: identity unavailable` pausa antes de criar arquivos", stage1)
        # a skill instalada como plugin não está num repositório git: nada pode depender da raiz dela
        for script in SCRIPTS.glob("*.py"):
            self.assertNotIn("--show-toplevel", script.read_text(), script.name)
        identity = "`python3 <skill>/scripts/step.py identity`"
        self.assertIn(f"Rode {identity} e compare a linha `identity:` com o manifesto", TEARDOWN)
        # a correção não roda a seleção, logo não roda o `open`
        self.assertIn(f"obtenha a identidade e o campo `plugin` com {identity}; se não estiver disponível, pause antes de criar arquivos", MODES["correcao"])
        resume = SKILL.split("## Retomada e respostas")[1].split("## Limites")[0]
        self.assertIn(f"Recalcule a identidade com {identity}; identidade indisponível pausa, como na etapa 1.", resume)
        self.assertIn("a mesma identidade `environment` da execução, como na retomada", MODES["revisao"])

    def test_selection_freezes_the_profile(self):
        self.assertIn("python3 <skill>/scripts/project.py freeze <perfil> <run_dir>", SKILL)
        self.assertIn("nunca do arquivo da skill; a execução nunca troca de projeto", SKILL)
        self.assertIn("Saída 2 (cópia ausente, inválida ou com nome diferente da nota", SKILL)

    def test_live_run_belongs_to_the_project_of_the_request(self):
        activation = SKILL.split("## Ativação")[1].split("## Convenções")[0]
        for excerpt in ("selecione antes o projeto do pedido", "em `$FIRE_OUT/<TICKET>/` desse projeto",
                       "`python3 <skill>/scripts/project.py run <run_dir>`",
                       "execução com saída diferente de 0 fica fora da seleção, citada ao humano com a linha `reason:`",
                       "nesta busca, a seleção só filtra as execuções pelo projeto, sem pedir aprovação de comandos"):
            self.assertIn(excerpt, activation)
        self.assertIn("a etapa 1 reaproveita o perfil escolhido", activation)
        self.assertNotIn("a etapa 1 reaproveita essa seleção", activation)
        self.assertIn("| `runid` | escolha entre execuções elegíveis | uma opção por execução, com projeto, fase e data", SKILL)

    def test_copy_before_run_md_and_note_with_origin(self):
        selection = SKILL.split("## Seleção do projeto")[1].split("## Plataforma")[0]
        self.assertIn("e antes de gravar `run.md`, congele o perfil com", selection)
        self.assertIn("`- <ISO> project: <nome> from <caminho do perfil copiado>`", selection)
        self.assertIn("Depois de gravar `run.md`, confirme com `python3 <skill>/scripts/project.py run <run_dir>`", selection)
        self.assertNotIn("a linha `- <ISO> project: <nome>`.", SKILL)

    def test_resume_and_teardown_validate_the_run_profile(self):
        resume = SKILL.split("## Retomada e respostas")[1].split("Resposta do humano")[0]
        passo1 = TEARDOWN.split("\n1. ")[1].split("\n2. ")[0]
        for text in (resume, passo1):
            self.assertIn("`python3 <skill>/scripts/project.py run <run_dir>`", text)
        self.assertIn("saída diferente de 0 e fase atual terminal (`completed` ou `closed`): não grave nada, só informe a linha `reason:` e pare", resume)
        self.assertIn("em fase não terminal, grave `phase: paused` com a linha `reason:` em `next action` e pare", resume)
        self.assertIn("saída diferente de 0 recusa o teardown sem alterar nada", passo1)
        self.assertNotIn("saída 2", resume + passo1)
        self.assertNotIn("(ou o perfil legado)", SKILL)

    def test_repository_and_key_come_from_the_profile(self):
        self.assertIn("`repository` = `repository` do perfil", SKILL)
        self.assertNotIn("Verifique PROJ-n e repositório", SKILL)

    def test_stage_1_resume_and_gate_bind_the_profile(self):
        stage1 = SKILL.split("### 1. Coletar")[1].split("### 2.")[0]
        passo2 = stage1.split("\n2. ")[1].split("\n3. ")[0]
        self.assertIn(
            'Antes de criar `<run_dir>`, selecione o projeto; logo depois, e antes de gravar `run.md`, congele o perfil '
            '(ver "Seleção do projeto").',
            passo2,
        )
        self.assertIn("Descubra os perfis de modelo pelo adapter", stage1)
        self.assertNotIn("Descubra perfis pelo adapter", SKILL)
        selection = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "Saída 2 sem linha `reason:` (erro de uso) ou saída diferente de 0 e 2: mostre a saída do script e pause sem criar a execução. "
            "Com a escolha, rode de novo com `--name <escolhido>`",
            selection,
        )
        self.assertIn(
            "é execução inconsistente: a retomada pausa e o teardown recusa, sem alterar mais nada.",
            selection,
        )
        resume = SKILL.split("## Retomada e respostas")[1].split("Resposta do humano")[0]
        self.assertIn("Com saída 0, leia `run.md`, o perfil da linha `profile:` e a plataforma do perfil", resume)
        self.assertIn("A retomada não troca o projeto da execução: ele vem de `project.py run`.", resume)

    def test_skill_without_demo_ios_literals(self):
        LITERALS = ("demo-ios-fire", "DemoApp.xcodeproj", "sim-gate-delete",
                    "Swift e Foundation", "func test[", "`develop`", "origin/main",
                    "make verify SIMULATOR_DEVICE", "base: main @", "`realm`",
                    "make <alvo>", "'*Tests*'", "feat/PROJ-123")
        for name, text in (("SKILL", SKILL), ("qualification", QUALIFICATION), ("teardown", TEARDOWN),
                            ("base-alternativa", ALTERNATE_BASE)):
            for literal in LITERALS:
                with self.subTest(file=name, literal=literal):
                    self.assertNotIn(literal, text)

    def test_skill_cites_the_profile_fields(self):
        references = (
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
        for reference in references:
            with self.subTest(reference=reference):
                self.assertIn(reference, SKILL)

        for reference, text in (
            ("Branch listada em `forbidden_bases` é recusada.", ALTERNATE_BASE),
            ("com `teardown` diferente de `-`, rode-o com `{WORKTREE}` trocado pela worktree", TEARDOWN),
        ):
            with self.subTest(reference=reference):
                self.assertIn(reference, text)

    def test_skill_reads_the_platform(self):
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

    def test_skill_and_modes_without_platform_literals(self):
        LITERALS = ("xcrun", "xcodebuild", "simctl", "DerivedData", "deriveddata", "WorkspacePath", "xcodeproj",
                    "iPhone", "FIRE_SIM_DEVICE", "runtime", "simulator", "Simulador", "{SIMULATOR}", "No demo-ios")
        for name, text in (("SKILL", SKILL), ("correction", MODES["correcao"]), ("review", MODES["revisao"]),
                            ("qualification", QUALIFICATION), ("teardown", TEARDOWN),
                            ("base-alternativa", ALTERNATE_BASE)):
            for literal in LITERALS:
                with self.subTest(file=name, literal=literal):
                    self.assertNotIn(literal, text)

    def test_adapters_without_platform_tools(self):
        for host, text in ADAPTER_FILES.items():
            for literal in ("xcodebuild", "xcrun", "simctl", "CoreSimulatorService"):
                with self.subTest(host=host, literal=literal):
                    self.assertNotIn(literal, text)
        for host in ("claude-code",):
            self.assertIn("`tools` da plataforma do projeto", ADAPTER_FILES[host])

    def test_profile_stack_goes_in_with_its_own_number(self):
        stack = (ROOT / "tests/fixtures/projects/demo-ios.md").read_text().split("## Stack\n")[1]
        lines = [line for line in stack.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("3. "), lines[0])
        self.assertTrue(lines[1].startswith("4. "), lines[1])
        stage4 = SKILL.split("### 4. Rodada: Developer")[1].split("### 5.")[0]
        self.assertIn("2. O que o projeto já tem: procure extensão, helper, componente ou serviço antes de criar outro.\n"
                      "{{stack}}\n5. Um pacote que o projeto já declara.", REQUESTS["developer"])
        self.assertIn("as duas linhas de `## Stack`", stage4)
        self.assertNotIn("linha 3 de", SKILL)
        self.assertNotIn("linha 4 de", SKILL)

    def test_field_rule_excludes_repository_and_name(self):
        selection = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn("todo campo do perfil citado nesta skill, como `<campo>` ou pelo nome "
                      "(por exemplo, \"`test` do perfil\"), exceto `<repositório>` e `<nome>`, é o valor de "
                      "`<run_dir>/project.md`", selection)
        self.assertNotIn("todo `<campo>` citado nesta skill", SKILL)
        self.assertIn("`<repositório>` é o `repository:` de `run.md`", selection)
        self.assertIn("`<nome>` segue o contexto", selection)

    def test_project_gate_shows_reason_and_repository_of_each_candidate(self):
        selection = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "O gate mostra a linha `reason:` do script e, em cada opção, o `repository` do perfil candidato, "
            "da linha `candidate:` do script.",
            selection,
        )
        self.assertIn(
            "o diretório corrente não tem perfil; escolher <X> roda em <repositório de X>",
            selection,
        )

    def test_fire_projects_points_to_the_harness_profiles_folder(self):
        selection = SKILL.split("## Seleção do projeto")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "`FIRE_PROJECTS` e `FIRE_CONFIG` trocam essas pastas (uso do harness).",
            selection,
        )

    def test_teardown_reads_the_frozen_profile(self):
        teardown = TEARDOWN
        passo1 = teardown.split("\n1. ")[1].split("\n2. ")[0]
        self.assertIn("o perfil da linha `profile:`", passo1)
        self.assertIn("`teardown` é o único campo do perfil que executa comando", passo1)

    def test_worker_request_carries_no_unreplaced_placeholder(self):
        self.assertIn("placeholder sem troca", SKILL)
        self.assertIn('problems.append(f"unreplaced placeholder: {mark}")', REQUEST_PY)
        self.assertIn('raise request.Usage(f"field without a value:', ASSEMBLE_PY)

    def test_main_only_appears_in_the_injection_example(self):
        self.assertEqual(SKILL.count("`main`"), 1)
        self.assertIn("push em `main`, merge, transição do ticket", SKILL)

    def test_modes_do_not_cite_submission_or_develop(self):
        for mode in ("correcao", "revisao"):
            for literal in ("envio-externo", "develop"):
                with self.subTest(mode=mode, literal=literal):
                    self.assertNotIn(literal, MODES[mode])

    def test_correction_uses_the_origin_project(self):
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

    def test_review_resolves_the_run_project(self):
        text = MODES["revisao"]
        self.assertIn("project.py run <run_dir>", text)
        self.assertIn("recuse informando o `reason:`, sem gravar nada", text)

    def test_publication_follows_the_profile_handoff(self):
        self.assertIn("A publicação fica fora do Fire, à mão ou como diz o `handoff` do perfil", SKILL)
        self.assertNotIn("A publicação pertence ao fluxo separado", SKILL)


class FireFinalReviewF3Test(unittest.TestCase):
    def test_stage_1_confirms_with_nonzero_exit(self):
        selection = SKILL.split("## Seleção do projeto")[1].split("## Plataforma")[0]
        self.assertIn("confirme com `python3 <skill>/scripts/project.py run <run_dir>`; saída diferente de 0 grava `phase: paused`", selection)

    def test_stage_6_qualification_uses_the_mode(self):
        stage6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertIn("Em `mode: qualification`,", stage6)
        self.assertNotIn("Em qualificação,", stage6)

    def test_stage_1_qualification_mode_only_for_host(self):
        self.assertIn("Em qualificação de host, grave `mode: qualification`", SKILL)
        self.assertNotIn("Em qualificação, grave", SKILL)


class FireAuthorizationF4Test(unittest.TestCase):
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

    def test_decisions_convention_accepts_ref_execution(self):
        convention = SKILL.split("Cada decisão humana vira uma linha em `## Decisions` de `run.md`")[1].split("\n")[0]
        self.assertIn("`execution` (só para a autorização de execução)", convention)

    def test_format_accepts_approval_execution(self):
        line = '- 2026-11-12T10:00:00Z approval execution: "aprovo"\n'
        decision = ff.decisions(line)
        self.assertEqual([(d.kind, d.ref, d.reply) for d in decision],
                         [("approval", "execution", "aprovo")])

    def test_format_does_not_restrict_the_kind_by_the_ref(self):
        line = '- 2026-11-12T10:00:00Z adjustment execution: "volte"\n'
        self.assertEqual([(d.kind, d.ref) for d in ff.decisions(line)], [("adjustment", "execution")])

    def test_format_does_not_accept_an_unknown_ref(self):
        self.assertEqual(ff.decisions('- 2026-11-12T10:00:00Z aprovação autorizacao: "aprovo"\n'), [])

    def test_contract_audit_ignores_the_execution_authorization(self):
        text = ('- 2026-11-12T10:00:00Z approval contract-r1: "aprovo"\n'
                 '- 2026-11-12T10:00:00Z approval execution: "aprovo"\n')
        self.assertEqual(audit._approved_contract(text), "contract-r1.md")

    def test_contract_gate_catalog_carries_the_authorization_notice(self):
        catalog = SKILL.split("| Gate | Quando (`next action`)")[1].split("## Etapas")[0]
        self.assertIn(self.AVISO_DO_GATE, catalog)
        self.assertGreater(catalog.index(self.AVISO_DO_GATE), catalog.index("| `review-NN` |"))

    def test_step_7_says_the_authorization_is_not_its_own_gate(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo7 = stage2.split("\n7. Grave `phase: awaiting-contract`")[1].split("\n\n")[0]
        self.assertIn(
            "Depois apresente o gate `contract` pela operação `ask` "
            "(a autorização não é gate próprio).", passo7)

    def test_resume_presents_the_gate_again_with_the_same_text(self):
        resume = SKILL.split("## Retomada e respostas")[1].strip().split("\n\n")[0]
        self.assertIn(
            "Fase `awaiting-*` retomada sem resposta nova: reapresente o gate pela operação "
            "`ask` com o mesmo texto de antes (no `contract`, inclusive o aviso de "
            "autorização), sem tratá-lo como aprovação.", resume)

    def test_step_7_says_in_the_gate_that_approving_authorizes_the_run(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        passo7 = stage2.split("\n7. Grave `phase: awaiting-contract`")[1].split("\n\n")[0]
        self.assertIn(
            "Com `execution_authorization: contract` no perfil e sem `approval execution` em "
            "`## Decisions`, diga no gate que aprovar o contrato também autoriza, só nesta "
            "execução, build, testes e commits locais na worktree, apesar da regra do "
            "`AGENTS.md` do projeto.", passo7)
        self.assertLess(passo7.index("diga no gate"), passo7.index("Depois apresente o gate `contract`"))

    def test_approve_answer_records_the_authorization_with_the_same_answer(self):
        line = next(l for l in SKILL.splitlines() if l.startswith("| `awaiting-contract` | \"aprovo\" |"))
        self.assertIn(
            "registre `approval`; com `execution_authorization: contract` e sem `approval execution`, "
            "registre também `approval execution` com a mesma resposta; etapa 3", line)

    def test_without_authorization_no_workers_are_requested(self):
        stage3 = SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]
        opening = stage3.split("\n1. Grave `phase: worktree`")[0]
        self.assertIn(
            "Com `execution_authorization: contract`, sem `approval execution` em `## Decisions` não "
            "crie worktree nem peça nada ao Developer, ao QA ou ao Reviewer: volte ao gate "
            "`contract`.", opening)
        self.assertNotRegex(opening, r"\b(passo|etapa) \d")

    def test_developer_and_qa_requests_carry_the_authorization(self):
        # a autorização literal vem do request.py (AUTORIZACAO) e entra no bloco condicional dos dois modelos
        self.assertIn(self.FRASE_WORKER.split("; ")[0], REQUEST_PY)
        for template in ("developer", "qa"):
            self.assertIn("{{#authorization}}{{authorization}}{{/authorization}}", REQUESTS[template])
        self.assertIn('get("execution_authorization") == "contract"', ASSEMBLE_PY)

    def test_qa_request_carries_the_phrase_without_commit(self):
        self.assertIn(self.FRASE_QA.split("; ")[0], REQUEST_PY)
        self.assertNotIn("commits", self.FRASE_QA)

    def test_reviewer_request_carries_the_authorization_when_the_profile_requires(self):
        passo3 = MODES["revisao"].split("3. Monte o pedido")[1].split("4. Aceite")[0]
        self.assertIn("com `execution_authorization: contract` no perfil da execução, literalmente:", passo3)
        self.assertIn(f'"{self.FRASE_REVISOR}"', passo3)
        self.assertNotIn(self.FRASE_WORKER, passo3)
        self.assertNotIn("A autorização não muda o papel", passo3)
        self.assertIn("Você só lê: não edita, não faz commit e não executa build nem testes.", passo3)
        # R3 do PROJ-202: o `request.py assemble` tira os literais do modelo `pedidos/reviewer.md`
        self.assertIn("{{#reviewer_authorization}}" + self.FRASE_REVISOR + "{{/reviewer_authorization}}", REQUESTS["reviewer"])

    def test_correction_is_a_new_run_and_asks_for_its_own_authorization(self):
        passo2 = MODES["correcao"].split("Apresente o gate de contrato da skill")[1].split("3. **Worktree.**")[0]
        self.assertIn(
            "A correção é execução nova: com `execution_authorization: contract`, o gate pede a "
            "autorização de execução desta correção, e a `approval execution` da origem não "
            "vale aqui.", passo2)


class FireAdaptersGradleF4Test(unittest.TestCase):
    def test_adapters_with_allowlist_cite_the_executable_of_the_profile_commands(self):
        for host in ("claude-code",):
            with self.subTest(host=host):
                preconfiguration = next(l for l in ADAPTER_FILES[host].splitlines()
                                       if l.startswith("Preconfiguration:"))
                self.assertIn(
                    "executável dos comandos `test` e `gate` do perfil "
                    "(por exemplo `./gradlew`)", preconfiguration)


class FireSetupF4Test(unittest.TestCase):
    SETUP = (
        "Com `setup` diferente de `-`, o `step.py worktree` o roda a partir da "
        "worktree com `{WORKTREE}` trocado por ela e registra a nota `- <ISO> setup: "
        "<código>` em `run.md`; `setup:` diferente de 0 (saída 1) pausa antes dos recursos e "
        "do Developer, com o comando e a linha `erro:` em `next action`. A worktree já está "
        "no manifesto e o teardown a remove; arquivo que o preparo cria precisa ser ignorado "
        "pelo git do projeto, senão a worktree fica suja.")

    @staticmethod
    def _stage3():
        return SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]

    def test_platform_separates_profile_commands_from_platform_resources(self):
        platform = SKILL.split("## Plataforma")[1].split("## Qualificação de host")[0]
        self.assertIn(
            "Os comandos de build e teste vêm do perfil (`test`, `gate`); o "
            "preflight, os recursos que a plataforma cria por execução e o teardown deles vêm de "
            "`<skill>/plataformas/<plataforma>.md`", platform)
        self.assertNotIn("Build, teste, os recursos que a plataforma cria", SKILL)

    def test_stage_3_has_the_setup_step(self):
        passo = next(l for l in self._stage3().splitlines() if l.startswith("5. "))
        self.assertIn("`setup`", passo)
        self.assertIn(self.SETUP, passo)

    def test_already_recorded_worktree_redoes_a_setup_that_did_not_end_in_0(self):
        passo = self._stage3().split("\n2. ")[1].split("\n3. ")[0]
        self.assertEqual(
            passo,
            "Se a worktree já estiver registrada, confirme que a identidade (o `identity:` do "
            "`open` ou a recalculada na retomada) é igual a `environment` e rode o `step.py worktree <run_dir>` do passo 4: ele confere manifesto "
            "e branch, não recria recursos, cria `<insumos>` se falta e refaz o preparo do passo "
            "5 quando a nota `setup:` mais recente falta ou tem código diferente de 0. Recurso "
            "da plataforma ainda `-` no manifesto volta ao passo 6; com `guaranteed_worker_access: "
            "no` e `<run_dir>/probe.md` ausente ou com linha `falhou`, volte ao passo 7. Senão, "
            "grave `phase: build` e avance a rodada.")

    def test_correction_runs_step_worktree_after_writing_the_manifest(self):
        self.assertIn(
            "grave branch e worktree em `run.md` e no manifesto e rode "
            "`python3 <skill>/scripts/step.py worktree <run_dir>`", MODES["correcao"])

    def test_setup_comes_between_the_worktree_and_the_resources(self):
        stage3 = self._stage3()
        worktree = stage3.index("4. Crie a worktree")
        setup_text = stage3.index(self.SETUP)
        resources = stage3.index("Crie os recursos de `## Resources` da plataforma")
        self.assertLess(worktree, setup_text)
        self.assertLess(setup_text, resources)

    def test_stage_3_steps_stay_numbered_in_sequence(self):
        numbers = [int(m.group(1)) for m in re.finditer(r"^(\d+)\. ", self._stage3(), re.M)]
        self.assertEqual(numbers, list(range(1, 9)))
        stage3 = self._stage3()
        self.assertIn("\n6. Crie os recursos de `## Resources` da plataforma", stage3)
        self.assertIn("\n7. Se `guaranteed_worker_access: no`", stage3)
        self.assertIn("\n8. Grave `phase: build`, `round: 01`.", stage3)


class RepositoryCommandsTest(unittest.TestCase):
    """Os comandos de `.fire/project.md` podem ser de terceiros: nada roda antes da aprovação."""

    def test_commands_gate_comes_before_creating_the_run(self):
        selection = SKILL.split("## Seleção do projeto")[1].split("## Plataforma")[0]
        self.assertIn("Antes de criar `<run_dir>` e de rodar qualquer um deles, mostre todas as linhas `command:`, literais, "
                      "e apresente o gate `commands`", selection)
        self.assertIn("project.py approve <perfil> --hash <hash>", selection)
        self.assertIn("Sem aprovação, pare sem criar a execução", selection)
        self.assertLess(selection.index("gate `commands`"), selection.index("project.py freeze"))

    def test_commands_gate_belongs_to_the_human_in_autodrive(self):
        self.assertIn("Os gates de seleção (`host`, `project`, `commands`, `runid`)", SKILL)
        self.assertIn("| `commands` | `trust: pending` no `step.py open` | Approve os comandos; Não aprovar | none |", SKILL)


class FireResumeF5Test(unittest.TestCase):
    @staticmethod
    def _passo2():
        stage = SKILL.split("### 3. Preparar a worktree")[1].split("### 4.")[0]
        return next(l for l in stage.splitlines() if l.startswith("2. "))

    def test_step_2_returns_to_the_resources_and_the_probe(self):
        self.assertIn(
            "Recurso da plataforma ainda `-` no manifesto volta ao passo 6; com "
            "`guaranteed_worker_access: no` e `<run_dir>/probe.md` ausente ou com linha `falhou`, "
            "volte ao passo 7. Senão, grave `phase: build`", self._passo2())

    def test_shell_placeholder_does_not_count_as_unreplaced(self):
        self.assertIn('PLACEHOLDER = re.compile(r"(?<!\\$)\\{[A-Z]', REQUEST_PY)  # `${...}` de shell não conta
        self.assertIn("placeholder sem troca", SKILL)

class FireAutodriveDecisionsTest(unittest.TestCase):
    """Formato das decisões com autor `(pilot)`, ref `final`, e a regra M21 do auditor."""
    PILOT = '- 2026-11-13T14:02:10Z approval contract-r2 (pilot): "ok"\n'
    HUMAN = '- 2026-11-13T14:00:00Z approval execution: "aprovo"\n'
    FINAL = '- 2026-11-13T15:00:00Z approval final: "enviar"\n'

    @staticmethod
    def _m21(decisions, autodrive=None):
        header = "# Fire\n- ticket: PROJ-90021\n" + (f"- autodrive: {autodrive}\n" if autodrive else "")
        return [f.message for f in audit._audit_autodrive(f"{header}\n## Decisions\n{decisions}")
                if f.id == "M21"]

    def test_pilot_decision(self):
        decision = ff.decisions(self.PILOT)[0]
        self.assertEqual((decision.kind, decision.ref, decision.author, decision.reply),
                         ("approval", "contract-r2", "pilot", "ok"))

    def test_final_decision(self):
        decision = ff.decisions(self.FINAL)[0]
        self.assertEqual((decision.ref, decision.author, decision.reply), ("final", "", "enviar"))

    def test_human_decision_has_no_author(self):
        self.assertEqual([d.author for d in ff.decisions(self.HUMAN + self.PILOT)], ["", "pilot"])

    def test_final_adjustment_is_accepted_and_the_mark_only_counts_after_the_ref(self):
        self.assertEqual([(d.kind, d.ref) for d in ff.decisions('- 2026-11-13T15:00:00Z adjustment final: "mais um"\n')],
                         [("adjustment", "final")])
        self.assertEqual(ff.decisions('- 2026-11-13T14:09:00Z aprovação (pilot) contract-r2: "ok"\n'), [])

    def test_gate_mark_with_and_without_pilot_and_line_without_mark(self):
        text = ('- 2026-11-13T14:00:00Z approval contract-r1 [contract]: "aprovo"\n'
                 '- 2026-11-13T14:10:00Z limit contract-r1 [limit] (pilot): "aumentar para 10"\n'
                 '- 2026-11-13T14:20:00Z approval contract-r2: "ok"\n'
                 '- 2026-11-13T14:30:00Z adjustment review-01 (pilot): "fix F1"\n')
        self.assertEqual([(d.ref, d.gate, d.author, d.reply) for d in ff.decisions(text)],
                         [("contract-r1", "contract", "", "aprovo"),
                          ("contract-r1", "limit", "pilot", "aumentar para 10"),
                          ("contract-r2", "", "", "ok"),
                          ("review-01", "", "pilot", "fix F1")])

    def test_unknown_gate_mark_is_not_a_decision(self):
        self.assertEqual(ff.decisions('- 2026-11-13T14:00:00Z approval contract-r1 [outro]: "ok"\n'), [])

    def test_skill_documents_the_gate_mark(self):
        convention = SKILL.split("Cada decisão humana vira uma linha em `## Decisions` de `run.md`")[1].split("\n")[0]
        self.assertIn('<ref> [<gate>]: "<resposta em uma linha>"', convention)
        self.assertIn('<ref> [<gate>] (pilot): "<resposta>"', convention)

    def test_autodrive_is_an_optional_run_field(self):
        self.assertEqual(ff.RUN_OPTIONAL_FIELDS, ("autodrive",))
        self.assertNotIn("autodrive", ff.RUN_FIELDS)
        self.assertEqual(ff.fields("- autodrive: yes\n", ff.RUN_OPTIONAL_FIELDS), {"autodrive": "yes"})

    def test_golden_keeps_the_optional_field_without_creating_it(self):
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

    def test_m21_pilot_without_autodrive(self):
        self.assertEqual(len(self._m21(self.PILOT)), 1)
        self.assertEqual(len(self._m21(self.PILOT, autodrive="nao")), 1)

    def test_m21_final_with_pilot(self):
        findings = self._m21('- 2026-11-13T15:00:00Z approval final (pilot): "enviar"\n', autodrive="yes")
        self.assertEqual(len(findings), 1)
        self.assertIn("final", findings[0])

    def test_m21_autodrive_line_without_author(self):
        findings = self._m21(self.HUMAN + '- 2026-11-13T14:09:00Z approval contract-r1: "ok"\n', autodrive="yes")
        self.assertEqual(len(findings), 1)
        self.assertIn("contract-r1", findings[0])

    def test_m21_autodrive_valid(self):
        decisions = self.HUMAN + '- 2026-11-13T14:09:00Z approval contract-r1 (pilot): "ok"\n' + self.FINAL
        self.assertEqual(self._m21(decisions, autodrive="yes"), [])

    def test_m21_normal_run_is_not_reported(self):
        self.assertEqual(self._m21(self.HUMAN + '- 2026-11-13T14:09:00Z approval contract-r1: "aprovo"\n'
                                   + self.FINAL), [])


class FireAutodrivePilotTest(unittest.TestCase):
    """Formato de `pilot.md` e `pilot-NN.md` e a regra M22 do auditor."""
    JOURNAL = ("# Pilot PROJ-90021 20261113T140000Z\n"
              "| ISO | stage | event | decision | detail | ref |\n"
              "|---|---|---|---|---|---|\n"
              "| 2026-11-13T14:00:00Z | collect | stage-start | - | - | - |\n"
              "| 2026-11-13T14:02:10Z | contract | gate | Adjust | 2 menor: C1 borda, C2 ontologia | pilot-01.md |\n")
    PILOT = '- 2026-11-13T14:02:10Z approval contract-r2 (pilot): "ok"\n'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = Path(self.tmp.name)

    def _m22(self, journal=None, decisions=PILOT, files=("pilot-01.md",), autodrive="yes"):
        if journal is not None:
            (self.run_dir / "pilot.md").write_text(journal)
        for name in files:
            (self.run_dir / name).write_text("- gate: contrato\n")
        header = "# Fire\n- ticket: PROJ-90021\n" + (f"- autodrive: {autodrive}\n" if autodrive else "")
        text = f"{header}\n## Decisions\n{decisions}"
        return [f.message for f in audit._audit_pilot(self.run_dir, text) if f.id == "M22"]

    def test_pilot_rows(self):
        lines = ff.pilot_rows(self.JOURNAL)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1], ff.PilotRow("2026-11-13T14:02:10Z", "contract", "gate", "Adjust",
                                                 "2 menor: C1 borda, C2 ontologia", "pilot-01.md"))
        self.assertEqual((lines[1].stage, lines[1].ref), ("contract", "pilot-01.md"))

    def test_pilot_vocabularies(self):
        self.assertEqual(ff.STAGES, ("collect", "contract", "worktree", "build", "qa", "review", "final"))
        self.assertEqual(ff.EVENTS, ("stage-start", "gate", "report", "failure", "pause", "end"))
        self.assertEqual(ff.PILOT_ANSWER_FIELDS, ("run", "gate", "option", "answer", "rationale"))

    def test_m22_without_pilot_md(self):
        findings = self._m22()
        self.assertEqual(len(findings), 1)
        self.assertIn("pilot.md", findings[0])

    def test_m22_invalid_stage(self):
        findings = self._m22(self.JOURNAL.replace("| collect |", "| deploy |"))
        self.assertEqual(len(findings), 1)
        self.assertIn("deploy", findings[0])

    def test_m22_invalid_event(self):
        findings = self._m22(self.JOURNAL.replace("| stage-start |", "| retomada |"))
        self.assertEqual(len(findings), 1)
        self.assertIn("retomada", findings[0])

    def test_m22_nonexistent_ref(self):
        findings = self._m22(self.JOURNAL, files=())
        self.assertEqual(len(findings), 1)
        self.assertIn("pilot-01.md", findings[0])

    def test_m22_decision_without_gate(self):
        decisions = self.PILOT + self.PILOT.replace("r2", "r3").replace("14:02:10", "14:09:00")
        findings = self._m22(self.JOURNAL, decisions=decisions)
        self.assertEqual(len(findings), 1)
        self.assertIn("(pilot)", findings[0])

    def test_m22_decision_with_iso_other_than_the_gate(self):
        findings = self._m22(self.JOURNAL, decisions=self.PILOT.replace("14:02:10", "14:02:11"))
        self.assertEqual(len(findings), 1)
        self.assertIn("14:02:11", findings[0])

    def test_m22_valid(self):
        self.assertEqual(self._m22(self.JOURNAL), [])

    def test_m22_line_with_seven_columns(self):
        findings = self._m22(self.JOURNAL.replace("C1 borda, C2", "C1 | borda, C2"))
        self.assertTrue(any("malformada" in a for a in findings), findings)

    def test_m22_without_title(self):
        findings = self._m22(self.JOURNAL.split("\n", 1)[1])
        self.assertTrue(any("título" in a for a in findings), findings)

    def test_m22_empty_ref_becomes_a_line(self):
        journal = self.JOURNAL + "|t|contrato|gate|Ajustar|x||\n"
        self.assertEqual(ff.pilot_rows(journal)[-1].ref, "")
        findings = self._m22(journal)
        self.assertTrue(any("''" in a for a in findings), findings)

    def test_m22_hyphen_line_is_reported(self):
        findings = self._m22(self.JOURNAL + "| - | - | - | - | - | - |\n")
        self.assertTrue(any("'-'" in a for a in findings), findings)

    def test_m22_gate_ref_not_pilot_nn(self):
        findings = self._m22(self.JOURNAL.replace("pilot-01.md", "pilot.md"))
        self.assertTrue(any("pilot.md" in a and "ref" in a for a in findings), findings)

    def test_m22_only_applies_with_autodrive(self):
        self.assertEqual(self._m22(autodrive=None), [])
        self.assertEqual(self._m22(autodrive="nao"), [])


class AutodriveContractTest(unittest.TestCase):
    """Guards do modo `Fire autodrive`: o texto de `modos/autodrive.md` e os pontos de `SKILL.md` que o ativam."""
    assertPattern = FireProcessContractTest.assertPattern

    ADJUST_MARK = "ajuste em curso"

    def test_adjustment_in_autodrive_goes_to_the_human_and_completes_without_review(self):
        text = MODES["ajuste"].split("## Autodrive")[1]
        self.assertIn(self.ADJUST_MARK, text)
        self.assertIn("nenhum Pilot é recrutado", text)
        for gate in ("`contract`", "`limit`", "`decision`", "`review-NN`"):
            with self.subTest(gate=gate):
                self.assertIn(gate, text)
        self.assertIn("sem o desvio para `review` e sem o gate `final`", text)

    def test_autodrive_and_review_resume_respect_the_adjustment(self):
        self.assertIn("`modos/ajuste.md`", MODES["autodrive"].split("## Retomada")[1])
        self.assertIn("Com ajuste em curso (`modos/ajuste.md`), vale a revisão do Fire normal", MODES["revisao"])
        line = [l for l in SKILL.split("\n") if l.startswith("Com `autodrive: yes`, leia `modos/autodrive.md` (Retomada)")][0]
        self.assertIn("salvo com ajuste em curso", line)

    def test_skill_and_autodrive_cite_the_adjustment_exception(self):
        stage6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("1. Com `PASS`")[0]
        self.assertIn("`modos/ajuste.md`", stage6)
        pilot = SKILL.split("Com `autodrive: yes`, o Pilot responde os gates")[1].split("\n")[0]
        self.assertIn("`modos/ajuste.md`", pilot)
        opening = MODES["autodrive"].split("\n\n")[1]
        self.assertIn(self.ADJUST_MARK, opening)
        self.assertIn("`modos/ajuste.md`", opening)
    SECTIONS = ("Ativação", "Pilot", "Crítica do contrato", "Contrato sensível", "Política por gate", "Tetos", "Diário", "Gate final",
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

    def test_skill_activates_the_mode(self):
        self.assertPattern(SKILL, r"modos/autodrive\.md")
        self.assertPattern(SKILL, r"Fire autodrive para <tarefa>")
        self.assertPattern(self.section("Ativação", SKILL), r"/fire autodrive <tarefa>.{0,300}modos/autodrive\.md")

    def test_skill_catalog_has_the_final_gate(self):
        self.assertPattern(SKILL, r"\n\| `final` \|[^\n]*Submit for review[^\n]*Fix")

    def test_skill_conventions_role_stage_6_and_templates(self):
        conventions = self.section("Convenções", SKILL)
        self.assertPattern(conventions, r"`autodrive: yes`[^\n]*(opcional|ausente)")
        self.assertPattern(conventions, r"\(pilot\)")
        self.assertPattern(conventions, r"`final`")
        self.assertPattern(self.section("Papéis e transporte", SKILL), r"\n\| Pilot \|[^\n]*`pilot-NN\.md`")
        self.assertPattern(SKILL, r"`role:` é exatamente[^\n]*`Pilot`")
        stage6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertPattern(stage6, r"`autodrive: yes`.{0,400}`phase: review`")
        self.assertPattern(self.section("Modelos", SKILL), r"`autodrive: yes`[^\n]*opcional")

    def test_mode_has_the_sections_in_order(self):
        titles = re.findall(r"^## (.+)$", self.mode(), re.M)
        self.assertEqual(titles, list(self.SECTIONS))

    def test_critique_runs_on_every_autodrive_contract(self):
        passo5 = SKILL.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("com `autodrive: yes` ela roda também sem gatilho (`modos/autodrive.md`, \"Crítica do contrato\")",
                      passo5)
        self.assertIn("Sem gatilho e sem `autodrive: yes`, registre em `## Notes` a linha "
                      "`- <ISO> critique contract-rN: waived (no trigger)`", passo5)
        critique = self.section("Crítica do contrato")
        self.assertIn("roda a crítica em todo contrato, também com `design trigger: none`", critique)
        self.assertIn("a nota `waived (no trigger)` deixa de ser gravada", critique)
        self.assertIn("Fora do auto drive nada muda.", critique)
        self.assertIn("grave em `## Notes`, antes de recrutar o Critic, a linha literal "
                      "`- <ISO> critique contract-rN: no trigger (autodrive)`", critique)
        self.assertIn("`## Design` igual a `-` não muda o pedido nem o modelo de `contract-rN-critique.md`", critique)
        self.assertIn("ou com relatório de crítica válido no disco, não é criticado de novo: "
                      "a regra vale só para contrato sem essa nota e sem esse relatório", critique)

    def test_critique_always_on_keeps_waived_only_in_a_resumed_run(self):
        self.assertIn("sem crítica (não executada, ou dispensada, só em run retomado)",
                      self.section("Política por gate"))
        self.assertIn("contrato com nota `critique contract-rN:` de `waived`, de `not run` ou de resultado, "
                      "ou com relatório de crítica válido no disco, não é criticado de novo; sem nota e sem relatório, "
                      "a crítica roda mesmo sem gatilho", self.section("Retomada"))

    def test_pilot_sonnet_high_isolated_context_and_never_closes(self):
        pilot = self.section("Pilot")
        for term in ("sonnet", "high", "contexto isolado"):
            with self.subTest(term=term):
                self.assertIn(term, pilot)
        self.assertPattern(pilot, r"novo a cada gate")
        self.assertPattern(pilot, r"nunca encerra")

    def test_policy_has_the_seven_gates_and_never_closes(self):
        policy = self.section("Política por gate")
        for gate in self.GATES:
            with self.subTest(gate=gate):
                self.assertPattern(policy, rf"\n\| `{gate}` \|")
        self.assertPattern(policy, r"zero achados")
        self.assertPattern(policy, r"`minor`")
        # R1: o Pilot nunca encerra; só a seção do gate final humano lista Close.
        self.assertNotIn("Close", policy)
        self.assertPattern(self.section("Gate final"), r"Close")
        # R31: ninguém libera o nome no auto drive (o Pilot só lê, o Orchestrator não apaga branch);
        # Liberar reabriria o gate sem fim, então toda colisão é mecânica e vai ao final como falha.
        self.assertPattern(policy, r"\| `collision` \| Não vai ao Pilot[^\n]*caso mecânico[^\n]*colisão de nome")
        self.assertNotIn("Free the name and resume", policy)
        self.assertNotIn("próximo nome livre", policy)
        self.assertPattern(self.section("Pilot"), r"Os casos mecânicos[^\n]*toda colisão")

    def test_trust_is_mechanical_without_pilot(self):
        # PROJ-303/20261113T203814Z: o Pilot roda no run_dir e abriria o mesmo diálogo de confiança.
        self.assertNotIn("| `trust` |", self.section("Política por gate"))
        self.assertPattern(self.mode(), r"`trust` é mecânico e nunca vai ao Pilot[^\n]*`run_dir` ou à worktree[^\n]*Não confiar[^\n]*pause como o adapter[^\n]*`next action: confiar em <pasta> ou encerrar`")
        # M6: os adapters pausam em "Não confiar"; o auto drive mandava ao final como falha.
        self.assertNotRegex(self.mode(), r"`trust` é mecânico[^\n]*`final` como falha")
        self.assertPattern(SKILL, r"Orchestrator trata o `trust`, a `collision`, a `probe` e o `planner` pela regra mecânica")
        self.assertNotIn("`planner`, `collision`, `probe`", SKILL)
        self.assertNotIn("`collision`, `trust`, `probe`", SKILL)

    def test_pilot_request_carries_the_accepted_report(self):
        # Com o `-retry` ou o `-reask` aceito, o nome-base é o arquivo inválido: o Pilot decidiria sobre ele.
        request_doc = re.search(r"os caminhos absolutos de `run\.md`[^\n]*", self.section("Pilot")).group(0)
        self.assertIn("relatórios aceitos", request_doc)
        for name in ("contract-rN-critique-retry.md", "round-NN-build-retry.md", "round-NN-qa-reask.md", "review-NN-retry.md"):
            with self.subTest(name=name):
                self.assertIn(f"`{name}`", request_doc)
        self.assertPattern(request_doc, r"nunca o do nome-base inválido")

    def test_pilot_request_carries_context_proportional_to_the_gate(self):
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

    def test_pilot_has_no_close_and_has_fail(self):
        pilot = self.section("Pilot")
        catalog = re.search(r"o gate aberto, com o catálogo[^\n]*", pilot).group(0)
        self.assertPattern(catalog, r"sem `Close` e com o rótulo reservado `Fail`")
        self.assertPattern(catalog, r"`Fix a selection`[^\n]*`Approve without fixes`[^\n]*`Fail`")
        self.assertNotIn("Corrigir todos os blocking", catalog)
        self.assertPattern(pilot, r"`option` é um rótulo do catálogo enviado ou `Fail`, nunca `Close`")
        self.assertPattern(pilot, r"`Fail` é o rótulo reservado[^\n]*todo gate[^\n]*não gera linha em `## Decisions`[^\n]*`final \| falha`")
        self.assertPattern(pilot, r"literalmente: \"[^\n]*nunca encerra a execução[^\n]*`Fail`")

    def test_finding_that_only_rewrites_history_stays_open(self):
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

    def test_history_pending_only_applies_to_minor(self):
        # Decisão do humano (pós-t72): o blocking de histórico é Fail, não pendente.
        review = re.search(r"\| `review-NN` \|[^\n]*", self.section("Política por gate")).group(0)
        self.assertPattern(review, r"achado `minor` cuja correção só rewrites-history[^\n]*`deferred`")
        self.assertPattern(review, r"`deferred` vale só para `minor`[^\n]*`blocking`[^\n]*`Fail`[^\n]*gate `final` como falha")
        self.assertPattern(self.section("Pilot"), r"`deferred` em achado `blocking` é resposta inválida")

    def test_revision_cap_ignores_the_history_classification(self):
        cap = re.search(r"- No máximo 3 revisões de código[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(cap, r"classificação de histórico não se aplica[^\n]*`minor` pendente comum[^\n]*`blocking`[^\n]*falha")
        auto = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"não apresente o gate ao Pilot: siga os Tetos de `modos/autodrive\.md`")
        self.assertNotIn("pendente comum", auto)

    def test_critic_failure_in_autodrive_is_mechanical(self):
        # M3: o `decision` (Guide, Revise the contract) não serve na fase de contrato.
        self.assertPattern(
            self.section("Pilot"),
            r"Os casos mecânicos[^\n]*crítica que continua inválida depois do único novo pedido, ou `FIRE-BLOCKED` do Critic",
        )

    def test_mechanical_cases_go_straight_to_final(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"casos mecânicos[^\n]*direto ao gate `final`[^\n]*sem perguntar ao Pilot[^\n]*`planner`[^\n]*`limit`[^\n]*`blocking`")
        policy = self.section("Política por gate")
        self.assertPattern(policy, r"\| `planner` \| Não vai ao Pilot[^\n]*Ask again do Orchestrator[^\n]*segundo gate `planner`[^\n]*caso mecânico")
        # Resposta fixa: recrutar um Pilot para Ask again só repetiria a regra.
        self.assertPattern(pilot, r"O gate `planner` é mecânico e nunca vai ao Pilot[^\n]*nota `- <ISO> planner: re-asked \(mechanical\)`")
        self.assertNotIn("`decision`, `planner` e `review-NN` no lugar", SKILL)
        self.assertPattern(policy, r"\| `limit` \|[^\n]*segundo gate `limit` não vai ao Pilot")

    def test_limit_has_no_repeated_symptom_branch(self):
        policy = self.section("Política por gate")
        self.assertNotIn("Se o sintoma se repete", policy)
        self.assertPattern(policy, r"\| `limit` \|[^\n]*sintoma repetido não chega a este gate[^\n]*gate `final`")

    def test_limit_counts_pass_and_fix_round_as_progress(self):
        policy = self.section("Política por gate")
        self.assertPattern(policy, r"\| `limit` \|[^\n]*avançou[^\n]*`PASS`[^\n]*`adjustment review-NN`[^\n]*`adjustment final`[^\n]*sem avanço, Fail")

    def test_contract_cap_minor_is_pending_with_the_cap_reason(self):
        caps = self.section("Tetos")
        self.assertPattern(caps, r"`deferred` com o motivo `cap`[^\n]*só o motivo `rewrites-history` torna um pendente \"de histórico\"")
        self.assertPattern(self.section("Gate final"), r"com outro pendente, inclusive o `minor` do teto de contrato ou do teto de 3 revisões, Fix")

    def test_contract_only_asks_to_adjust_a_minor_that_changes_what_qa_measures(self):
        # R4 (PROJ-202): 8 das 14 revisões de contrato vieram de Adjust em crítica só de `minor`. O Tipo já vem do
        # Critic (`contract-rN-critique.md`); só `ontology` é redação. `contradiction` segue pedindo Ajustar: o C1 da
        # crítica r5 (cap 0,8×maximumDetentValue contra o teste 0,8×janela ±2 pt) é `contradiction` e antecipou o FAIL do QA r01.
        line = re.search(r"^\| `contract` \|[^\n]*", self.section("Política por gate"), re.M).group(0)
        self.assertPattern(line, r"\*\*zero achados a ajustar\*\*")
        self.assertPattern(line, r"Todo `blocking` e todo `minor` de tipo `premise`, `contradiction`, `edge-case` ou `unverifiable` vira Adjust")
        self.assertPattern(line, r"`minor` de tipo `ontology`[^|]*`deferred` com o motivo `docs-only`[^|]*sem nova crítica")
        self.assertNotRegex(line, r"Qualquer achado, `blocking` ou `minor`, vira Adjust")

    def test_wording_only_premise_with_pass_becomes_errata_without_a_round(self):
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

    def test_ontology_minor_at_the_contract_cap_gets_docs_only_and_not_cap(self):
        cap = re.search(r"- No máximo 3 revisões de contrato[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(cap, r"`deferred` com o motivo `cap` em cada `minor`[^\n]*`docs-only`[^\n]*`ontology`")

    def test_contract_cap_counts_the_core_revisions_and_applies_above_3(self):
        # R32: a crítica REVISE e o novo pedido abrem contract-rN sem o Pilot; o gate pode abrir em r4.
        cap = re.search(r"- No máximo 3 revisões de contrato[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(cap, r"contando também as que o núcleo abre sozinho[^\n]*crítica `REVISE`")
        self.assertPattern(cap, r"terceira revisão ou depois dela[^\n]*o Pilot não responde Adjust")

    def test_contract_cap_with_open_gap_is_a_mechanical_failure(self):
        # R33: lacuna não é achado; no teto, aprovar violaria a política e Adjust estouraria o teto.
        cap = re.search(r"- No máximo 3 revisões de contrato[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(cap, r"apenas `minor` pendente e nenhuma open gap[^\n]*o Pilot aprova")
        self.assertPattern(cap, r"Com `blocking` pendente ou open gap, o Orchestrator vai direto ao gate `final` como falha")
        self.assertPattern(self.section("Pilot"), r"Os casos mecânicos[^\n]*teto de contrato com `blocking` pendente ou open gap")

    def test_pilot_failure_waives_findings(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"salvo com `option: Fail`, que dispensa `## Findings`")

    def test_without_sonnet_preset_the_orchestrator_pauses_before_the_pilot(self):
        self.assertPattern(self.section("Pilot"), r"Sem preset ou perfil `sonnet` no host[^\n]*`phase: paused`[^\n]*antes de recrutá-lo")

    def test_activation_refuses_without_sonnet_preset_before_creating_the_run(self):
        # I7: a pausa só vinha no primeiro gate, depois do trabalho do Planner e do Critic.
        self.assertPattern(
            self.section("Ativação"),
            r"Sem preset ou perfil `sonnet` para o Pilot no host[^\n]*recusa, sem criar a execução",
        )

    def test_closing_at_final_writes_closed_even_on_success(self):
        # I8: `completed` sem push trava o teardown de Fire normal; `closed` não exige prova de push.
        final = self.section("Gate final")
        self.assertIn("| Close | registre `rejection final`; `phase: closed`, com sucesso ou falha", final)
        self.assertNotRegex(final, r"\| Close \|[^\n]*`phase: completed`")

    def test_reviewer_failure_in_autodrive_goes_to_final_as_failure(self):
        review = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(review, r"\*\*Falha do Reviewer:\*\*[^\n]*`FIRE-BLOCKED`[^\n]*gate `final` como falha")

    def test_catalog_final_gate_aligns_the_recommended_with_the_mode(self):
        self.assertPattern(SKILL, r"\| `final` \|[^\n]*a saída de `final\.py`, conforme `modos/autodrive\.md`")

    def test_collision_at_the_final_gate_writes_no_other_line(self):
        self.assertPattern(self.section("Gate final"), r"na `collision`[^\n]*sem gravar outra linha além do `adjustment final`")

    def test_autodrive_review_has_a_fixed_catalog_without_close(self):
        section = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(section, r"catálogo fixo[^\n]*`Fix a selection`[^\n]*`Approve without fixes`[^\n]*`Fail`[^\n]*sem `Close`")

    def test_skill_resume_leads_to_the_autodrive_mode(self):
        resume = self.section("Retomada e respostas", SKILL)
        self.assertPattern(resume, r"Com `autodrive: yes`, leia `modos/autodrive\.md` \(Retomada\) antes de reapresentar qualquer gate[^\n]*só o gate `final` vai ao humano")

    def test_skill_resume_excepts_the_mechanical_trust(self):
        resume = self.section("Retomada e respostas", SKILL)
        self.assertPattern(resume, r"os demais vão ao Pilot, salvo o `trust`, a `collision`, a `probe` e o `planner`, que são mecânicos \(`modos/autodrive\.md`\)")

    def test_stage_6_checks_the_final_state_of_the_pilots(self):
        stage6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertPattern(stage6, r"Revisores, Pilotos, retries e substitutos")

    def test_fixing_at_the_final_gate_resumes_from_the_stage_where_the_run_stopped(self):
        final = self.section("Gate final")
        self.assertPattern(final, r"\| Fix[^\n]*retome da etapa em que o run parou[^\n]*Com worktree, é a etapa 3 da skill[^\n]*preparo, recursos e sonda[^\n]*etapa 4[^\n]*Sem worktree[^\n]*`contract`[^\n]*`contract-r\(N\+1\)`")
        self.assertPattern(final, r"\| Fix[^\n]*`collision`[^\n]*orientação do humano vale como a resposta dele ao gate")

    def test_pilot_dismissed_after_validation_and_named_by_the_first_file(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"dispense-o depois de validar `pilot-NN\.md`")
        self.assertPattern(pilot, r"nome e o rótulo saem do número do primeiro arquivo do gate")
        self.assertPattern(pilot, r"único novo pedido, ao mesmo worker ou a um Pilot novo se ele já foi dispensado")

    def test_caps(self):
        caps = self.section("Tetos")
        for term in ("3 revisões de contrato", "3 revisões de código", "+5", "minor"):
            with self.subTest(term=term):
                self.assertIn(term, caps)
        self.assertPattern(caps, r"`adjustment final`.{0,200}zer|zer.{0,200}`adjustment final`")

    def test_counters_come_from_the_journal_after_the_last_final_adjustment(self):
        # M1: o teto de review-NN e os contract-rN da crítica não têm linha em `## Decisions`.
        zeroed = re.search(r"- Os tetos zeram[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(zeroed, r"linhas do `pilot\.md` com ISO posterior ao da última linha `adjustment final`")
        self.assertPattern(zeroed, r"`report` com `ref` `contract-rN`[^\n]*`review-NN`")
        self.assertNotIn("sem outro campo", zeroed)
        self.assertPattern(self.section("Retomada"), r"Reconstrua os tetos pelo `pilot\.md` e pelas notas do `planner`, como em Tetos")

    def test_second_planner_gate_resets_with_final_adjustment(self):
        # M2: depois de Revise the contract no final, o novo contrato tem direito a um Ask again.
        zeroed = re.search(r"- Os tetos zeram[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(zeroed, r"gate `planner` conta pelas notas `planner: re-asked \(mechanical\)`[^\n]*posterior ao mesmo `adjustment final`")
        self.assertPattern(self.section("Política por gate"), r"\| `planner` \|[^\n]*segundo gate `planner` desde o último `adjustment final`")

    def test_activation_refuses_qualification_and_correction_and_the_request_approves_the_run(self):
        activation = self.section("Ativação")
        self.assertPattern(activation, r"recusa[^\n]*`qualification`[^\n]*`correction`|`qualification`[^\n]*`correction`[^\n]*recusa")
        self.assertPattern(activation, r"o pedido[^\n]*é a `approval execution`")
        self.assertPattern(activation, r"`- autodrive: yes`")

    def test_final_gate_only_records_and_does_not_publish(self):
        final = self.section("Gate final")
        self.assertPattern(final, r"`Submit for review`[^\n]*não faz push nem MR")
        self.assertPattern(final, r"Fix[^\n]*Revise the contract[^\n]*Close")
        for line in ("approval final", "adjustment final", "rejection final"):
            with self.subTest(line=line):
                self.assertIn(line, final)
        self.assertNotRegex(final, r"\(pilot\)(?!`)", "o gate final é do humano")

    def test_invalid_pilot_gets_a_single_request_and_then_fails(self):
        self.assertPattern(
            self.section("Pilot"),
            r"`pilot-NN\.md`[^\n]*inválido[^\n]*único novo pedido[^\n]*gate `final` como falha",
        )

    def test_validation_crosses_answer_and_findings(self):
        # I5: `fix F1` com F2 marcado `fix`, ou `deferred` com motivo livre, passavam na validação.
        validation = re.search(r"- Valide `pilot-NN\.md`[^\n]*", self.section("Pilot")).group(0)
        self.assertPattern(validation, r"ids de `answer: corrigir …` são exatamente os achados com ação `fix`")
        self.assertPattern(validation, r"`Approve without fixes` vem sem achado `fix`")
        self.assertPattern(validation, r"`deferred` só leva o motivo `rewrites-history` ou `docs-only`, no `review-NN`; `docs-only`, no `contract`, só em achado `minor` de tipo `ontology` \(confira o Tipo na crítica\); `cap`, no teto de contrato")

    def test_resume_does_not_reapply_a_pilot_already_in_the_journal(self):
        # I6: `gate:` não traz a ref; o pilot-01.md do contract-r1 passaria pelo gate `contract` do r2.
        self.assertPattern(
            self.section("Retomada"),
            r"`pilot-NN\.md` válido para o gate[^\n]*nenhuma linha `gate` do `pilot\.md` o cita em `ref`",
        )

    def test_pilot_decision_line_format(self):
        self.assertIn('- <ISO> <tipo> <ref> [<gate>] (pilot): "<resposta>"', self.section("Pilot"))

    def test_pilot_nn_template_carries_the_harness_fields(self):
        template = self.block(self.section("Pilot"))
        self.assertEqual(set(ff.fields(template, ff.PILOT_ANSWER_FIELDS)), set(ff.PILOT_ANSWER_FIELDS))
        self.assertIn("| Id | Severity | Action | Reason |", template)
        for action in ("fix", "reject"):
            self.assertIn(f"| {action} |", template)

    def test_journal_uses_the_harness_vocabulary(self):
        journal = self.section("Diário")
        for term in (*ff.STAGES, *ff.EVENTS):
            with self.subTest(term=term):
                self.assertIn(f"`{term}`", journal)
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
        titled, malformed = ff.pilot_malformed(example)
        self.assertTrue(titled)
        self.assertEqual(malformed, [])
        lines = ff.pilot_rows(example)
        self.assertTrue(lines)
        for line in lines:
            self.assertIn(line.stage, ff.STAGES)
            self.assertIn(line.event, ff.EVENTS)
            if line.event == "gate":
                self.assertRegex(line.ref, r"pilot-\d+\.md")

    def test_two_failed_attempts_go_to_the_final_gate_as_failure(self):
        self.assertPattern(
            self.section("Tetos"),
            r"duas tentativas sem sucesso[^\n]*continua parando o run[^\n]*gate `final` como falha[^\n]*Pilot não responde",
        )

    def test_resume_executes_the_effect_of_an_already_written_decision(self):
        # Queda entre gravar a decisão e mudar a fase: sem esta regra, a fase `awaiting-*` reabria o gate
        # e um Pilot novo gravava uma segunda decisão, talvez diferente.
        resume = self.section("Retomada")
        self.assertPattern(resume, r"Decisão gravada e efeito interrompido[^\n]*linha `gate` no `pilot\.md` posterior à última linha `report`")
        self.assertPattern(resume, r"Não recrute Pilot nem grave outra linha: execute a ação dessa decisão[^\n]*`Fail`, a ida ao gate `final`")
        self.assertPattern(resume, r"já deixou no disco[^\n]*não se repete")
        # Depois de um Approve, o run espera no gate `final` com a linha `gate` ainda posterior ao último relatório.
        self.assertPattern(resume, r"Decisão gravada e efeito interrompido[^\n]*os dois estados de espera do gate `final` são humanos")

    def test_resume_does_not_change_the_mode(self):
        self.assertPattern(self.section("Retomada"), r"`autodrive`[^\n]*não")

    def test_autodrive_review(self):
        review = MODES["revisao"]
        for term in ("autodrive", "phase: delivery", "gate `final`"):
            with self.subTest(term=term):
                self.assertIn(term, review)

    def test_autodrive_review_cap(self):
        section = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertIn("terceiro", section)
        self.assertIn("adjustment final", section)
        self.assertNotIn("review-03", section)
        self.assertPattern(section, r"não[^\n]*(apresente|vai|leve)[^\n]*Pilot")
        self.assertIn("siga os Tetos de `modos/autodrive.md`", section)
        self.assertPattern(section, r"até o teto de 3")

    def test_notify_never_pauses(self):
        self.assertIn("notify", ADAPTERS_README)
        self.assertIn("nunca pausa", ADAPTERS_README)
        self.assertPattern(self.section("Diário"), r"`notify`[^\n]*`notify: yes`")

    def test_pause_goes_in_the_journal_and_the_notice(self):
        # O humano está ausente no auto drive: pausa sem evento nem aviso fica muda fora do Claude Code.
        journal = self.section("Diário")
        self.assertPattern(journal, r"`pause` marca toda gravação de `phase: paused`[^\n]*`next action` no `detalhe`")
        self.assertPattern(journal, r"`notify`[^\n]*marcos:[^\n]*pausa")
        self.assertPattern(ADAPTERS_README, r"`notify`[^\n]*marcos do auto drive[^\n]*pausa")

    def test_no_adapter_has_a_notice(self):
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                self.assertRegex(text, r"\| `notify` \| no \|")

    def test_minor_only_round_is_unique(self):
        # Meio-termo (decisão do humano, 2026-11-16): nit não abre sozinho ciclo após ciclo de build, QA e revisão.
        cap = re.search(r"- No máximo uma rodada de correção só de `minor`[^\n]*", self.section("Tetos")).group(0)
        self.assertPattern(cap, r"`adjustment review-NN \(pilot\)`[^\n]*sem `blocking`")
        self.assertPattern(cap, r"seguinte também sem `blocking` não vai ao Pilot[^\n]*gate `final`[^\n]*`minor` adiados")
        self.assertPattern(cap, r"Com algum `blocking`[^\n]*corrige todos, `minor` inclusive")
        self.assertPattern(self.section("Política por gate"), r"revisão de código só com `minor`[^\n]*no máximo uma rodada")
        self.assertPattern(cap, r"grave `final \| stage-start` com a decisão `minor deferred`")
        auto = MODES["revisao"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"segunda revisão só de `minor`, não apresente o gate ao Pilot")

    def test_claude_code_autodrive_probe(self):
        claude_code = ADAPTER_FILES["claude-code"]
        self.assertIn("autodrive", claude_code)
        self.assertIn("código 0", claude_code)
        # Código 0 e `probe.md` válido decidem sozinhos: recrutar um Pilot só repetiria a regra.
        self.assertPattern(claude_code, r"Orchestrator responde o gate `probe` pela regra mecânica[^\n]*sem Pilot")
        self.assertPattern(self.section("Política por gate"), r"\| `probe` \| Não vai ao Pilot[^\n]*código 0[^\n]*caso mecânico")
        self.assertNotIn("`planner`, `probe` e `review-NN`", SKILL)


class FireRunAnalysisProj304Test(unittest.TestCase):
    """Regras que fecham os achados da análise do run PROJ-304 (autodrive, demo-ios)."""

    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(re.search(pattern, text, re.S), message or f"padrão ausente: {pattern}")

    def section(self, title):
        return MODES["autodrive"].split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]

    def test_m1_profile_command_that_does_not_run_goes_to_the_decision_gate(self):
        self.assertPattern(SKILL, r"Comando do perfil que não roda no repositório[^\n]*ninguém troca `test` nem "
                                  r"`gate` por conta própria[^\n]*gate `decision`")
        self.assertIn("`- <ISO> effective gate: <comando completo>`", SKILL)
        self.assertPattern(SKILL, r"\| `decision` \|[^\n]*comando do perfil que não roda no repositório")
        # o QA e a validação do PASS aceitam o comando da nota, e só ele
        self.assertPattern(MODES["revisao"], r"com a nota `effective gate:` de `## Notes`, o comando dela")
        self.assertPattern(SKILL, r"daí em diante ele vale, em toda rodada, no lugar do campo do perfil, no pedido e na validação do `PASS`")
        self.assertIn("`effective test:`", SKILL)

    def test_m2_evidence_harness_stays_in_evidence_and_leaves_the_worktree(self):
        qa = REQUESTS["qa"]
        self.assertPattern(qa, r"Harness de evidência[^\n]*fonte também fica em `\{\{run_dir\}\}/\{\{prefix\}\}<nome>`"
                               r"[^\n]*remove da worktree e `git status --porcelain` volta vazio com o mesmo `HEAD`")
        self.assertPattern(qa, r"`## Observations` diz que o harness não faz parte do commit")
        # o teste permanente continua exigindo commit do Developer
        self.assertPattern(qa, r"Teste novo, que você propõe como cobertura permanente[^\n]*só vale depois do "
                               r"Developer incluí-lo em commit")

    def test_m2_generator_in_qa_comes_back_clean(self):
        self.assertPattern(REQUESTS["qa"], r"comando que regrava arquivo do repositório \(gerador de código\) é seguido de "
                                  r"`git status --porcelain`, que precisa voltar vazio")

    def test_m3_test_list_uses_extended_regex_and_predictable_name(self):
        self.assertIn("`python3 <skill>/scripts/rounds.py before <run_dir>`", SKILL)
        self.assertIn("`tests-before-rNN.txt`", SKILL)

    def test_m4_open_and_resolved_gap_have_their_own_format(self):
        for format_name in ("`- open gap: <o que falta> (decides: <quem>)`",
                        "`- resolved gap: <o que faltava> (reading: <qual>; reason: <por quê>)`",
                        "`- note: <texto>`"):
            with self.subTest(format_name=format_name):
                self.assertGreaterEqual(REQUESTS["planner"].count(format_name), 2)  # literal e explicação do modelo
        self.assertIn("Só `open gap` exige decisão antes da aprovação do contrato.", SKILL)
        policy = self.section("Política por gate")
        self.assertPattern(policy, r"nenhuma linha `open gap:`[^|]*`resolved gap:` e `note:` não bloqueiam")
        self.assertPattern(policy, r"leitura que amplia o escopo do ticket é `open gap` e vira Adjust")
        self.assertPattern(self.section("Pilot"), r"`## Gaps` traz uma linha `\| gap \| class \| decision \|`")

    def test_m5_docs_only_minor_does_not_open_a_round(self):
        policy = self.section("Política por gate")
        self.assertPattern(policy, r"`minor` puramente documental[^.]*não abre rodada[^.]*`deferred` com o motivo "
                                     r"`docs-only`[^.]*`minor` adiado")
        self.assertPattern(policy, r"minor` documental, nos termos do parágrafo acima, recebe `deferred`")
        self.assertPattern(self.section("Pilot"), r"`deferred` leva o motivo `rewrites-history` ou `docs-only` no `review-NN`")
        self.assertPattern(self.section("Gate final"), r"os `minor` adiados \(os pendentes `docs-only` entram aqui\)")

    def test_final_gate_brings_the_qa_observations(self):
        self.assertPattern(self.section("Gate final"), r"observações do QA da última rodada \(`## Observations` de "
                                                      r"`round-NN-qa.md`")

    def test_reviewer_describes_the_final_state_and_the_developer_fixes_the_finding(self):
        review = MODES["revisao"]
        self.assertPattern(review, r"a Sugestão descreve o estado final do trecho[^\n]*com a Sugestão aplicada, o Achado "
                                    r"deixa de valer")
        self.assertPattern(review, r"Corrija o que o Achado descreve; a Sugestão é um caminho, não o limite")

    def test_reviewer_cites_path_line_and_inferred_stays_in_the_observations(self):
        review = MODES["revisao"]
        self.assertPattern(review, r"Todo achado cita em `Local` o `caminho:linha`[^\n]*`- inferred: ")
        self.assertPattern(review, r"scripts/rounds\.py review <run_dir>")
        self.assertPattern(review, r"- inferred: <só quando houver")

    def test_b2_request_is_kept_and_the_check_leaves_a_note(self):
        self.assertIn("`<run_dir>/requests/<papel em minúsculas>-rNN.md`", SKILL)
        self.assertIn("o novo pedido leva `-retry` (Developer, Critic, Reviewer) ou `-reask` (QA) antes de `.md`", SKILL)
        self.assertIn("o script grava em `## Notes` a linha `- <ISO> request <papel>-rNN: request.py 0`", SKILL)
        self.assertNotIn("e registre em `## Notes` a linha `- <ISO> pedido", SKILL)

    def test_b2b_request_written_once_and_the_worker_reads_from_the_file(self):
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

    def test_b3_exact_developer_command_with_the_run_resource(self):
        self.assertPattern(REQUESTS["developer"], r"Em `## Checks`, escreva o comando exato de cada verificação, copiado do terminal")
        self.assertPattern(SKILL, r"destino desta execução \(o RUN_ID ou o UDID registrado em `environment.md`\) nos "
                                  r"comandos do `test` e do `gate` em `## Checks`, quando a "
                                  r"plataforma define placeholder de recurso")
        self.assertPattern(SKILL, r"os demais comandos de `## Checks` \(item listado\): confira que usam o recurso "
                                  r"desta execução")

    def test_b5_ios_platform_declares_visual_validation(self):
        text = (ROOT / "skills/fire/plataformas/ios-simulator.md").read_text()
        section = text.split("## Visual validation", 1)[1].split("\n## ", 1)[0]
        for excerpt in ("Harness de tela real", "Não dá `PASS` em expectativa de tela inteira", "alertas de permissão do sistema",
                       "xcresulttool get test-results summary", "- reproducible variants:", "fire-measurements/1"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)
        self.assertIn("`## Visual validation` da plataforma", SKILL)


class AutodriveFindingsProj305Test(unittest.TestCase):
    """Guards das correções da análise do autodrive do PROJ-305."""

    def test_final_gate_comes_from_a_script_and_repeats_what_decides_in_the_question(self):
        final = MODES["autodrive"].split("## Gate final", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`python3 <skill>/scripts/final.py <run_dir>`", final)
        self.assertIn("Mostre a saída integral antes da pergunta", final)
        self.assertIn("Use a recomendação impressa", final)
        self.assertIn("Repita na própria pergunta", final)

    def test_fix_without_guidance_keeps_the_gate_open(self):
        mode = MODES["autodrive"]
        answer = next(line for line in mode.splitlines() if line.startswith("| Fix sem orientação |"))
        self.assertIn("`phase: awaiting-decision`", answer)
        self.assertIn("`next action: orientar o adjustment final`", answer)
        self.assertIn("somente depois de receber a orientação", answer)
        resume = mode.split("## Retomada", 1)[1]
        self.assertIn("`next action: orientar o adjustment final`: retome a pergunta de orientação", resume)
        # Queda entre a decisão final e o efeito: aplica o efeito pela linha já gravada, sem nova pergunta.
        self.assertIn("Uma resposta final já registrada em `final | fim` após a última abertura encerra a pergunta", resume)
        self.assertIn("Se o efeito já deixou contrato ou rodada nova no disco, continue de lá", resume)
        self.assertIn("Use `final-N-abertura` para a abertura e `final-N-resposta` para a resposta", mode)
        self.assertIn("scripts/record.py resume", SKILL)

    def test_reduced_qa_only_for_a_test_adjustment(self):
        self.assertIn("QA reduzido, só para ajuste que muda apenas teste", SKILL)
        self.assertIn("`git diff --name-only <commit do PASS>..HEAD` lista só caminhos de `test_paths`", SKILL)
        self.assertIn("`- <ISO> reduced qa rNN: <commit do PASS>..<HEAD>`", SKILL)
        self.assertIn("`evidence/rNN-discriminates.txt`", SKILL)
        self.assertIn("`inherited rMM` na evidência", SKILL)
        self.assertIn("Arquivo fora de `test_paths` ou contraprova que não discrimina: QA completo", SKILL)

    def test_test_only_minor_does_not_open_a_round(self):
        policy = MODES["autodrive"].split("## Política por gate", 1)[1].split("| Gate |", 1)[0]
        self.assertIn("título de teste ou código de teste, sem mudar código de produto", policy)
        self.assertIn("o QA da última rodada provou o comportamento com evidência própria", policy)

    def test_new_test_enters_the_canonical_gate(self):
        self.assertIn("`## New tests` da plataforma", SKILL)
        self.assertIn("o QA confere a seleção no arquivo e executa o teste novo, e o Reviewer confere no log e nos artefatos que o gate "
                      "o executou", SKILL)
        self.assertIn("o teste novo roda no `gate`", MODES["revisao"])
        ios = (ROOT / "skills/fire/plataformas/ios-simulator.md").read_text()
        section = ios.split("## New tests", 1)[1].split("\n## ", 1)[0]
        for excerpt in ("DemoAppFastTests.xctestplan", "FAST_SWIFT_TESTING_SUITES", "`## Files`"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)

    def test_expectations_does_not_prescribe_the_test_method(self):
        self.assertIn("Expectations descreve comportamento observável e não prescreve o método do teste permanente", REQUESTS["planner"])
        self.assertIn("vai em Intent ou Context, que o Developer recebe", REQUESTS["planner"])
        self.assertIn("nunca o texto de uma expectativa como exigência sobre o método do teste", MODES["revisao"])

    def test_autodrive_run_md_is_written_by_literal_path_to_open_the_panel(self):
        activation = MODES["autodrive"].split("## Ativação", 1)[1].split("\n## ", 1)[0]
        self.assertIn("O painel `/fire-painel` abre sozinho quando a ferramenta `Write` ou `Edit` grava `run.md`", activation)
        self.assertIn("caminho absoluto literal", activation)
        self.assertIn("nunca por `cat > \"$RD/run.md\"`", activation)


class FireProbeReturnTest(unittest.TestCase):
    def test_probe_literal_asks_for_the_return_line(self):
        self.assertIn("Execute, sem alterar nem reescrever, `sh '{{skill}}/scripts/probe.sh' '{{worktree}}' '{{inputs_dir}}' "
                      "'{{run_dir}}/probe.md' {{probe}}` e devolva a saída e o código de saída. Por fim, responda numa linha "
                      "só `FIRE-DONE {{run_dir}}/probe.md`, ou `FIRE-BLOCKED {{run_dir}}/probe.md <motivo>` se não "
                      "conseguiu executar o script.", REQUESTS["probe"])

class FireStepWrapperAdapterTest(unittest.TestCase):
    def test_claude_code_chains_the_next_script_to_wait(self):
        cc = ADAPTER_FILES["claude-code"]
        for excerpt in ("wait.py --name <nome> <saída> && python3 <skill>/scripts/inputs.py --check <run_dir>/contract-rN.md && cat <saída>",
                       "wait.py --name <nome> <saída> && python3 <skill>/scripts/rounds.py qa <run_dir>"):
            self.assertIn(excerpt, cc)
        self.assertNotIn("&& python3 <skill>/scripts/step.py build", cc)
        # a frase que test_isolation fixa continua
        self.assertIn("execute sem alterar nem reescrever `python3 <skill>/scripts/wait.py --name <nome> <saída>`", cc)

    def test_claude_code_waits_in_the_same_turn_as_the_request(self):
        cc = ADAPTER_FILES["claude-code"]
        self.assertIn("Na mesma mensagem do `Agent` ou do `SendMessage`", cc)
        self.assertNotIn("agentId", cc)
        self.assertNotIn("o caminho do transcript do worker", cc)
        self.assertIn("Código 3", cc)

    def test_claude_code_requests_before_waiting(self):
        cc = ADAPTER_FILES["claude-code"]
        self.assertNotIn("chamada Bash paralela", cc)
        self.assertNotIn("mesmo antes de o `Agent` criá-lo", cc)
        self.assertIn("primeiro o `Agent` ou o `SendMessage`, depois a chamada Bash", cc)
        self.assertIn("O nome devolvido pelo `Agent` é o `name` passado", cc)

    def test_claude_code_only_stops_an_active_worker(self):
        dismiss = ADAPTER_FILES["claude-code"].split("## Dismiss", 1)[1]
        self.assertIn("`worker: stopped`", dismiss)
        self.assertIn("`worker: active`", dismiss)
        self.assertIn("TaskStop(<nome>)", dismiss)

class OpenCandidatesTest(unittest.TestCase):
    def test_project_gate_uses_the_candidate_line(self):
        self.assertIn("da linha `candidate:` do script", SKILL)
        self.assertIn("em cada opção, o `repository` do perfil candidato", SKILL)
        self.assertNotIn("lido do arquivo do candidato na pasta de perfis", SKILL)


class PlatformArtifactsTest(unittest.TestCase):
    def test_ios_says_who_copied_the_summaries(self):
        ios = (ROOT / "skills/fire/plataformas/ios-simulator.md").read_text(encoding="utf-8")
        self.assertNotIn("que ele copiou", ios)
        self.assertIn("resumos de `xcresult` que o `step.py gate` copiou", ios)


if __name__ == "__main__":
    unittest.main()


class FireAssembledRequestTest(unittest.TestCase):
    def test_skill_orders_assembling_the_four_requests(self):
        self.assertIn("python3 <skill>/scripts/request.py assemble <run_dir> <Papel>", SKILL)
        self.assertIn("na mesma chamada Bash", SKILL)
        for role in ("Planner", "Probe", "Developer", "QA", "Critic"):
            with self.subTest(role=role):
                self.assertIn(f"request.py assemble <run_dir> {role}", SKILL)
        self.assertIn("request.py assemble <run_dir> Reviewer", MODES["revisao"])
        self.assertIn("request.py assemble <run_dir> Pilot --gate <gate>", MODES["autodrive"])

    def test_reader_literals_in_the_docs_and_templates_are_the_same(self):
        # R3 do PROJ-202: o modelo é o que o worker lê; a doc diz o que ele leva, e os dois não podem divergir
        literal = re.compile(r'literalmente:? "([^"]+)"')
        pilot = MODES["autodrive"].split("\n## Pilot\n", 1)[1].split("\n## ", 1)[0]
        passo3 = MODES["revisao"].split("\n3. ", 1)[1].split("\n4. ", 1)[0]
        fix = MODES["revisao"].split("## Review de correção", 1)[1].split("\n## ", 1)[0]
        passo5 = re.search(r"^   - Com `isolated_context: yes`, grave `phase: critique`[^\n]*", SKILL, re.M).group(0)
        for template, excerpt, how_many in (("pilot", pilot, 1), ("reviewer", passo3, 6), ("reviewer", fix, 1),
                                        ("critic", passo5, 1)):
            findings = literal.findall(excerpt)
            self.assertEqual(len(findings), how_many, template)
            for frase in findings:
                with self.subTest(template=template, frase=frase[:50]):
                    self.assertIn(frase.replace("review-MM", "review-{{mm}}"), REQUESTS[template])

    def test_skill_no_longer_has_the_worker_literals(self):
        for literal in ("Work only in `directory:`: enter it", "Registre cada requisito uma vez",
                        "Não rode o gate canônico", "O shell dos seus comandos é zsh",
                        "Escreva o menor código que cumpre o contrato"):
            with self.subTest(literal=literal):
                self.assertNotIn(literal, SKILL)
                self.assertTrue(any(literal in text for text in (*REQUESTS.values(), REQUEST_PY)))

    def test_stage_1_planner_receives_the_stage_2_request(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("ao Planner recrutado na etapa 1", stage2)
        self.assertNotIn("recrute `fire-<RUN_ID>-planner-rN`", stage2)

    def test_planner_template_triggers_keep_without_opening_a_critique(self):
        self.assertIn("ou registre uma decisão técnica relevante sem abrir crítica.", REQUESTS["planner"])


class FireOpenSheetTest(unittest.TestCase):
    """Alvo 12: o Orchestrator usa a ficha do `step.py open` em vez de explorar a skill e o ambiente."""

    def test_skill_does_not_order_reading_roots_by_shell(self):
        self.assertNotIn("printf 'FIRE_OUT=", SKILL)

    def test_skill_uses_the_sheet_from_open(self):
        self.assertIn("`roots:`", SKILL)
        self.assertIn("`trust:`", SKILL)
        self.assertIn("não leia o perfil nem as variáveis", SKILL)

    def test_adapter_applies_the_permission_line(self):
        text = ADAPTER_FILES["claude-code"]
        self.assertIn("`permission:` do `step.py open`", text)
        self.assertIn("printenv CLAUDE_PID", text)

    def test_roots_without_open_by_shell(self):  # retomada, teardown e correção não rodam o abrir
        self.assertRegex(SKILL, r"Sem o `open`[^\n]*shell[^\n]*vazia")

    def test_repository_checked_by_the_sheet(self):
        self.assertIn("pelas linhas `repository:` e `origin:` do `open`, sem outro comando", SKILL)

    def test_size(self):
        self.assertLessEqual(len(SKILL.encode()), 73600)  # +100: ponteiro do QA proporcional para modos/revisao.md; +100: ponteiros do aceite visual para modos/ticket-visual.md; +600: Record erratum no gate `decision` (R6 do PROJ-202)
        self.assertLessEqual(len(ADAPTER_FILES["claude-code"].encode()), 10248)
