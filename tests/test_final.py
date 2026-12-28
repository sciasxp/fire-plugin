"""Resumo do gate `final` a partir dos artefatos da execução (`scripts/final.py`)."""
from __future__ import annotations

import subprocess
import sys
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import final  # noqa: E402

SCRIPT = SCRIPTS / "final.py"
REVISAO = """# Review {n}
- run: X
- review: {n}
- commit: abc
- verdict: {veredito}

| Id | Severity | Location | Finding | Suggestion |
|---|---|---|---|---|
{linhas}

## Observations
- x
"""


class FinalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        (self.run_dir / "run.md").write_text(
            "# Fire PROJ-1\n- contract: contract-r2.md\n- branch: feat/PROJ-1-x\n- worktree: /w\n"
            "- last validated commit: deadbeef\n\n## Notes\n")
        for nome in ("contract-r1.md", "contract-r2.md", "round-01-build.md", "round-02-build.md"):
            (self.run_dir / nome).write_text("x")

    def test_arquivo_fora_de_utf8_sai_2(self):
        (self.run_dir / "run.md").write_bytes(b"# Fire PROJ-1\n- contract: contract-r2.md \xe9\n\n## Notes\n")
        erro = io.StringIO()
        with contextlib.redirect_stderr(erro), contextlib.redirect_stdout(io.StringIO()):
            codigo = final.main([str(self.run_dir)])
        self.assertEqual(codigo, 2)
        self.assertIn("ilegível", erro.getvalue())

    def revisao(self, n: str, linhas: str, veredito: str = "APPROVE", nome: str | None = None):
        (self.run_dir / (nome or f"review-{n}.md")).write_text(REVISAO.format(n=n, veredito=veredito, linhas=linhas))

    def piloto(self, nome: str, gate: str, linhas: str):
        (self.run_dir / nome).write_text(
            f"# Pilot\n- run: X\n- gate: {gate}\n- option: Fix a selection\n\n## Findings\n"
            f"| Id | Severity | Action | Reason |\n|---|---|---|---|\n{linhas}\n")

    def diario(self, linhas: str):
        (self.run_dir / "pilot.md").write_text(linhas)

    def test_resume_contratos_rodadas_e_ultimo_commit(self):
        saida = final.montar(self.run_dir)
        self.assertIn("revisões de contrato: 2 (contract-r1.md, contract-r2.md); vigente contract-r2.md", saida)
        self.assertIn("rodadas: 2", saida)
        self.assertIn("last validated commit: deadbeef", saida)
        self.assertIn("branch: feat/PROJ-1-x", saida)

    def test_acoes_do_piloto_e_menor_sem_piloto_adiado(self):
        self.revisao("01", "| F1 | minor | a.swift:1 | x | y |")
        self.piloto("pilot-02.md", "review-01", "| F1 | minor | fix | reason |")
        self.revisao("02", "| F1 | minor | b.swift:2 | x | y |")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: F1 de review-01 (minor): fix (reason)", saida)
        self.assertIn("`minor` adiados: F1 de review-02 (minor): sem Pilot (cap)", saida)
        self.assertIn("`minor` pendentes: none", saida)

    def test_pendente_documental_vai_para_adiados_e_historico_para_pendentes(self):
        self.revisao("01", "| F1 | minor | a | x | y |\n| F2 | minor | b | x | y |")
        self.piloto("pilot-01.md", "review-01",
                    "| F1 | minor | deferred | docs-only |\n| F2 | minor | deferred | rewrites-history |")
        self.diario("| 2026-11-23T18:59:14Z | final | stage-start | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`minor` adiados: F1 de review-01 (minor): deferred (docs-only)", saida)
        self.assertIn("pendentes de histórico: F2 de review-01 (minor): deferred (rewrites-history)", saida)
        self.assertIn("recomendada: Submit for review", saida)

    def test_pendente_do_teto_do_contrato_sobrevive_a_ajuste_final_sem_novo_contrato(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisions\n'
                       '- 2026-11-23T17:53:50Z approval contract-r2 [contract] (pilot): "Approve"\n'
                       '- 2026-11-23T19:00:35Z adjustment final: "Fix os testes"\n')
        self.piloto("pilot-05.md", "contract",
                    "| **A1** | `minor` | deferred | cap |\n| A2 | minor | reject | outside |")
        self.piloto("pilot-06.md", "contract", "| A3 | minor | deferred | cap |")
        self.diario("| 2026-11-23T17:53:50Z | contract | gate | Approve | cap | pilot-05.md |\n"
                    "| 2026-11-23T20:15:01Z | final | stage-start | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`minor` pendentes: A1 de contract-r2 (minor): deferred (cap)", saida)
        self.assertNotIn("A2 de", saida)
        self.assertNotIn("A3 de", saida)
        self.assertIn("recomendada: Fix", saida)

    def test_pendente_do_teto_com_explicacao_no_formato_do_piloto(self):
        # PROJ-202/20261128T123450Z, pilot-14.md (aprova o contract-r11 no teto): o motivo vem como
        # `teto: <explicação>`; a 4ª abertura do gate
        # `final` saiu com "`minor` pendentes: none" e "recomendada: Submit for review".
        c1 = ("cap: busca de Pendências com lista em branco depois de rolar até o fim no vidro do iOS 27.2 (E13, R8); "
              "lista, busca e LazyVStack não mudam no diff, vai ao gate final como menor adiado")
        c2 = ("cap: redação de Dynamic Type em `## Out of scope` contra o invariante de Acessibilidade do AGENTS.md; "
              "só redação, vai ao gate final como menor adiado")
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("contract-r2.md", "contract-r11.md") + '\n## Decisions\n'
                       '- 2026-11-29T00:13:10Z approval contract-r11 [contract] (pilot): "Approve"\n')
        (self.run_dir / "contract-r11.md").write_text("x")
        self.piloto("pilot-14.md", "contract", f"| C1 | minor | deferred | {c1} |\n| C2 | minor | deferred | {c2} |")
        self.diario("| 2026-11-29T00:13:10Z | contract | gate | Approve | cap | pilot-14.md |\n"
                    "| 2026-11-29T03:24:00Z | final | stage-start | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn(f"`minor` pendentes: C1 de contract-r11 (minor): deferred ({c1}); "
                      f"C2 de contract-r11 (minor): deferred ({c2})", saida)
        self.assertIn("recomendada: Fix", saida)

    def test_pendente_do_teto_aceita_explicacao_entre_parenteses_e_so_o_prefixo_inteiro(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisions\n'
                       '- 2026-11-23T17:53:50Z approval contract-r2 [contract] (pilot): "Approve"\n')
        self.piloto("pilot-05.md", "contract", "| A1 | minor | deferred | cap (3ª revisão) |\n"
                                                "| A2 | minor | deferred | tetos baixos |")
        self.diario("| 2026-11-23T17:53:50Z | contract | gate | Approve | cap | pilot-05.md |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`minor` pendentes: A1 de contract-r2 (minor): deferred (cap (3ª revisão))\n", saida)

    def test_pendente_documental_do_contrato_vai_para_adiados_e_nao_para_pendentes(self):
        # R4 (PROJ-202): o `minor` de ontologia do gate `contract` é `deferred` com o motivo `docs-only`
        # e, como no `review-NN`, vai ao gate `final` como `minor` adiado, sem tirar a recomendação de Submit for review.
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisions\n'
                       '- 2026-11-29T10:00:00Z approval contract-r2 [contract] (pilot): "Approve"\n')
        self.piloto("pilot-03.md", "contract", "| C1 | minor | deferred | docs-only: regra sem linha em ## Ontology |")
        self.diario("| 2026-11-29T10:00:00Z | contract | gate | Approve | 1 menor documental | pilot-03.md |\n"
                    "| 2026-11-29T11:00:00Z | final | stage-start | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`minor` adiados: C1 de contract-r2 (minor): deferred (docs-only: regra sem linha em ## Ontology)",
                      saida)
        self.assertIn("`minor` pendentes: none", saida)
        self.assertIn("recomendada: Submit for review", saida)

    def test_contrato_aprovado_no_teto_separa_o_teto_pendente_do_documental_adiado(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisions\n'
                       '- 2026-11-29T10:00:00Z approval contract-r2 [contract] (pilot): "Approve"\n')
        self.piloto("pilot-03.md", "contract",
                    "| C1 | minor | deferred | cap: mecanismo de altura não dito |\n"
                    "| C2 | minor | deferred | docs-only: regra sem linha em ## Ontology |\n"
                    "| C3 | minor | reject | outside |")
        self.diario("| 2026-11-29T10:00:00Z | contract | gate | Approve | cap | pilot-03.md |\n"
                    "| 2026-11-29T11:00:00Z | final | stage-start | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`minor` pendentes: C1 de contract-r2 (minor): deferred (cap: mecanismo de altura não dito)\n",
                      saida)
        self.assertIn("`minor` adiados: C2 de contract-r2 (minor): deferred (docs-only: regra sem linha em ## Ontology)\n",
                      saida)
        self.assertNotIn("C3 de", saida)
        self.assertIn("recomendada: Fix", saida)

    def test_pendente_documental_e_historico_com_explicacao(self):
        self.revisao("01", "| F1 | minor | a | x | y |\n| F2 | minor | b | x | y |")
        self.piloto("pilot-01.md", "review-01",
                    "| F1 | minor | deferred | docs-only: nome do teste |\n"
                    "| F2 | minor | deferred | rewrites-history (corpo do commit documental) |")
        self.diario("| 2026-11-23T18:59:14Z | final | stage-start | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`minor` adiados: F1 de review-01 (minor): deferred (docs-only: nome do teste)\n", saida)
        self.assertIn("pendentes de histórico: F2 de review-01 (minor): deferred (rewrites-history (corpo do "
                      "commit documental))", saida)
        self.assertIn("recomendada: Submit for review", saida)

    def test_revisoes_de_contrato_em_ordem_numerica(self):
        for nome in ("contract-r10.md", "contract-r11.md"):
            (self.run_dir / nome).write_text("x")
        self.assertIn("revisões de contrato: 4 (contract-r1.md, contract-r2.md, contract-r10.md, contract-r11.md)",
                      final.montar(self.run_dir))

    def test_revisao_sem_piloto_so_e_adiada_quando_diario_registra(self):
        self.revisao("03", "| F1 | minor | a.swift:1 | x | y |")
        for decisao, grupo, recomendada in (
            ("-", "pendentes", "Fix"),
            ("minor deferred", "adiados", "Submit for review"),
        ):
            with self.subTest(decisao=decisao):
                self.diario(f"| 2026-11-23T18:59:14Z | final | stage-start | {decisao} | pronto | - |\n")
                saida = final.montar(self.run_dir)
                self.assertIn(f"`minor` {grupo}: F1 de review-03 (minor): sem Pilot (cap)", saida)
                self.assertIn(f"recomendada: {recomendada}", saida)

    def test_recomendacao_de_falha_depende_do_motivo_do_gate_aberto(self):
        falha = "| 2026-11-23T17:25:47Z | final | failure | - | cap com blocking | contract-r2-critique.md |\n"
        self.diario(falha)
        self.assertIn("result: failure (cap com blocking)", final.montar(self.run_dir))
        self.assertIn("recomendada: none", final.montar(self.run_dir))
        resposta = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.run_dir), "--recommended-on-failure", "Revise the contract"],
            check=True, capture_output=True, text=True,
        )
        self.assertIn("recomendada: Revise the contract", resposta.stdout)
        self.diario(falha + "| 2026-11-23T17:28:17Z | final | end | Revise the contract | answer | - |\n")
        self.assertIn("recomendada: none", final.montar(self.run_dir, "Revise the contract"))

    def test_achado_ausente_na_revisao_seguinte_vira_corrigido(self):
        # PROJ-306/20261119T134013Z: pendente documental e teto corrigidos por `adjustment final`.
        self.revisao("01", "| F1 | minor | t.swift:659 | x | y |\n| F2 | minor | r.swift:9 | x | y |")
        self.piloto("pilot-01.md", "review-01", "| F1 | minor | deferred | docs-only |\n| F2 | minor | reject | outside |")
        self.revisao("02", "| F1 | minor | v.swift:3 | x | y |")
        self.revisao("03", "| F1 | minor | v.swift:3 | x | y |")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: F1 de review-01 (minor): deferred (docs-only); ausente em review-02", saida)
        self.assertIn("achados recusados: F2 de review-01 (minor): reject (outside)", saida)
        # O achado que a revisão seguinte repete (mesmo Id e Local) aparece uma vez, pela aparição mais recente.
        self.assertIn("`minor` adiados: F1 de review-03 (minor): sem Pilot (cap)", saida)
        self.assertNotIn("F1 de review-02", saida)

    def test_revisao_de_correcao_so_prova_o_achado_corrigido(self):
        # A revisão de correção julga só os achados selecionados: a ausência de um não selecionado não prova nada.
        self.revisao("01", "| F1 | minor | a.swift:1 | x | y |\n| F2 | minor | b.swift:2 | x | y |")
        self.piloto("pilot-01.md", "review-01", "| F1 | minor | fix | m |\n| F2 | minor | deferred | docs-only |")
        self.revisao("02", "")
        escopo = (self.run_dir / "review-02.md").read_text().replace("- commit: abc\n", "- commit: abc\n- scope: fix review-01\n")
        (self.run_dir / "review-02.md").write_text(escopo)
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: F1 de review-01 (minor): fix (m); ausente em review-02", saida)
        self.assertIn("`minor` adiados: F2 de review-01 (minor): deferred (docs-only)", saida)
        self.assertNotIn("F2 de review-01 (minor): deferred (docs-only); ausente", saida)

    def escopo(self, numero, base):
        arquivo = self.run_dir / f"review-{numero}.md"
        arquivo.write_text(arquivo.read_text().replace("- commit: abc\n", f"- commit: abc\n- scope: fix review-{base}\n"))

    def test_revisao_completa_depois_da_de_correcao_prova_o_achado_nao_selecionado(self):
        # review-01, review-02 de correção, review-03 completa que não repete F2: F2 foi corrigido (regressão PROJ-306).
        self.revisao("01", "| F1 | minor | a.swift:1 | x | y |\n| F2 | minor | b.swift:2 | x | y |")
        self.piloto("pilot-01.md", "review-01", "| F1 | minor | fix | m |\n| F2 | minor | deferred | docs-only |")
        self.revisao("02", "")
        self.escopo("02", "01")
        self.revisao("03", "")
        saida = final.montar(self.run_dir)
        self.assertIn("F1 de review-01 (minor): fix (m); ausente em review-02", saida)
        self.assertIn("F2 de review-01 (minor): deferred (docs-only); ausente em review-03", saida)
        self.assertIn("`minor` adiados: none", saida)

    def test_achado_corrigir_repetido_na_revisao_de_correcao_nao_conta_como_corrigido(self):
        self.revisao("01", "| F1 | minor | a.swift:1 | x | y |")
        self.piloto("pilot-01.md", "review-01", "| F1 | minor | fix | m |")
        self.revisao("02", "| F1 | minor | a.swift:1 | x | y |")
        self.escopo("02", "01")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: none", saida)
        self.assertNotIn("F1 de review-01", saida)
        self.assertIn("`minor` adiados: F1 de review-02 (minor): sem Pilot (cap)", saida)

    def test_correcoes_encadeadas_provam_o_achado_pela_ultima_aparicao(self):
        # review-02 de correção repete F1; nova correção; review-03 de correção de 02 não o repete: F1 foi corrigido.
        self.revisao("01", "| F1 | blocking | a.swift:1 | x | y |")
        self.piloto("pilot-01.md", "review-01", "| F1 | blocking | fix | m |")
        self.revisao("02", "| F1 | blocking | a.swift:1 | x | y |")
        self.escopo("02", "01")
        self.piloto("pilot-02.md", "review-02", "| F1 | blocking | fix | m |")
        self.revisao("03", "")
        self.escopo("03", "02")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: F1 de review-02 (blocking): fix (m); ausente em review-03", saida)
        self.assertNotIn("F1 de review-01", saida)
        self.assertIn("`minor` pendentes: none", saida)

    def test_corrigir_repetido_pela_revisao_completa_nao_conta_como_corrigido(self):
        self.revisao("01", "| F1 | minor | a.swift:1 | x | y |")
        self.piloto("pilot-01.md", "review-01", "| F1 | minor | fix | m |")
        self.revisao("02", "| F1 | minor | a.swift:1 | x | y |")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: none", saida)

    def test_novo_pedido_da_revisao_vale_mais_que_o_nome_base(self):
        self.revisao("01", "| F9 | minor | a | x | y |", veredito="INVÁLIDO")
        self.revisao("01", "| F1 | minor | a | x | y |", nome="review-01-retry.md")
        saida = final.montar(self.run_dir)
        self.assertIn("review-01: APPROVE; 1 achado(s)", saida)
        self.assertNotIn("F9", saida)

    def test_observacoes_do_qa_da_ultima_rodada(self):
        (self.run_dir / "round-01-qa.md").write_text("# QA\n\n## Observations\n- antiga\n")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n\n## Observations\n- teste fora do plano\n- segunda\n")
        saida = final.montar(self.run_dir)
        self.assertIn("observações do QA (round-02-qa.md):", saida)
        self.assertIn("  - teste fora do plano", saida)
        self.assertNotIn("antiga", saida)

    def test_premissas_desmentidas_de_todas_as_rodadas_no_resumo(self):
        (self.run_dir / "round-01-build.md").write_text(
            "# Build\n## Limitations\n- refuted premise: R6 flag impede vidro — sheet flutua no 27.2\n")
        (self.run_dir / "round-01-qa.md").write_text("# QA\n\n## Observations\n- refuted premise: R6 — r01-e11.txt\n")
        (self.run_dir / "round-02-qa.md").write_text(
            "# QA\n\n## Observations\n- refuted premise: <só quando houver; trecho> — <medição>\n")
        saida = final.montar(self.run_dir)
        self.assertIn("- premissas desmentidas:\n  - round-01-build.md: refuted premise: R6 flag impede vidro", saida)
        self.assertIn("  - round-01-qa.md: refuted premise: R6 — r01-e11.txt", saida)
        self.assertNotIn("só quando houver", saida)

    def test_premissas_imprime_so_as_linhas_e_nenhuma_sem_elas(self):
        resultado = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), "--premises"],
                                   capture_output=True, text=True)
        self.assertEqual((resultado.returncode, resultado.stdout), (0, "none\n"))
        (self.run_dir / "round-02-qa-reask.md").write_text("# QA\n## Observations\n- refuted premise: X — Y\n")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n## Observations\n- refuted premise: velha — Z\n")
        resultado = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), "--premises"],
                                   capture_output=True, text=True)
        self.assertEqual(resultado.stdout, "round-02-qa-reask.md: refuted premise: X — Y\n")

    def test_sem_run_md_sai_com_2(self):
        with tempfile.TemporaryDirectory() as vazio:
            resultado = subprocess.run([sys.executable, str(SCRIPT), vazio], capture_output=True, text=True)
        self.assertEqual(resultado.returncode, 2)
        self.assertIn("run.md ilegível", resultado.stderr)


if __name__ == "__main__":
    unittest.main()
