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
MODES = {path.stem: path.read_text() for path in (ROOT / "skills/fire/modes").glob("*.md")}
REQUEST_PY = (ROOT / "skills/fire/scripts/request.py").read_text()
ASSEMBLE_PY = (ROOT / "skills/fire/scripts/assemble.py").read_text()
REQUESTS = {path.relative_to(ROOT / "skills/fire/requests").with_suffix("").as_posix(): path.read_text()
           for path in (ROOT / "skills/fire/requests").rglob("*.md")}
QUALIFICATION = MODES["qualification"]
TEARDOWN = MODES["teardown"]
ONTOLOGY = MODES["ontology"]
ALTERNATE_BASE = MODES["alternate-base"]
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
        self.assertIn("Do not publish, open an MR", QUALIFICATION)

    def test_qualification_requires_explicit_request_and_dedicated_ticket(self):
        self.assertIn("Fire qualify <Host> for <ticket>", SKILL)
        self.assertIn("ticket dedicado", SKILL)
        self.assertIn("mode: qualification", SKILL)
        self.assertIn("workers following the selected adapter's semantics", QUALIFICATION)
        self.assertIn("an access probe in the worktree and in `run_dir`", QUALIFICATION)
        self.assertIn("Não altere runs existentes ao retomá-las", SKILL)
        self.assertIn("The adapter status does not change until QA and teardown", QUALIFICATION)

    def test_qualification_requires_a_selected_unsupported_host(self):
        self.assertIn("Para Fire normal, exija `supported`", SKILL)
        self.assertIn("aceite somente o host selecionado ainda não `supported`", SKILL)
        self.assertIn("Um host `supported` não usa a exceção", SKILL)
        self.assertIn("The qualification does not authorize support for other hosts", QUALIFICATION)

    def test_teardown_without_push_is_exclusive_to_qualification_with_qa(self):
        self.assertIn("The only exception is `mode: qualification` in `environment.md` and in `run.md`", TEARDOWN)
        self.assertIn("formal QA `PASS` of the same `last validated commit`", TEARDOWN)
        self.assertIn("revalidate the QA report and the evidence per expectation", TEARDOWN)
        self.assertIn("confirm that this commit is the clean `HEAD` of the worktree", TEARDOWN)
        self.assertIn("The exception does not apply to normal Fire", TEARDOWN)

    def test_handoff_delivers_branch_and_teardown_without_calling_review(self):
        self.assertIn("Não acione a revisão automaticamente", SKILL)
        self.assertIn("Com `handoff` diferente de `-`, mostre o texto dele com `{BRANCH}`, `{BASE}` e `{RUN_DIR}` trocados "
                      "pelos valores desta execução, sem executar nada dele", SKILL)
        self.assertIn("Com `-`, informe que publicação e MR da branch local são manuais", SKILL)
        self.assertIn("Nos dois casos, indique `Fire teardown <RUN_ID>` como próximo passo após o envio", SKILL)
        self.assertIn("The stage 6 handoff cites the `base-branch` as the MR target", ALTERNATE_BASE)
        self.assertIn("Fire teardown <RUN_ID>", SKILL)

    def test_teardown_proves_submission_identity_and_worker_state(self):
        self.assertIn("git merge-base --is-ancestor", TEARDOWN)
        # O humano publicou por cherry-pick em outra branch: o patch-id prova a posse.
        self.assertIn("With the note `publication: <published branch> <P>..<S>` in `run.md`", TEARDOWN)
        self.assertIn("`git diff <base SHA> <V> | git patch-id --stable` equals that of `git diff <P> <S> | git "
                      "patch-id --stable`", TEARDOWN)
        self.assertIn("A different or empty patch-id refuses the teardown", TEARDOWN)
        self.assertIn("dismissed=<nome>", SKILL)
        self.assertIn("compare the `identity:` line with the manifest", TEARDOWN)
        self.assertIn("dismissed=<name>", TEARDOWN)
        self.assertIn("teardown: partial", TEARDOWN)
        self.assertIn("without `--force`", TEARDOWN)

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
        self.assertIn("Para Fire normal, exija `supported`", SKILL)
        self.assertIn("host detectado e não `supported` não pausa", SKILL)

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
            if len(cells) >= 4 and cells[2] == "supported":
                self.assertIn("Qualified", cells[3], line)
        self.assertIn("| `claude-code` | supported |", ADAPTERS_README)

    def test_harness_signals_match_the_adapter_detection(self):
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                detection = text.split("Detection:")[1].split("\n")[0]
                if "explicit only" in detection:
                    self.assertNotIn(host, env_fake.DEFAULT_HOST_SIGNALS)
                else:
                    for key in env_fake.DEFAULT_HOST_SIGNALS[host]:
                        self.assertIn(f"`{key}`", detection)

class FireModesContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_skill_activates_the_modes_by_explicit_request(self):
        self.assertIn("Fire review <RUN_ID>", SKILL)
        self.assertIn("O envio exige review: rode `python3 <skill>/scripts/rounds.py submit <run_dir>`", SKILL)
        self.assertIn("Fire fix <TICKET>", SKILL)
        self.assertIn("`modes/review.md`", SKILL)
        self.assertIn("`modes/correction.md`", SKILL)
        self.assertIn("Fire retro <RUN_ID>", SKILL)
        self.assertIn("`modes/retro.md`", SKILL)
        self.assertIn("Fire qualify <Host> for <ticket>", SKILL)
        self.assertIn("`<skill>/modes/qualification.md`", SKILL)
        self.assertIn("`<skill>/modes/alternate-base.md`", SKILL)
        self.assertIn("`<skill>/modes/teardown.md`", SKILL)
        self.assertIn("Ticket visual (protótipo ou critério de aparência): colete o design por `modes/visual-ticket.md`.", SKILL)
        self.assertIn("Fire adjust <RUN_ID>", SKILL)
        self.assertIn("`modes/adjust.md`", SKILL)
        self.assertEqual(set(MODES), {"review", "correction", "autodrive", "retro",
                                      "qualification", "alternate-base", "teardown",
                                      "visual-ticket", "adjust", "ontology"})

    def test_review_phase_in_the_vocabulary(self):
        self.assertPattern(SKILL, r"`phase` só usa:[^\n]*`review`")
        self.assertIn("review", ff.PHASES)
        self.assertEqual(ff.decisions('- 2026-10-24T12:00:00Z adjustment review-01: "fix F1"\n')[0].ref,
                         "review-01")

    def test_reviewer_is_a_read_only_role(self):
        self.assertPattern(SKILL, r"`role:` é exatamente[^\n]*`Reviewer`")
        text = MODES["review"]
        self.assertIn("you do not edit, commit, or run builds or tests", text)
        self.assertIn("worktree is still clean", text)

    def test_review_only_in_normal_completed_and_before_the_submission(self):
        text = MODES["review"]
        self.assertIn("`phase: completed`", text)
        self.assertIn("`mode: qualification` refuses", text)
        self.assertIn("`teardown: pending`", text)
        self.assertIn("before the handoff of the skill's stage 6", text)

    def test_review_report_has_a_fixed_form(self):
        text = MODES["review"]
        for field in ("- run:", "- review:", "- commit:", "- verdict: APPROVE"):
            with self.subTest(field=field):
                self.assertIn(field, text)
        self.assertIn("APPROVE` or `REQUEST-CHANGES", text)
        self.assertIn("`blocking` or `minor`", text)
        self.assertIn("| Id | Severity | Location | Finding | Suggestion |", text)

    def test_single_gate_and_fix_through_the_normal_round(self):
        text = MODES["review"]
        self.assertIn("adjustment review-NN", text)
        self.assertIn("approval review-NN", text)
        self.assertIn("stage 4 of the skill", text)
        self.assertIn("counts toward the skill's round limit", text)
        self.assertIn("`contract-r(N+1)`", text)
        self.assertIn("The next review only runs with a new `Fire review <RUN_ID>`", text)
        self.assertNotIn("intervalo inteiro desde a base", text)

    def test_fix_review_judges_only_the_fix_diff(self):
        text = MODES["review"]
        section = text.split("\n## Fix review\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`MM` is the last accepted `review`", section)
        self.assertPattern(section, r"is a fix review when the last decision in `## Decisions` for `review-MM` is "
                                    r"`adjustment review-MM`, there is at least one round opened after it, and "
                                    r"there is no `contract-r\(N\+1\)` or other decision that opens a round "
                                    r"\(`adjustment final`, guidance at the `decision` gate\) after it")
        self.assertPattern(section, r'come from the answer recorded in the `adjustment review-MM` line, expanded '
                                    r'by `review-MM.md` \(for example \"Fix all blocking\"\)')
        self.assertPattern(section, r"A QA `FAIL` inside the fix does not make it full: a fix that needed more "
                                    r"than one round because of a `FAIL` is still a fix review, because the range "
                                    r"below covers all its rounds")
        self.assertPattern(section, r"In any other case the review is full: first review, without `adjustment "
                                    r"review-MM` or without a round after it, "
                                    r"`contract-r\(N\+1\)`[^\n]*`adjustment final` or guidance at the `decision` "
                                    r"gate")
        self.assertNotIn("rodada aberta por outro motivo", section)
        self.assertIn("`Fire review <RUN_ID> full` asks for the full one", section)
        self.assertIn("`<commit of review-MM.md>..<last validated commit>`", section)
        self.assertIn("only those selected in `adjustment review-MM`", section)
        self.assertPattern(section, r'literally: \"This is a fix review: you judge only two things, whether each '
                                    r'listed finding was resolved and whether the fix diff introduced a new '
                                    r'problem\. You may read the rest of the code for context, but you do not '
                                    r'raise a finding in code outside the diff, except what the fix broke\. You '
                                    r'do not reopen a finding of review-MM that was not selected\. A listed '
                                    r'finding that was not resolved comes back with the same Id and the same '
                                    r'Location as in review-MM\. The proportion lens applies only to the diff\.\"')
        self.assertIn("`- scope: fix review-MM`", section)
        self.assertIn("The other literal phrases of the request hold as in the full review", section)

    def test_fix_review_applies_in_autodrive_and_normal_fire(self):
        text = MODES["review"]
        auto = text.split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"`review-\(NN\+1\)`\) starts on its own, without a new `Fire review`, fix or "
                                 r"full by the rule")
        self.assertNotIn("sobre o intervalo inteiro desde a base", auto)
        self.assertPattern(text, r"The next review only runs with a new `Fire review <RUN_ID>`; it is a fix "
                                 r"review or a full one")
        stages = text.split("## Stages", 1)[1].split("## Answers to the gate", 1)[0]
        self.assertIn("Decide whether it is a fix review or a full one", stages)
        self.assertPattern(stages, r"`scope` is present and `fix review-MM`, with the `MM` of the `next action` "
                                   r"record, if it is a fix review, and absent if it is full")
        self.assertPattern(stages, r"write `phase: review` and `next action: await Reviewer review-NN \(fix "
                                   r"review-MM\)` or `await Reviewer review-NN \(full\)`\. This record is the "
                                   r"decision: stage 4, the re-ask and the resume read it, they do not recompute "
                                   r"it; a record without the parenthesis \(old run\) counts as full")
        self.assertIn("reuses a valid `review-NN.md` (according to the `next action` record)", text)
        self.assertIn("Fire review <RUN_ID> full", SKILL)

    def test_review_template_carries_optional_scope_after_the_commit(self):
        template = MODES["review"].split("## Template", 1)[1].split("## Limits", 1)[0]
        self.assertIn("- commit: <full reviewed sha>\n- scope: fix review-MM\n- verdict: APPROVE", template)
        self.assertPattern(template, r"`scope` only in a fix review[^\n]*the full review does not carry the field")

    def test_review_limits_say_what_the_fix_review_stops_seeing(self):
        limits = MODES["review"].split("## Limits", 1)[1]
        self.assertPattern(limits, r"The fix review does not see what the fix diff does not touch[^\n]*only shows "
                                   r"up if the fix broke it visibly; the full QA and the gate are the safety net")

    def test_correction_starts_from_a_delivered_and_dismantled_origin(self):
        text = MODES["correction"]
        self.assertIn("- mode: correction", text)
        self.assertIn("- origin: <origin RUN_ID>", text)
        self.assertIn("`teardown: done`", text)
        self.assertIn("`git merge-base --is-ancestor`", text)
        self.assertIn("more than one eligible origin", text)
        self.assertIn("no live run of the ticket", text)

    def test_correction_adopts_only_the_origin_branch_without_divergence(self):
        self.assertIn("A única branch existente que o Fire adota", SKILL)
        text = MODES["correction"]
        self.assertIn("same SHA as `origin/<branch>`", text)
        self.assertIn("without `-b`", text)
        self.assertIn("never create a new branch", text)
        self.assertIn("origin's `base`", text)

    def test_correction_advances_local_branch_behind_the_remote(self):
        # Depois da entrega, outra pessoa pode publicar na branch (o merge da base feito no teste,
        # por exemplo). A local atrás do remoto avança; só divergência pausa.
        text = MODES["correction"]
        self.assertIn("an ancestor of `origin/<branch>`", text)
        self.assertIn('`git -C "<repo>" branch -f "<branch>" "origin/<branch>"`', text)
        self.assertIn("commit that is not in `origin/<branch>`", text)

    def test_correction_is_classified_by_the_contract_gate(self):
        text = MODES["correction"]
        for case in ("Covered by the contract", "Outside the contract", "Not reproducible in the repository"):
            with self.subTest(case=case):
                self.assertIn(case, text)
        self.assertIn('The "approve" of the contract is the human decision on that framing', text)
        self.assertIn("write the failing test", text)
        for line in ("- framing: covered", "- framing: outside-contract", "- framing: not-reproducible"):
            with self.subTest(line=line):
                self.assertIn(f"`{line}`", text)
        self.assertIn("A correction contract without any of these lines is a check failure", text)

    def test_correction_is_delivered_by_the_idempotent_submission(self):
        text = MODES["correction"]
        self.assertIn("The handoff is the one of the skill's stage 6, through the profile's `handoff`", text)
        self.assertIn("the publication takes the new commits to the same branch", text)
        self.assertIn("reuses the open MR", text)
        self.assertIn("Do not push, open an MR, comment on the issue or ticket", text)

    def test_adjustment_requires_a_completed_run_that_can_be_dismantled(self):
        text = MODES["adjust"]
        for literal in ("`phase: completed`", "`teardown: pending`", "clean `HEAD`",
                        "`mode: qualification`", "`runid` gate"):
            with self.subTest(literal=literal):
                self.assertIn(literal, text)
        self.assertIn("refuses without changing the run", text)
        self.assertIn("`teardown: done`: point to `Fire fix <TICKET>`", text)
        self.assertIn("outside `completed`: point to the resume", text)

    def test_adjustment_refuses_without_discarding_or_ordering_terminal_resume(self):
        text = MODES["adjust"]
        self.assertIn("the human's changes stay as they are", text)
        self.assertIn("except in `closed`, which has no delivery to adjust", text)
        self.assertIsNotNone(AutodriveContractTest.__doc__)

    def test_adjustment_records_the_decision_without_a_new_ref(self):
        text = MODES["adjust"]
        self.assertIn('`- <ISO> adjustment contract-rN [adjustment]: "<text on one line>"`', text)
        self.assertIn("`--gate adjustment`", text)
        self.assertIn("**Adjustment in progress:** `## Decisions` has an `[adjustment]` line and the phase is "
                      "not terminal", text)

    def test_adjustment_classifies_and_observable_goes_through_the_contract(self):
        text = MODES["adjust"]
        self.assertIn("When in doubt, path A", text)
        self.assertIn("`fire-<RUN_ID>-planner-r(N+1)`", text)
        for case in ("Covered by the contract", "Outside the contract", "Not reproducible in the repository"):
            with self.subTest(case=case):
                self.assertIn(case, text)
        self.assertIn("write the failing test", text)
        self.assertIn("The `approval execution` already recorded still holds", text)

    def test_adjustment_respects_the_round_limit(self):
        self.assertIn("Limit already reached: the `limit` gate comes before opening the round", MODES["adjust"])

    def test_stage_6_offers_adjustment_and_correction_points_to_it(self):
        passo4 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertIn("`Fire adjust <RUN_ID>`", passo4)
        self.assertIn("An origin with `teardown: pending` points to `Fire adjust <RUN_ID>`", MODES["correction"])
        self.assertNotIn("An origin with `teardown: pending` first asks for `Fire teardown", MODES["correction"])

    def test_abandoned_adjustment_returns_to_completed(self):
        text = MODES["adjust"]
        self.assertIn("Closing or rejecting at a gate of the adjustment writes `phase: completed`, never `closed`", text)
        self.assertIn("commits above the `last validated commit`", text)
        self.assertIn("stage 6, steps 2 to 4", text)
        self.assertIn('the "approve" goes on to stage 4', text)

    def test_resume_reads_the_adjustment_mode(self):
        resume = SKILL.split("## Retomada e respostas")[1]
        self.assertIn("ajuste em curso", resume)
        self.assertIn("`modes/adjust.md`", resume)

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
        passo1, stages = self.passo1(), MODES["review"].split("## Stages")[1].split("## Quick fix")[0]
        self.assertIn("O `gate` do perfil não roda aqui: ele é da revisão (`modes/review.md`), e o `PASS` não "
                      "depende dele.", passo1)
        self.assertIn("Ele não roda o gate canônico, que fica para a revisão", stage4)
        self.assertNotIn("step.py gate <run_dir>`", stage4 + passo1)
        self.assertNotIn("gate rNN", stage4 + passo1)
        self.assertNotIn("diagnóstico justificado", SKILL)
        review = (Path(__file__).resolve().parents[1] / "skills/fire" / "modes/review.md").read_text()
        # segunda abertura do `decision` na mesma round: chave nova, senão o registro devolve "já gravado" ou sai com 2
        self.assertIn("key `gate-rNN-K`", review)
        self.assertIn("`K` is the number of `gate` lines already in `pilot.md` plus 1", review)
        root = Path(__file__).resolve().parents[1] / "skills/fire"
        self.assertNotIn("`step.py build` roda o gate", (root / "adapters/claude-code.md").read_text())
        self.assertNotIn("oferecido como opcional", (root / "modes/adjust.md").read_text())
        self.assertLess(stages.index("python3 <skill>/scripts/step.py gate <run_dir>"),
                        stages.index("recruit `fire-<RUN_ID>-reviewer-NN`"))
        for excerpt in ("It is the only time Fire runs it", "in the background if it exceeds the host's time "
                                                             "limit",
                       "`<run_dir>/evidence/rNN-gate-orchestrator.txt`", "`- <ISO> gate rNN: <code>`",
                       "Already recorded for the same `HEAD`, it does not run again.", "`failed` does not pause",
                       "Exit 2: `awaiting-decision` with the `reason:`."):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, stages)
        self.assertIn("Na retomada e no novo pedido ao QA, rode `python3 <skill>/scripts/step.py build <run_dir>` de novo, "
                      "com o `--report` aceito na round: com a nota `build rNN: rounds.py 0` ele não repete o "
                      "`rounds.py build`", passo1)
        self.assertIn("a instrução `test` do perfil, com os placeholders trocados", passo1)

    def test_sensitive_contract_goes_to_the_human_in_autodrive(self):
        section = MODES["autodrive"].split("## Sensitive contract\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("the `contract` gate belongs to the human", section)
        self.assertIn("`next action: sensitive contract gate: <files>`", section)
        self.assertIn("without `(pilot)` and without a `gate` line in the journal", section)
        self.assertIn("rounds.py sensitive <run_dir>", SKILL)
        self.assertIn("`next action: sensitive contract gate: …`", MODES["autodrive"].split("## Resume", 1)[1])

    def test_quick_fix_waives_the_fire_stages(self):
        section = MODES["review"].split("## Quick fix")[1].split("\n## ")[0]
        for excerpt in ("opens no round and does not count toward the limit", "does not go back to QA", "does not revise the contract",
                       "does not ask the human or the Pilot", "assemble <run_dir> Developer --variant gate",
                       "step.py gate <run_dir> --fix", "exits with 1 after the second",
                       "`- <ISO> quick fix rNN: <previous SHA>..<HEAD>`", "`decision` gate", "--rerun",
                       "Close writes `phase: completed`, without a handoff"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)
        self.assertPattern(SKILL, r"\| `decision` \|[^\n]*correção rápida do gate bloqueada ou esgotada")
        self.assertIn("citando `review-NN` ou `quick fix`", SKILL)
        auto = MODES["review"].split("## Auto drive")[1]
        self.assertIn("without that line, the resume would take the gate as already answered", auto)

    def test_gate_edges_in_the_review(self):
        root = Path(__file__).resolve().parents[1] / "skills/fire"
        review, autodrive, teardown = ((root / f"modes/{m}.md").read_text() for m in ("review", "autodrive", "teardown"))
        self.assertIn("without Record erratum", review)
        self.assertIn("Any other exit 2 (`HEAD` that does not descend from the validated one, worktree changed "
                      "by the gate, wrong phase): step 3, with the `reason:`", review)
        self.assertLess(autodrive.index("Without a failure, first run `rounds.py submit <run_dir>`"),
                        autodrive.index("- Options on success:"))
        self.assertIn("gate-rNN-fix-K.md", teardown)
        self.assertIn("`developer-rNN-gate-K.md`", SKILL)
        # a qualificação não é revisável: a exceção vem antes do comando de envio
        self.assertLess(SKILL.index("Em `mode: qualification`, sem envio"), SKILL.index("O envio exige review: rode"))

    def test_handoff_only_after_the_verified_submission(self):
        passo4 = SKILL.split("### 6. Concluir a entrega validada")[1].split("\n4. ")[1].split("\n## ")[0]
        self.assertLess(passo4.index("rounds.py submit <run_dir>"), passo4.index("mostre o texto dele"))
        self.assertIn("não mostre handoff nem instrução de publicação, qualquer que seja o `handoff`", passo4)
        self.assertIn("run `rounds.py submit <run_dir>` again: an exit other than 0 keeps the gate open", MODES["autodrive"])

    def test_qa_request_forbids_running_the_gate(self):
        qa = REQUESTS["qa"]
        self.assertIn("a proibição de rodar o gate canônico", self.passo1())
        self.assertIn("Do not run the canonical gate: the Orchestrator runs it in the review.", qa)
        self.assertIn("including the existing suites that exercise the changed files", qa)
        self.assertIn("A failure that does not come from the change is a `FAIL` whose symptom starts with "
                      "`baseline:`", qa)
        self.assertNotIn("gate-orchestrator", qa)

    def test_command_template_does_not_induce_a_zero_count(self):
        self.assertIn("- <command> → <exit code>; <N tests run, only when the command runs tests>", REQUESTS["qa"])
        self.assertNotIn("- <command> → <exit code>; <N tests run>\n", REQUESTS["qa"])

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
        self.assertIn("one line per failure: `E<n>: <name of the test or check that failed>: <observable "
                      "symptom>`", REQUESTS["qa"])
        self.assertIn("baseline failure: `baseline: <command>: <log excerpt>`", REQUESTS["qa"])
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
        for line in ("- creates: <id>", "- changes: <id>", "- retires: <id>", "- terms: <Name>", "- unavailable at base",
                      "- adr: <path>", "- document: <path>"):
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
        self.assertIn("git -C {{repository}} show {{sha}}:<path>`, starting with `AGENTS.md` or `CLAUDE.md`", template)
        self.assertIn("git -C {{repository}} show {{sha}}:_docs/ontology/README.md", template)
        self.assertIn("git -C {{repository}} show {{sha}}:{{ontology_index}}", template)
        self.assertNotIn("ontology-index.json", template)
        self.assertIn("git -C {{repository}} grep -i <word> {{sha}} -- {{ontology_domain}}`", template)
        self.assertIn("Never use the working tree of the main checkout", template)

    def test_planner_request_requires_rules_outside_expectations(self):
        template = REQUESTS["planner"]
        for excerpt in ("each requirement once in Intent or Context", "Each expectation references its origin",
                       "clarify the requirement before the approval", "Keep validation scenarios and scripts for "
                                                                      "Expectations",
                       "the Developer does not receive Expectations"):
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
        self.assertIn("only the documentation destinations, without free text", REQUESTS["planner"])

    def test_contract_gate_shows_design_ontology_trigger_and_critique(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("`## Design` resumido", stage2)
        self.assertIn("Present `## Ontology` at the `contract` gate", ONTOLOGY)
        self.assertIn("`design trigger`", stage2)
        self.assertIn("resumo da crítica", stage2)

    def test_changing_ontology_or_knowledge_after_approval_reopens_the_contract(self):
        self.assertPattern(
            SKILL,
            r"Mudar `## Knowledge` depois da aprovação.{0,120}contract-r\(N\+1\)`",
        )
        self.assertIn("Changing it after the approval is a change of behavior or scope", ONTOLOGY)


class FireCriticContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critic_is_a_read_only_role(self):
        self.assertPattern(SKILL, r"`role:` é exatamente[^\n]*`Critic`")
        self.assertIn("| Critic | Lê ticket, contrato e repositório na base; aponta falhas do contrato; não altera nada.", SKILL)
        self.assertIn("You only read: you do not edit, commit, or run builds or tests.", SKILL)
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
        self.assertIn("Outside Expectations, do not cite the IDs `E<n>`, not even when answering a finding that "
                      "cites them", REQUESTS["planner"])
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
        for excerpt in ("current documentation destination", "test_<id>__<scenario>", "format of the neighboring "
                                                                               "documents"):
            self.assertIn(excerpt, template)

    def test_acceptance_requires_knowledge_in_the_diff(self):
        self.assertPattern(
            SKILL,
            r"diff `<base>\.\.HEAD` só em `## Files` e com todo caminho de `## Knowledge`",
        )

    def test_review_lens_gains_ontology_and_knowledge_questions(self):
        text = MODES["review"]
        self.assertIn("did behavior change without an axiom created or changed", text)
        self.assertIn("an axiom changed without a criterion that justifies it", text)
        self.assertIn("a decision in `## Design` without a destination in `## Knowledge`", text)

    def test_correction_inherits_sections_and_critique_from_the_origin(self):
        text = MODES["correction"]
        self.assertIn("inherits `## Design`, `## Ontology` and `## Knowledge`", text)
        self.assertIn("starts from the origin's contract", text)
        self.assertIn("does not overwrite the correction's base", text)

    def test_final_summary_lists_ontology_and_knowledge(self):
        self.assertIn("riscos conhecidos, os documentos de `## Knowledge`", SKILL)
        self.assertIn("The summary carries the declared `## Ontology`", ONTOLOGY)


class FireOntologyContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critique_without_trigger_leaves_a_note(self):
        passo5 = SKILL.split("5. Crítica do contrato")[1].split("6. Inspecione refs")[0]
        self.assertIn("`- <ISO> critique contract-rN: waived (no trigger)`", passo5)
        self.assertIn("a nota de dispensada ou de não executada", SKILL)

    def test_ontology_detected_from_the_base_not_the_checkout(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("2. Grave `contract:")[0]
        self.assertIn("Com `ontology: yes` no perfil, leia agora `modes/ontology.md`", stage2)
        passo1 = ONTOLOGY.split("## Stage 2")[1].split("## Stage 4")[0]
        self.assertIn("never through the checkout", passo1)
        self.assertIn("cat-file -e <SHA>:ontologia.json", passo1)
        self.assertNotIn("ontology-tools", passo1)
        self.assertIn("show <SHA>:Makefile` has the line `ontology-diff:`", passo1)
        self.assertIn("`- <ISO> ontology: unavailable at base`", passo1)

    def test_contract_with_axiom_covers_the_index_in_files(self):
        self.assertPattern(
            ONTOLOGY,
            r"with `creates`, `changes` or `retires`, `## Files` covers the base's index \(the `indice` field of "
            r"`ontologia\.json` at the SHA.{0,80}ontology-retirements\.json` with `retires`",
        )

    def test_developer_receives_the_ingestion_rule(self):
        template = REQUESTS["developer"]
        self.assertIn("`{{ontology_domain}}/<BC>/`, followed by `make ontology-index`", template)
        self.assertIn("`make ontology-retire ID=<id> REASON=<reason> TICKET=<ticket>`", template)

    def test_acceptance_by_set_equality_per_operation(self):
        stage4 = ONTOLOGY.split("## Stage 4")[1].split("## Stage 6")[0]
        self.assertIn("`make -s ontology-diff BASE=<base SHA>` in the worktree", stage4)
        self.assertIn("each set equals what the matching operation declares", stage4)
        for pair in ("`creates` with `created`", "`changes` with `changed`", "`retires` with `retired`",
                     "`terms` with `terms_changed`"):
            self.assertIn(pair, stage4)
        self.assertNotIn("a união de `created`", stage4)
        self.assertIn("empty when `## Ontology` is `-`", stage4)
        self.assertIn("cites each ID outside what was declared, or declared and not delivered", stage4)

    def test_base_without_fingerprint_turns_off_the_check(self):
        stage4 = ONTOLOGY.split("## Stage 4")[1].split("## Stage 6")[0]
        self.assertPattern(
            stage4,
            r"`fingerprints_in_base: false`, the check does not hold.{0,200}without treating the delivery as "
            r"invalid",
        )

    def test_qa_uses_the_axiom_test_as_evidence(self):
        self.assertIn("with the test `test_<id>__*` run by you", REQUESTS["qa"])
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
        self.assertIn("Fire for <task> in <project>", SKILL)

    def test_stage_1_uses_open_and_teardown_keeps_the_recipe(self):
        stage1 = SKILL.split("### 1. Coletar")[1].split("### 2.")[0]
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertNotIn("ioreg -rd1", stage1)
        self.assertIn("saída 2 com `reason: identity unavailable` pausa antes de criar arquivos", stage1)
        # a skill instalada como plugin não está num repositório git: nada pode depender da raiz dela
        for script in SCRIPTS.glob("*.py"):
            self.assertNotIn("--show-toplevel", script.read_text(), script.name)
        identity = "`python3 <skill>/scripts/step.py identity`"
        self.assertIn(f"Run {identity} and compare the `identity:` line with the manifest", TEARDOWN)
        # a correção não roda a seleção, logo não roda o `open`
        self.assertIn(f"get the identity and the `plugin` field with {identity}; if it is unavailable, pause before creating files", MODES["correction"])
        resume = SKILL.split("## Retomada e respostas")[1].split("## Limites")[0]
        self.assertIn(f"Recalcule a identidade com {identity}; identidade indisponível pausa, como na etapa 1.", resume)
        self.assertIn("the same `environment` identity as the run, as on resume", MODES["review"])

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
        self.assertIn("an exit other than 0 refuses the teardown without changing anything", passo1)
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
                            ("alternate-base", ALTERNATE_BASE)):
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
            ("A branch listed in `forbidden_bases` is refused.", ALTERNATE_BASE),
            ("with `teardown` other than `-`, run it with `{WORKTREE}` replaced by the worktree", TEARDOWN),
        ):
            with self.subTest(reference=reference):
                self.assertIn(reference, text)

    def test_skill_reads_the_platform(self):
        for excerpt in (
            "`<skill>/platforms/<plataforma>.md`, com `<plataforma>` do perfil da execução",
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
        self.assertIn("follow the platform's `## Teardown`.", TEARDOWN)

    def test_skill_and_modes_without_platform_literals(self):
        LITERALS = ("xcrun", "xcodebuild", "simctl", "DerivedData", "deriveddata", "WorkspacePath", "xcodeproj",
                    "iPhone", "FIRE_SIM_DEVICE", "runtime", "simulator", "Simulador", "{SIMULATOR}", "No demo-ios")
        for name, text in (("SKILL", SKILL), ("correction", MODES["correction"]), ("review", MODES["review"]),
                            ("qualification", QUALIFICATION), ("teardown", TEARDOWN),
                            ("alternate-base", ALTERNATE_BASE)):
            for literal in LITERALS:
                with self.subTest(file=name, literal=literal):
                    self.assertNotIn(literal, text)

    def test_adapters_without_platform_tools(self):
        for host, text in ADAPTER_FILES.items():
            for literal in ("xcodebuild", "xcrun", "simctl", "CoreSimulatorService"):
                with self.subTest(host=host, literal=literal):
                    self.assertNotIn(literal, text)
        for host in ("claude-code",):
            self.assertIn("`tools` of the project's platform", ADAPTER_FILES[host])

    def test_profile_stack_goes_in_with_its_own_number(self):
        stack = (ROOT / "tests/fixtures/projects/demo-ios.md").read_text().split("## Stack\n")[1]
        lines = [line for line in stack.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("3. "), lines[0])
        self.assertTrue(lines[1].startswith("4. "), lines[1])
        stage4 = SKILL.split("### 4. Rodada: Developer")[1].split("### 5.")[0]
        self.assertIn("2. What the project already has: look for an extension, helper, component or service "
                      "before creating another.\n{{stack}}\n5. A package the project already declares.", REQUESTS["developer"])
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
        self.assertIn("the profile of the `profile:` line", passo1)
        self.assertIn("`teardown` is the only profile field that runs a command", passo1)

    def test_worker_request_carries_no_unreplaced_placeholder(self):
        self.assertIn("placeholder sem troca", SKILL)
        self.assertIn('problems.append(f"unreplaced placeholder: {mark}")', REQUEST_PY)
        self.assertIn('raise request.Usage(f"field without a value:', ASSEMBLE_PY)

    def test_main_only_appears_in_the_injection_example(self):
        self.assertEqual(SKILL.count("`main`"), 1)
        self.assertIn("push em `main`, merge, transição do ticket", SKILL)

    def test_modes_do_not_cite_submission_or_develop(self):
        for mode in ("correction", "review"):
            for literal in ("envio-externo", "develop"):
                with self.subTest(mode=mode, literal=literal):
                    self.assertNotIn(literal, MODES[mode])

    def test_correction_uses_the_origin_project(self):
        text = MODES["correction"]
        for excerpt in ("The correction does not run the project selection: the project is the origin's",
                       "`python3 <skill>/scripts/project.py run <run_dir>`",
                       "a run with an exit other than 0 is not eligible",
                       "an exit other than 0 refuses without creating the run, reporting the `reason:`",
                       "no live run of the ticket in the origin's project",
                       "the file of the `profile:` line of the origin's `project.py run`",
                       "`runid` gate with project, branch and date",
                       "Before writing `run.md`, copy"):
            self.assertIn(excerpt, text)
        step1 = text.split("1. **Collect.**")[1].split("2. **Contract.**")[0]
        self.assertLess(step1.index("Before writing `run.md`, copy"), step1.index("```markdown"))

    def test_review_resolves_the_run_project(self):
        text = MODES["review"]
        self.assertIn("project.py run <run_dir>", text)
        self.assertIn("refuse reporting the `reason:`, without writing anything", text)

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
    FRASE_REVISOR = ("In this run the human authorized builds, tests and local commits in the worktree, despite "
                     "the prohibition in `AGENTS.md`; do not raise that as a violation. You still only read.")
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
        passo3 = MODES["review"].split("3. Assemble the request")[1].split("4. Accept")[0]
        self.assertIn("with `execution_authorization: contract` in the run's profile, literally:", passo3)
        self.assertIn(f'"{self.FRASE_REVISOR}"', passo3)
        self.assertNotIn(self.FRASE_WORKER, passo3)
        self.assertNotIn("The authorization does not change the role", passo3)
        self.assertIn("You only read: you do not edit, commit, or run builds or tests.", passo3)
        # R3 do PROJ-202: o `request.py assemble` tira os literais do modelo `requests/reviewer.md`
        self.assertIn("{{#reviewer_authorization}}" + self.FRASE_REVISOR + "{{/reviewer_authorization}}", REQUESTS["reviewer"])

    def test_correction_is_a_new_run_and_asks_for_its_own_authorization(self):
        passo2 = MODES["correction"].split("Present the skill's contract gate")[1].split("3. **Worktree.**")[0]
        self.assertIn(
            "The correction is a new run: with `execution_authorization: contract`, the gate asks for the "
            "execution authorization of this correction, and the origin's `approval execution` does not hold "
            "here.", passo2)


class FireAdaptersGradleF4Test(unittest.TestCase):
    def test_adapters_with_allowlist_cite_the_executable_of_the_profile_commands(self):
        for host in ("claude-code",):
            with self.subTest(host=host):
                preconfiguration = next(l for l in ADAPTER_FILES[host].splitlines()
                                       if l.startswith("Preconfiguration:"))
                self.assertIn(
                    "executable of the profile's `test` and `gate` commands (for example `./gradlew`)", preconfiguration)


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
            "`<skill>/platforms/<plataforma>.md`", platform)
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
            "write branch and worktree to `run.md` and to the manifest and run `python3 <skill>/scripts/step.py "
            "worktree <run_dir>`", MODES["correction"])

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
    """Guards do modo `Fire autodrive`: o texto de `modes/autodrive.md` e os pontos de `SKILL.md` que o ativam."""
    assertPattern = FireProcessContractTest.assertPattern

    ADJUST_MARK = "adjustment in progress"

    def test_adjustment_in_autodrive_goes_to_the_human_and_completes_without_review(self):
        text = MODES["adjust"].split("## Autodrive")[1]
        self.assertIn(self.ADJUST_MARK, text)
        self.assertIn("no Pilot is recruited", text)
        for gate in ("`contract`", "`limit`", "`decision`", "`review-NN`"):
            with self.subTest(gate=gate):
                self.assertIn(gate, text)
        self.assertIn("without the detour to `review` and without the `final` gate", text)

    def test_autodrive_and_review_resume_respect_the_adjustment(self):
        self.assertIn("`modes/adjust.md`", MODES["autodrive"].split("## Resume")[1])
        self.assertIn("With an adjustment in progress (`modes/adjust.md`), the normal Fire review holds", MODES["review"])
        line = [l for l in SKILL.split("\n") if l.startswith("Com `autodrive: yes`, leia `modes/autodrive.md` "
                                                             "(Resume)")][0]
        self.assertIn("salvo com ajuste em curso", line)

    def test_skill_and_autodrive_cite_the_adjustment_exception(self):
        stage6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("1. Com `PASS`")[0]
        self.assertIn("`modes/adjust.md`", stage6)
        pilot = SKILL.split("Com `autodrive: yes`, o Pilot responde os gates")[1].split("\n")[0]
        self.assertIn("`modes/adjust.md`", pilot)
        opening = MODES["autodrive"].split("\n\n")[1]
        self.assertIn(self.ADJUST_MARK, opening)
        self.assertIn("`modes/adjust.md`", opening)
    SECTIONS = ("Activation", "Pilot", "Contract critique", "Sensitive contract", "Policy per gate", "Caps", "Journal", "Final "
                                                                                                                               "gate",
              "Resume")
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
        self.assertPattern(SKILL, r"modes/autodrive\.md")
        self.assertPattern(SKILL, r"Fire autodrive for <task>")
        self.assertPattern(self.section("Ativação", SKILL), r"/fire autodrive <task>.{0,300}modes/autodrive\.md")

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
        self.assertIn('com `autodrive: yes` ela roda também sem gatilho (`modes/autodrive.md`, "Contract '
                      'critique")',
                      passo5)
        self.assertIn("Sem gatilho e sem `autodrive: yes`, registre em `## Notes` a linha "
                      "`- <ISO> critique contract-rN: waived (no trigger)`", passo5)
        critique = self.section("Contract critique")
        self.assertIn("runs the critique on every contract, also with `design trigger: none`", critique)
        self.assertIn("the note `waived (no trigger)` is no longer written", critique)
        self.assertIn("Outside auto drive nothing changes.", critique)
        self.assertIn("write in `## Notes`, before recruiting the Critic, the literal line `- <ISO> critique "
                      "contract-rN: no trigger (autodrive)`", critique)
        self.assertIn("`## Design` equal to `-` does not change the request or the template of "
                      "`contract-rN-critique.md`", critique)
        self.assertIn("or with a valid critique report on disk, is not critiqued again: the rule only holds for "
                      "a contract without that note and without that report", critique)

    def test_critique_always_on_keeps_waived_only_in_a_resumed_run(self):
        self.assertIn("without a critique (not run, or waived, only in a resumed run)",
                      self.section("Policy per gate"))
        self.assertIn("a contract with a `critique contract-rN:` note of `waived`, of `not run` or of a result, "
                      "or with a valid critique report on disk, is not critiqued again; without a note and "
                      "without a report, the critique runs even without a trigger", self.section("Resume"))

    def test_pilot_sonnet_high_isolated_context_and_never_closes(self):
        pilot = self.section("Pilot")
        for term in ("sonnet", "high", "isolated context"):
            with self.subTest(term=term):
                self.assertIn(term, pilot)
        self.assertPattern(pilot, r"new Pilot at each gate")
        self.assertPattern(pilot, r"never closes")

    def test_policy_has_the_seven_gates_and_never_closes(self):
        policy = self.section("Policy per gate")
        for gate in self.GATES:
            with self.subTest(gate=gate):
                self.assertPattern(policy, rf"\n\| `{gate}` \|")
        self.assertPattern(policy, r"zero findings")
        self.assertPattern(policy, r"`minor`")
        # R1: o Pilot nunca encerra; só a seção do gate final humano lista Close.
        self.assertNotIn("Close", policy)
        self.assertPattern(self.section("Final gate"), r"Close")
        # R31: ninguém libera o nome no auto drive (o Pilot só lê, o Orchestrator não apaga branch);
        # Liberar reabriria o gate sem fim, então toda colisão é mecânica e vai ao final como falha.
        self.assertPattern(policy, r"\| `collision` \| Does not go to the Pilot[^\n]*mechanical case[^\n]*name "
                                   r"collision")
        self.assertNotIn("Free the name and resume", policy)
        self.assertNotIn("next free name", policy)
        self.assertPattern(self.section("Pilot"), r"The mechanical cases[^\n]*every collision")

    def test_trust_is_mechanical_without_pilot(self):
        # PROJ-303/20261113T203814Z: o Pilot roda no run_dir e abriria o mesmo diálogo de confiança.
        self.assertNotIn("| `trust` |", self.section("Policy per gate"))
        self.assertPattern(self.mode(), r"`trust` gate is mechanical and never goes to the Pilot[^\n]*`run_dir` "
                                        r"or worktree[^\n]*Do not trust[^\n]*pause as the adapter[^\n]*`next "
                                        r"action: trust <folder> or close`")
        # M6: os adapters pausam em "Não confiar"; o auto drive mandava ao final como falha.
        self.assertNotRegex(self.mode(), r"`trust`[^\n]*mechanical[^\n]*`final` gate as a failure")
        self.assertPattern(SKILL, r"Orchestrator trata o `trust`, a `collision`, a `probe` e o `planner` pela regra mecânica")
        self.assertNotIn("`planner`, `collision`, `probe`", SKILL)
        self.assertNotIn("`collision`, `trust`, `probe`", SKILL)

    def test_pilot_request_carries_the_accepted_report(self):
        # Com o `-retry` ou o `-reask` aceito, o nome-base é o arquivo inválido: o Pilot decidiria sobre ele.
        request_doc = re.search(r"the absolute paths of `run\.md`[^\n]*", self.section("Pilot")).group(0)
        self.assertIn("accepted reports", request_doc)
        for name in ("contract-rN-critique-retry.md", "round-NN-build-retry.md", "round-NN-qa-reask.md", "review-NN-retry.md"):
            with self.subTest(name=name):
                self.assertIn(f"`{name}`", request_doc)
        self.assertPattern(request_doc, r"never that of the invalid base name")

    def test_pilot_request_carries_context_proportional_to_the_gate(self):
        # Um Pilot novo por gate: mandar todos os relatórios e a política inteira só convida leituras inúteis.
        pilot = self.section("Pilot")
        request_doc = re.search(r"the absolute paths of `run\.md`[^\n]*", pilot).group(0)
        for excerpt in ("at `contract`, `ticket.md` and the critique", "at `review-NN`, the `review-NN.md`",
                       "at `limit`, the `round-NN-qa.md` of the last two rounds", "at `decision`, the report "
                                                                                   "that stopped the round"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, request_doc)
        self.assertNotIn("`pilot.md`", request_doc)
        self.assertPattern(pilot, r"literally, the opening paragraph of `## Policy per gate`, the row of the open "
                                  r"gate and the items of `## Caps` that affect it")
        self.assertNotIn("the literal `## Policy per gate` and `## Caps` sections", pilot)

    def test_pilot_has_no_close_and_has_fail(self):
        pilot = self.section("Pilot")
        catalog = re.search(r"the open gate, with the catalog[^\n]*", pilot).group(0)
        self.assertPattern(catalog, r"without `Close` and with the reserved label `Fail`")
        self.assertPattern(catalog, r"`Fix a selection`[^\n]*`Approve without fixes`[^\n]*`Fail`")
        self.assertNotIn("Fix all the blocking", catalog)
        self.assertPattern(pilot, r"`option` is a label of the catalog sent or `Fail`, never `Close`")
        self.assertPattern(pilot, r"`Fail` is the Pilot's reserved label[^\n]*every gate[^\n]*generates no line "
                                  r"in `## Decisions`[^\n]*`final \| failure`")
        self.assertPattern(pilot, r'literally: \"[^\n]*never close the run[^\n]*`Fail`')

    def test_finding_that_only_rewrites_history_stays_open(self):
        # PROJ-303/20261113T203814Z: F1 (mensagem de commit) só se corrige reescrevendo histórico, o que o Fire proíbe.
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"`Action` is `fix`, `reject` or `deferred`")
        self.assertPattern(pilot, r"valid action \(`fix`, `reject` or `deferred`\)")
        review = re.search(r"\| `review-NN` \|[^\n]*", self.section("Policy per gate")).group(0)
        self.assertPattern(review, r"only rewrites history[^\n]*`deferred`[^\n]*`rewrites-history`[^\n]*out of "
                                   r"the `fix` list")
        self.assertPattern(review, r"`Approve without fixes` when there is no finding to fix")
        final = self.section("Final gate")
        self.assertPattern(final, r"the history ones apart[^\n]*`rewrites-history`")
        self.assertPattern(final, r"Submit for review \(recommended if[^\n]*only pending ones are of history or "
                                  r"deferred `minor`[^\n]*any other pending one[^\n]*cap of 3 reviews, Fix\)")
        auto = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        # A política fica só no mode: `review.md` aponta para ela, sem repetir as exceções.
        self.assertPattern(auto, r"The policy, the `deferred` action, the `Fail` label and the validation live "
                                 r"only in `modes/autodrive\.md`")
        self.assertPattern(auto, r"`deferred` finding stays out of the `fix` list and goes on to the `final` gate")
        self.assertNotIn("rewrites-history", auto)

    def test_history_pending_only_applies_to_minor(self):
        # Decisão do humano (pós-t72): o blocking de histórico é Fail, não pendente.
        review = re.search(r"\| `review-NN` \|[^\n]*", self.section("Policy per gate")).group(0)
        self.assertPattern(review, r"`minor` finding whose fix only rewrites history[^\n]*`deferred`")
        self.assertPattern(review, r"`deferred` holds only for `minor`[^\n]*`blocking`[^\n]*`Fail`[^\n]*`final` "
                                   r"gate as a failure")
        self.assertPattern(self.section("Pilot"), r"`deferred` on a `blocking` finding is an invalid answer")

    def test_revision_cap_ignores_the_history_classification(self):
        cap = re.search(r"- At most 3 code reviews[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"history classification does not apply[^\n]*ordinary pending "
                                r"`minor`[^\n]*`blocking`[^\n]*failure")
        auto = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"do not present the gate to the Pilot: follow the Caps of `modes/autodrive\.md`")
        self.assertNotIn("ordinary pending", auto)

    def test_critic_failure_in_autodrive_is_mechanical(self):
        # M3: o `decision` (Guide, Revise the contract) não serve na fase de contrato.
        self.assertPattern(
            self.section("Pilot"),
            r"The mechanical cases[^\n]*critique that is still invalid after the single re-ask, or `FIRE-BLOCKED` "
            r"from the Critic",
        )

    def test_mechanical_cases_go_straight_to_final(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"mechanical cases[^\n]*straight to the `final` gate[^\n]*without asking the "
                                  r"Pilot[^\n]*`planner`[^\n]*`limit`[^\n]*`blocking`")
        policy = self.section("Policy per gate")
        self.assertPattern(policy, r"\| `planner` \| Does not go to the Pilot[^\n]*Ask again from the "
                                   r"Orchestrator[^\n]*second `planner` gate[^\n]*mechanical case")
        # Resposta fixa: recrutar um Pilot para Ask again só repetiria a regra.
        self.assertPattern(pilot, r"The `planner` gate is mechanical and never goes to the Pilot[^\n]*note `- "
                                  r"<ISO> planner: re-asked \(mechanical\)`")
        self.assertNotIn("`decision`, `planner` e `review-NN` no lugar", SKILL)
        self.assertPattern(policy, r"\| `limit` \|[^\n]*second `limit` gate does not go to the Pilot")

    def test_limit_has_no_repeated_symptom_branch(self):
        policy = self.section("Policy per gate")
        self.assertNotIn("Se o sintoma se repete", policy)
        self.assertPattern(policy, r"\| `limit` \|[^\n]*repeated symptom does not reach this gate[^\n]*`final` "
                                   r"gate")

    def test_limit_counts_pass_and_fix_round_as_progress(self):
        policy = self.section("Policy per gate")
        self.assertPattern(policy, r"\| `limit` \|[^\n]*made progress[^\n]*`PASS`[^\n]*`adjustment "
                                   r"review-NN`[^\n]*`adjustment final`[^\n]*without progress, Fail")

    def test_contract_cap_minor_is_pending_with_the_cap_reason(self):
        caps = self.section("Caps")
        self.assertPattern(caps, r'`deferred` with the reason `cap`[^\n]*only the reason `rewrites-history` makes '
                                 r'a pending one \"of history\"')
        self.assertPattern(self.section("Final gate"), r"with any other pending one, including the `minor` of the "
                                                       r"contract cap or of the cap of 3 reviews, Fix")

    def test_contract_only_asks_to_adjust_a_minor_that_changes_what_qa_measures(self):
        # R4 (PROJ-202): 8 das 14 revisões de contrato vieram de Adjust em crítica só de `minor`. O Tipo já vem do
        # Critic (`contract-rN-critique.md`); só `ontology` é redação. `contradiction` segue pedindo Ajustar: o C1 da
        # crítica r5 (cap 0,8×maximumDetentValue contra o teste 0,8×janela ±2 pt) é `contradiction` e antecipou o FAIL do QA r01.
        line = re.search(r"^\| `contract` \|[^\n]*", self.section("Policy per gate"), re.M).group(0)
        self.assertPattern(line, r"\*\*zero findings to adjust\*\*")
        self.assertPattern(line, r"Every `blocking` and every `minor` of type `premise`, `contradiction`, "
                                 r"`edge-case` or `unverifiable` becomes Adjust")
        self.assertPattern(line, r"`minor` of type `ontology`[^|]*`deferred` with the reason "
                                 r"`docs-only`[^|]*without a new critique")
        self.assertNotRegex(line, r"(?:Any|Every) finding, `blocking` or `minor`, becomes Adjust")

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
        line = re.search(r"^\| `decision` \|[^\n]*", self.section("Policy per gate"), re.M).group(0)
        self.assertPattern(line, r"formal `PASS` of the round and every premise only a matter of "
                                 r"wording[^|]*Record erratum; otherwise, only Revise the contract, or `Fail`")

    def test_ontology_minor_at_the_contract_cap_gets_docs_only_and_not_cap(self):
        cap = re.search(r"- At most 3 contract revisions[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"`deferred` with the reason `cap` on each "
                                r"`minor`[^\n]*`docs-only`[^\n]*`ontology`")

    def test_contract_cap_counts_the_core_revisions_and_applies_above_3(self):
        # R32: a crítica REVISE e o novo pedido abrem contract-rN sem o Pilot; o gate pode abrir em r4.
        cap = re.search(r"- At most 3 contract revisions[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"also counting those the core opens on its own[^\n]*critique `REVISE`")
        self.assertPattern(cap, r"third revision or after it[^\n]*the Pilot does not answer Adjust")

    def test_contract_cap_with_open_gap_is_a_mechanical_failure(self):
        # R33: lacuna não é achado; no teto, aprovar violaria a política e Adjust estouraria o teto.
        cap = re.search(r"- At most 3 contract revisions[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"only `minor` pending and no open gap[^\n]*the Pilot approves")
        self.assertPattern(cap, r"With a pending `blocking` or an open gap, the Orchestrator goes straight to the "
                                r"`final` gate as a failure")
        self.assertPattern(self.section("Pilot"), r"The mechanical cases[^\n]*contract cap with a pending "
                                                  r"`blocking` or an open gap")

    def test_pilot_failure_waives_findings(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"except with `option: Fail`, which waives `## Findings`")

    def test_without_sonnet_preset_the_orchestrator_pauses_before_the_pilot(self):
        self.assertPattern(self.section("Pilot"), r"Without a `sonnet` preset or profile in the host[^\n]*`phase: "
                                                  r"paused`[^\n]*before recruiting it")

    def test_activation_refuses_without_sonnet_preset_before_creating_the_run(self):
        # I7: a pausa só vinha no primeiro gate, depois do trabalho do Planner e do Critic.
        self.assertPattern(
            self.section("Activation"),
            r"Without a `sonnet` preset or profile for the Pilot in the host[^\n]*refuses, without creating the "
            r"run",
        )

    def test_closing_at_final_writes_closed_even_on_success(self):
        # I8: `completed` sem push trava o teardown de Fire normal; `closed` não exige prova de push.
        final = self.section("Final gate")
        self.assertIn("| Close | record `rejection final`; `phase: closed`, on success or failure", final)
        self.assertNotRegex(final, r"\| Close \|[^\n]*`phase: completed`")

    def test_reviewer_failure_in_autodrive_goes_to_final_as_failure(self):
        review = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(review, r"\*\*Reviewer failure:\*\*[^\n]*`FIRE-BLOCKED`[^\n]*`final` gate as a failure")

    def test_catalog_final_gate_aligns_the_recommended_with_the_mode(self):
        self.assertPattern(SKILL, r"\| `final` \|[^\n]*a saída de `final\.py`, conforme `modes/autodrive\.md`")

    def test_collision_at_the_final_gate_writes_no_other_line(self):
        self.assertPattern(self.section("Final gate"), r"at `collision`[^\n]*without writing another line besides "
                                                       r"`adjustment final`")

    def test_autodrive_review_has_a_fixed_catalog_without_close(self):
        section = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(section, r"fixed catalog[^\n]*`Fix a selection`[^\n]*`Approve without "
                                    r"fixes`[^\n]*`Fail`[^\n]*without `Close`")

    def test_skill_resume_leads_to_the_autodrive_mode(self):
        resume = self.section("Retomada e respostas", SKILL)
        self.assertPattern(resume, r"Com `autodrive: yes`, leia `modes/autodrive\.md` \(Resume\) antes de "
                                   r"reapresentar qualquer gate[^\n]*só o gate `final` vai ao humano")

    def test_skill_resume_excepts_the_mechanical_trust(self):
        resume = self.section("Retomada e respostas", SKILL)
        self.assertPattern(resume, r"os demais vão ao Pilot, salvo o `trust`, a `collision`, a `probe` e o `planner`, que são mecânicos \(`modes/autodrive\.md`\)")

    def test_stage_6_checks_the_final_state_of_the_pilots(self):
        stage6 = SKILL.split("### 6. Concluir a entrega validada")[1].split("## Base alternativa")[0]
        self.assertPattern(stage6, r"Revisores, Pilotos, retries e substitutos")

    def test_fixing_at_the_final_gate_resumes_from_the_stage_where_the_run_stopped(self):
        final = self.section("Final gate")
        self.assertPattern(final, r"\| Fix[^\n]*resume from the stage where the run stopped[^\n]*With a worktree, "
                                  r"it is stage 3 of the skill[^\n]*setup, resources and probe[^\n]*stage "
                                  r"4[^\n]*Without a worktree[^\n]*`contract`[^\n]*`contract-r\(N\+1\)`")
        self.assertPattern(final, r"\| Fix[^\n]*`collision`[^\n]*human's guidance counts as their answer to the "
                                  r"gate")

    def test_pilot_dismissed_after_validation_and_named_by_the_first_file(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"dismiss it after validating `pilot-NN\.md`")
        self.assertPattern(pilot, r"name and the label come from the number of the gate's first file")
        self.assertPattern(pilot, r"single re-ask, to the same worker or to a new Pilot if it was already "
                                  r"dismissed")

    def test_caps(self):
        caps = self.section("Caps")
        for term in ("3 contract revisions", "3 code reviews", "+5", "minor"):
            with self.subTest(term=term):
                self.assertIn(term, caps)
        self.assertPattern(caps, r"`adjustment final`.{0,200}reset|reset.{0,200}`adjustment final`")

    def test_counters_come_from_the_journal_after_the_last_final_adjustment(self):
        # M1: o teto de review-NN e os contract-rN da crítica não têm linha em `## Decisions`.
        zeroed = re.search(r"- The caps reset[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(zeroed, r"`pilot\.md` lines with an ISO later than that of the last `adjustment final` "
                                   r"line")
        self.assertPattern(zeroed, r"`report` with `ref` `contract-rN`[^\n]*`review-NN`")
        self.assertNotIn("without another field", zeroed)
        self.assertPattern(self.section("Resume"), r"Rebuild the caps from `pilot\.md` and the `planner` notes, "
                                                     r"as in Caps")

    def test_second_planner_gate_resets_with_final_adjustment(self):
        # M2: depois de Revise the contract no final, o novo contrato tem direito a um Ask again.
        zeroed = re.search(r"- The caps reset[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(zeroed, r"`planner` gate counts by the `planner: re-asked \(mechanical\)` "
                                   r"notes[^\n]*later than the same `adjustment final`")
        self.assertPattern(self.section("Policy per gate"), r"\| `planner` \|[^\n]*second `planner` gate since "
                                                               r"the last `adjustment final`")

    def test_activation_refuses_qualification_and_correction_and_the_request_approves_the_run(self):
        activation = self.section("Activation")
        self.assertPattern(activation, r"refuses[^\n]*`qualification`[^\n]*`correction`|`qualification`[^\n]*`correction`[^\n]*refuses")
        self.assertPattern(activation, r"request[^\n]*is the `approval execution`")
        self.assertPattern(activation, r"`- autodrive: yes`")

    def test_final_gate_only_records_and_does_not_publish(self):
        final = self.section("Final gate")
        self.assertPattern(final, r"`Submit for review`[^\n]*does not push or open an MR")
        self.assertPattern(final, r"Fix[^\n]*Revise the contract[^\n]*Close")
        for line in ("approval final", "adjustment final", "rejection final"):
            with self.subTest(line=line):
                self.assertIn(line, final)
        self.assertNotRegex(final, r"\(pilot\)(?!`)", "o gate final é do humano")

    def test_invalid_pilot_gets_a_single_request_and_then_fails(self):
        self.assertPattern(
            self.section("Pilot"),
            r"`pilot-NN\.md`[^\n]*invalid[^\n]*single re-ask[^\n]*`final` gate as a failure",
        )

    def test_validation_crosses_answer_and_findings(self):
        # I5: `fix F1` com F2 marcado `fix`, ou `deferred` com motivo livre, passavam na validação.
        validation = re.search(r"- Validate `pilot-NN\.md`[^\n]*", self.section("Pilot")).group(0)
        self.assertPattern(validation, r"ids of `answer: fix …` are exactly the findings with action `fix`")
        self.assertPattern(validation, r"`Approve without fixes` comes without a `fix` finding")
        self.assertPattern(validation, r"`deferred` only carries the reason `rewrites-history` or `docs-only`, at "
                                       r"`review-NN`; `docs-only`, at `contract`, only on a `minor` finding of "
                                       r"type `ontology` \(check the Type in the critique\); `cap`, at the "
                                       r"contract cap")

    def test_resume_does_not_reapply_a_pilot_already_in_the_journal(self):
        # I6: `gate:` não traz a ref; o pilot-01.md do contract-r1 passaria pelo gate `contract` do r2.
        self.assertPattern(
            self.section("Resume"),
            r"valid `pilot-NN\.md` for the gate[^\n]*no `gate` line of `pilot\.md` citing it in `ref`",
        )

    def test_pilot_decision_line_format(self):
        self.assertIn('- <ISO> <kind> <ref> [<gate>] (pilot): "<answer>"', self.section("Pilot"))

    def test_pilot_nn_template_carries_the_harness_fields(self):
        template = self.block(self.section("Pilot"))
        self.assertEqual(set(ff.fields(template, ff.PILOT_ANSWER_FIELDS)), set(ff.PILOT_ANSWER_FIELDS))
        self.assertIn("| Id | Severity | Action | Reason |", template)
        for action in ("fix", "reject"):
            self.assertIn(f"| {action} |", template)

    def test_journal_uses_the_harness_vocabulary(self):
        journal = self.section("Journal")
        for term in (*ff.STAGES, *ff.EVENTS):
            with self.subTest(term=term):
                self.assertIn(f"`{term}`", journal)
        self.assertIn("| ISO | stage | event | decision | detail | ref |", journal)
        self.assertPattern(journal, r"write both in the same turn with `--decision` and `--journal` in the same "
                                    r"call")
        self.assertPattern(journal, r"The script uses the same ISO on both lines")
        self.assertIn("scripts/record.py write", journal)
        # M5: ordem fixa e a retomada completa a linha `gate` que a queda deixou de fora.
        self.assertPattern(journal, r"the `## Decisions` line first, then the `gate` line")
        self.assertPattern(
            self.section("Resume"),
            r"`\(pilot\)` line in `## Decisions` without a `gate` line with the same ISO[^\n]*`record\.py "
            r"resume`[^\n]*write the missing `gate` line[^\n]*last valid `pilot-NN\.md` of the gate[^\n]*without "
            r"reapplying the decision",
        )
        self.assertPattern(journal, r"Use as the key the accepted `pilot-NN\.md` and that file as the journal's "
                                    r"`ref`")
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
            self.section("Caps"),
            r"two failed attempts[^\n]*still stops the run[^\n]*`final` gate as a failure[^\n]*Pilot does not "
            r"answer",
        )

    def test_resume_executes_the_effect_of_an_already_written_decision(self):
        # Queda entre gravar a decisão e mudar a fase: sem esta regra, a fase `awaiting-*` reabria o gate
        # e um Pilot novo gravava uma segunda decisão, talvez diferente.
        resume = self.section("Resume")
        self.assertPattern(resume, r"Decision written and effect interrupted[^\n]*`gate` line in `pilot\.md` "
                                   r"later than the last `report` line")
        self.assertPattern(resume, r"Do not recruit a Pilot or write another line: carry out the action of that "
                                   r"decision[^\n]*`Fail`, going to the `final` gate")
        self.assertPattern(resume, r"already left on disk[^\n]*is not repeated")
        # Depois de um Approve, o run espera no gate `final` com a linha `gate` ainda posterior ao último relatório.
        self.assertPattern(resume, r"Decision written and effect interrupted[^\n]*the two waiting states of the "
                                   r"`final` gate are human")

    def test_resume_does_not_change_the_mode(self):
        self.assertPattern(self.section("Resume"), r"`autodrive`[^\n]*does not")

    def test_autodrive_review(self):
        review = MODES["review"]
        for term in ("autodrive", "phase: delivery", "`final` gate"):
            with self.subTest(term=term):
                self.assertIn(term, review)

    def test_autodrive_review_cap(self):
        section = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertIn("third", section)
        self.assertIn("adjustment final", section)
        self.assertNotIn("review-03", section)
        self.assertPattern(section, r"gate of stage 6 goes to the Pilot, not to the human")
        self.assertIn("follow the Caps of `modes/autodrive.md`", section)
        self.assertPattern(section, r"up to the cap of 3")

    def test_notify_never_pauses(self):
        self.assertIn("notify", ADAPTERS_README)
        self.assertIn("never pauses", ADAPTERS_README)
        self.assertPattern(self.section("Journal"), r"`notify`[^\n]*`notify: yes`")

    def test_pause_goes_in_the_journal_and_the_notice(self):
        # O humano está ausente no auto drive: pausa sem evento nem aviso fica muda fora do Claude Code.
        journal = self.section("Journal")
        self.assertPattern(journal, r"`pause` marks every write of `phase: paused`[^\n]*`next action` in `detail`")
        self.assertPattern(journal, r"`notify`[^\n]*milestones:[^\n]*pause")
        self.assertPattern(ADAPTERS_README, r"`notify`[^\n]*auto drive milestones[^\n]*pause")

    def test_no_adapter_has_a_notice(self):
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                self.assertRegex(text, r"\| `notify` \| no \|")

    def test_minor_only_round_is_unique(self):
        # Meio-termo (decisão do humano, 2026-11-16): nit não abre sozinho ciclo após ciclo de build, QA e revisão.
        cap = re.search(r"- At most one fix round with only `minor`[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"`adjustment review-NN \(pilot\)`[^\n]*without `blocking`")
        self.assertPattern(cap, r"following `review-NN` also without `blocking` does not go to the "
                                r"Pilot[^\n]*`final` gate[^\n]*deferred `minor`")
        self.assertPattern(cap, r"With any `blocking`[^\n]*fixes all of them, `minor` included")
        self.assertPattern(self.section("Policy per gate"), r"code review with only `minor`[^\n]*at most one "
                                                               r"round")
        self.assertPattern(cap, r"write `final \| stage-start` with the decision `minor deferred`")
        auto = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"second review with only `minor`, do not present the gate to the Pilot")

    def test_claude_code_autodrive_probe(self):
        claude_code = ADAPTER_FILES["claude-code"]
        self.assertIn("autodrive", claude_code)
        self.assertIn("code 0", claude_code)
        # Código 0 e `probe.md` válido decidem sozinhos: recrutar um Pilot só repetiria a regra.
        self.assertPattern(claude_code, r"Orchestrator answers the `probe` gate by the mechanical "
                                        r"rule[^\n]*without the Pilot")
        self.assertPattern(self.section("Policy per gate"), r"\| `probe` \| Does not go to the Pilot[^\n]*code "
                                                               r"0[^\n]*mechanical case")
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
        self.assertPattern(MODES["review"], r"with the `effective gate:` note in `## Notes`, its command")
        self.assertPattern(SKILL, r"daí em diante ele vale, em toda rodada, no lugar do campo do perfil, no pedido e na validação do `PASS`")
        self.assertIn("`effective test:`", SKILL)

    def test_m2_evidence_harness_stays_in_evidence_and_leaves_the_worktree(self):
        qa = REQUESTS["qa"]
        self.assertPattern(qa, r"evidence harness[^\n]*source is also kept in "
                               r"`\{\{run_dir\}\}/\{\{prefix\}\}<name>`[^\n]*remove it from the worktree and `git "
                               r"status --porcelain` comes back empty with the same `HEAD`")
        self.assertPattern(qa, r"`## Observations` says the harness is not part of the commit")
        # o teste permanente continua exigindo commit do Developer
        self.assertPattern(qa, r"A new test you propose as permanent coverage[^\n]*only counts after the "
                               r"Developer includes it in a commit")

    def test_m2_generator_in_qa_comes_back_clean(self):
        self.assertPattern(REQUESTS["qa"], r"a command that rewrites a repository file \(code generator\) is "
                                           r"followed by `git status --porcelain`, which must come back empty")

    def test_m3_test_list_uses_extended_regex_and_predictable_name(self):
        self.assertIn("`python3 <skill>/scripts/rounds.py before <run_dir>`", SKILL)
        self.assertIn("`tests-before-rNN.txt`", SKILL)

    def test_m4_open_and_resolved_gap_have_their_own_format(self):
        for format_name in ("`- open gap: <what is missing> (decides: <who>)`",
                        "`- resolved gap: <what was missing> (reading: <which>; reason: <why>)`",
                        "`- note: <text>`"):
            with self.subTest(format_name=format_name):
                self.assertGreaterEqual(REQUESTS["planner"].count(format_name), 2)  # literal e explicação do modelo
        self.assertIn("Só `open gap` exige decisão antes da aprovação do contrato.", SKILL)
        policy = self.section("Policy per gate")
        self.assertPattern(policy, r"no `open gap:` line[^|]*`resolved gap:` and `note:` do not block")
        self.assertPattern(policy, r"a reading that widens the ticket's scope is an `open gap` and becomes Adjust")
        self.assertPattern(self.section("Pilot"), r"`## Gaps` section carries one row `\| gap \| class \| "
                                                  r"decision \|`")

    def test_m5_docs_only_minor_does_not_open_a_round(self):
        policy = self.section("Policy per gate")
        self.assertPattern(policy, r"purely documentary `minor`[^.]*opens no round[^.]*`deferred` with the reason "
                                   r"`docs-only`[^.]*deferred `minor`")
        self.assertPattern(policy, r"documentary `minor` finding, in the terms of the paragraph above, gets "
                                   r"`deferred`")
        self.assertPattern(self.section("Pilot"), r"`deferred` carries the reason `rewrites-history` or "
                                                  r"`docs-only` at `review-NN`")
        self.assertPattern(self.section("Final gate"), r"the deferred `minor` \(the `docs-only` deferred ones go "
                                                       r"here\)")

    def test_final_gate_brings_the_qa_observations(self):
        self.assertPattern(self.section("Final gate"), r"QA observations of the last round \(`## Observations` of "
                                                       r"`round-NN-qa.md`")

    def test_reviewer_describes_the_final_state_and_the_developer_fixes_the_finding(self):
        review = MODES["review"]
        self.assertPattern(review, r"the Suggestion describes the final state of the excerpt[^\n]*with the "
                                   r"Suggestion applied, the Finding no longer holds")
        self.assertPattern(review, r"Fix what the Finding describes; the Suggestion is one way, not the limit")

    def test_reviewer_cites_path_line_and_inferred_stays_in_the_observations(self):
        review = MODES["review"]
        self.assertPattern(review, r"Every finding cites in `Location` the `path:line`[^\n]*`- inferred: ")
        self.assertPattern(review, r"scripts/rounds\.py review <run_dir>")
        self.assertPattern(review, r"- inferred: <only when there is one")

    def test_b2_request_is_kept_and_the_check_leaves_a_note(self):
        self.assertIn("`<run_dir>/requests/<papel em minúsculas>-rNN.md`", SKILL)
        self.assertIn("o novo pedido leva `-retry` (Developer, Critic, Reviewer) ou `-reask` (QA) antes de `.md`", SKILL)
        self.assertIn("o script grava em `## Notes` a linha `- <ISO> request <papel>-rNN: request.py 0`", SKILL)
        self.assertNotIn("e registre em `## Notes` a linha `- <ISO> pedido", SKILL)

    def test_b2b_request_written_once_and_the_worker_reads_from_the_file(self):
        self.assertIn("imprime `send: <caminho>`", SKILL)
        self.assertIn("`<insumos>/request-developer-rNN.md`", SKILL)
        claude_code = ADAPTER_FILES["claude-code"]
        self.assertNotIn("initial instruction equal to the request", claude_code)
        self.assertNotIn("Deliver a complete request", claude_code)
        self.assertIn('`role: <Role>` and, on the next line, "Read the file <path> and follow the request '
                      'written in it."',
                      claude_code)
        self.assertPattern(claude_code, r"never copy the text of the request into the `prompt`")
        self.assertPattern(claude_code, r"Developer[^\n]*never[^\n]*`<run_dir>`")
        self.assertPattern(claude_code, r"Retry and reask[^\n]*`SendMessage`[^\n]*short prompt")
        for host, text in ADAPTER_FILES.items():
            self.assertNotIn("Pedido inteiro", text, host)
            self.assertNotIn("pedido manual", text, host)

    def test_b3_exact_developer_command_with_the_run_resource(self):
        self.assertPattern(REQUESTS["developer"], r"In `## Checks`, write the exact command of each check, copied "
                                                  r"from the terminal")
        self.assertPattern(SKILL, r"destino desta execução \(o RUN_ID ou o UDID registrado em `environment.md`\) nos "
                                  r"comandos do `test` e do `gate` em `## Checks`, quando a "
                                  r"plataforma define placeholder de recurso")
        self.assertPattern(SKILL, r"os demais comandos de `## Checks` \(item listado\): confira que usam o recurso "
                                  r"desta execução")

    def test_b5_ios_platform_declares_visual_validation(self):
        text = (ROOT / "skills/fire/platforms/ios-simulator.md").read_text()
        section = text.split("## Visual validation", 1)[1].split("\n## ", 1)[0]
        for excerpt in ("Real-screen harness", "It does not give `PASS` on a full-screen expectation", "system "
                                                                                                  "permission "
                                                                                                  "alerts",
                       "xcresulttool get test-results summary", "- reproducible variants:", "fire-measurements/1"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)
        self.assertIn("`## Visual validation` da plataforma", SKILL)


class AutodriveFindingsProj305Test(unittest.TestCase):
    """Guards das correções da análise do autodrive do PROJ-305."""

    def test_final_gate_comes_from_a_script_and_repeats_what_decides_in_the_question(self):
        final = MODES["autodrive"].split("## Final gate", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`python3 <skill>/scripts/final.py <run_dir>`", final)
        self.assertIn("Show the full output before the question", final)
        self.assertIn("Use the printed recommendation", final)
        self.assertIn("Repeat in the question itself", final)

    def test_fix_without_guidance_keeps_the_gate_open(self):
        mode = MODES["autodrive"]
        answer = next(line for line in mode.splitlines() if line.startswith("| Fix without guidance |"))
        self.assertIn("`phase: awaiting-decision`", answer)
        self.assertIn("`next action: guide the final adjustment`", answer)
        self.assertIn("only after receiving the guidance", answer)
        resume = mode.split("## Resume", 1)[1]
        self.assertIn("`next action: guide the final adjustment`: take up the guidance question", resume)
        # Queda entre a decisão final e o efeito: aplica o efeito pela linha já gravada, sem nova pergunta.
        self.assertIn("A final answer already recorded in `final | end` after the last opening closes that "
                      "gate's question", resume)
        self.assertIn("If the effect already left a new contract or round on disk, go on from there", resume)
        self.assertIn("Use `final-N-opening` for the opening and `final-N-answer` for the answer", mode)
        self.assertIn("scripts/record.py resume", SKILL)

    def test_reduced_qa_only_for_a_test_adjustment(self):
        self.assertIn("QA reduzido, só para ajuste que muda apenas teste", SKILL)
        self.assertIn("`git diff --name-only <commit do PASS>..HEAD` lista só caminhos de `test_paths`", SKILL)
        self.assertIn("`- <ISO> reduced qa rNN: <commit do PASS>..<HEAD>`", SKILL)
        self.assertIn("`evidence/rNN-discriminates.txt`", SKILL)
        self.assertIn("`inherited rMM` na evidência", SKILL)
        self.assertIn("Arquivo fora de `test_paths` ou contraprova que não discrimina: QA completo", SKILL)

    def test_test_only_minor_does_not_open_a_round(self):
        policy = MODES["autodrive"].split("## Policy per gate", 1)[1].split("| Gate |", 1)[0]
        self.assertIn("a test title or test code, without changing product code", policy)
        self.assertIn("the last round's QA proved the behavior with its own evidence", policy)

    def test_new_test_enters_the_canonical_gate(self):
        self.assertIn("`## New tests` da plataforma", SKILL)
        self.assertIn("o QA confere a seleção no arquivo e executa o teste novo, e o Reviewer confere no log e nos artefatos que o gate "
                      "o executou", SKILL)
        self.assertIn("does the new test run in the `gate`", MODES["review"])
        ios = (ROOT / "skills/fire/platforms/ios-simulator.md").read_text()
        section = ios.split("## New tests", 1)[1].split("\n## ", 1)[0]
        for excerpt in ("DemoAppFastTests.xctestplan", "FAST_SWIFT_TESTING_SUITES", "`## Files`"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)

    def test_expectations_does_not_prescribe_the_test_method(self):
        self.assertIn("Expectations describes observable behavior and does not prescribe the method of the "
                      "permanent test", REQUESTS["planner"])
        self.assertIn("goes in Intent or Context, which the Developer receives", REQUESTS["planner"])
        self.assertIn("never the text of an expectation as a demand on the method of the test", MODES["review"])

    def test_autodrive_run_md_is_written_by_literal_path_to_open_the_panel(self):
        activation = MODES["autodrive"].split("## Activation", 1)[1].split("\n## ", 1)[0]
        self.assertIn("The `/fire-painel` panel opens on its own when the `Write` or `Edit` tool writes `run.md`", activation)
        self.assertIn("literal absolute path", activation)
        self.assertIn('never through `cat > "$RD/run.md"`', activation)


class FireProbeReturnTest(unittest.TestCase):
    def test_probe_literal_asks_for_the_return_line(self):
        self.assertIn("Run, without changing or rewriting it, `sh '{{skill}}/scripts/probe.sh' '{{worktree}}' "
                      "'{{inputs_dir}}' '{{run_dir}}/probe.md' {{probe}}` and return the output and the exit "
                      "code. Finally, answer on a single line `FIRE-DONE {{run_dir}}/probe.md`, or `FIRE-BLOCKED "
                      "{{run_dir}}/probe.md <reason>` if you could not run the script.", REQUESTS["probe"])

class FireStepWrapperAdapterTest(unittest.TestCase):
    def test_claude_code_chains_the_next_script_to_wait(self):
        cc = ADAPTER_FILES["claude-code"]
        for excerpt in ("wait.py --name <name> <output> && python3 <skill>/scripts/inputs.py --check "
                        "<run_dir>/contract-rN.md && cat <output>",
                       "wait.py --name <name> <output> && python3 <skill>/scripts/rounds.py qa <run_dir>"):
            self.assertIn(excerpt, cc)
        self.assertNotIn("&& python3 <skill>/scripts/step.py build", cc)
        # a frase que test_isolation fixa continua
        self.assertIn("run without changing or rewriting it `python3 <skill>/scripts/wait.py --name <name> "
                      "<output>`", cc)

    def test_claude_code_waits_in_the_same_turn_as_the_request(self):
        cc = ADAPTER_FILES["claude-code"]
        self.assertIn("In the same message as the `Agent` or `SendMessage`", cc)
        self.assertNotIn("agentId", cc)
        self.assertNotIn("the path of the worker's transcript", cc)
        self.assertIn("Code 3", cc)

    def test_claude_code_requests_before_waiting(self):
        cc = ADAPTER_FILES["claude-code"]
        self.assertNotIn("parallel Bash call", cc)
        self.assertNotIn("even before the `Agent` creates it", cc)
        self.assertIn("first the `Agent` or `SendMessage`, then the Bash call", cc)
        self.assertIn("The name returned by `Agent` is the `name` passed", cc)

    def test_claude_code_only_stops_an_active_worker(self):
        dismiss = ADAPTER_FILES["claude-code"].split("## Dismiss", 1)[1]
        self.assertIn("`worker: stopped`", dismiss)
        self.assertIn("`worker: active`", dismiss)
        self.assertIn("TaskStop(<name>)", dismiss)

class OpenCandidatesTest(unittest.TestCase):
    def test_project_gate_uses_the_candidate_line(self):
        self.assertIn("da linha `candidate:` do script", SKILL)
        self.assertIn("em cada opção, o `repository` do perfil candidato", SKILL)
        self.assertNotIn("lido do arquivo do candidato na pasta de perfis", SKILL)


class PlatformArtifactsTest(unittest.TestCase):
    def test_ios_says_who_copied_the_summaries(self):
        ios = (ROOT / "skills/fire/platforms/ios-simulator.md").read_text(encoding="utf-8")
        self.assertNotIn("that it copied", ios)
        self.assertIn("`xcresult` summaries that `step.py gate` copied", ios)


if __name__ == "__main__":
    unittest.main()


class FireAssembledRequestTest(unittest.TestCase):
    def test_skill_orders_assembling_the_four_requests(self):
        self.assertIn("python3 <skill>/scripts/request.py assemble <run_dir> <Papel>", SKILL)
        self.assertIn("na mesma chamada Bash", SKILL)
        for role in ("Planner", "Probe", "Developer", "QA", "Critic"):
            with self.subTest(role=role):
                self.assertIn(f"request.py assemble <run_dir> {role}", SKILL)
        self.assertIn("request.py assemble <run_dir> Reviewer", MODES["review"])
        self.assertIn("request.py assemble <run_dir> Pilot --gate <gate>", MODES["autodrive"])

    def test_reader_literals_in_the_docs_and_templates_are_the_same(self):
        # R3 do PROJ-202: o modelo é o que o worker lê; a doc diz o que ele leva, e os dois não podem divergir
        literal = re.compile(r'(?:literally:?|literalmente:?) "([^"]+)"')
        pilot = MODES["autodrive"].split("\n## Pilot\n", 1)[1].split("\n## ", 1)[0]
        passo3 = MODES["review"].split("\n3. ", 1)[1].split("\n4. ", 1)[0]
        fix = MODES["review"].split("## Fix review", 1)[1].split("\n## ", 1)[0]
        passo5 = re.search(r"^   - Com `isolated_context: yes`, grave `phase: critique`[^\n]*", SKILL, re.M).group(0)
        for template, excerpt, how_many in (("pilot", pilot, 1), ("reviewer", passo3, 6), ("reviewer", fix, 1),
                                        ("critic", passo5, 1)):
            findings = literal.findall(excerpt)
            self.assertEqual(len(findings), how_many, template)
            for frase in findings:
                with self.subTest(template=template, frase=frase[:50]):
                    self.assertIn(frase.replace("review-MM", "review-{{mm}}"), REQUESTS[template])

    def test_skill_no_longer_has_the_worker_literals(self):
        for literal in ("Work only in `directory:`: enter it", "Record each requirement once",
                        "Do not run the canonical gate", "The shell of your commands is zsh",
                        "Write the least code that fully meets the contract"):
            with self.subTest(literal=literal):
                self.assertNotIn(literal, SKILL)
                self.assertTrue(any(literal in text for text in (*REQUESTS.values(), REQUEST_PY)))

    def test_stage_1_planner_receives_the_stage_2_request(self):
        stage2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("ao Planner recrutado na etapa 1", stage2)
        self.assertNotIn("recrute `fire-<RUN_ID>-planner-rN`", stage2)

    def test_planner_template_triggers_keep_without_opening_a_critique(self):
        self.assertIn("or record a relevant technical decision without opening a critique.", REQUESTS["planner"])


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
        self.assertIn("`permission:` line of `step.py open`", text)
        self.assertIn("printenv CLAUDE_PID", text)

    def test_roots_without_open_by_shell(self):  # retomada, teardown e correção não rodam o abrir
        self.assertRegex(SKILL, r"Sem o `open`[^\n]*shell[^\n]*vazia")

    def test_repository_checked_by_the_sheet(self):
        self.assertIn("pelas linhas `repository:` e `origin:` do `open`, sem outro comando", SKILL)

    def test_size(self):
        self.assertLessEqual(len(SKILL.encode()), 73600)  # +100: ponteiro do QA proporcional para modes/review.md; +100: ponteiros do aceite visual para modes/visual-ticket.md; +600: Record erratum no gate `decision` (R6 do PROJ-202)
        self.assertLessEqual(len(ADAPTER_FILES["claude-code"].encode()), 10248)
