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
REVISAO = """# Revisão {n}
- execução: X
- revisão: {n}
- commit: abc
- veredito: {veredito}

| Id | Severidade | Local | Achado | Sugestão |
|---|---|---|---|---|
{linhas}

## Observações
- x
"""


class FinalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        (self.run_dir / "run.md").write_text(
            "# Fire PROJ-1\n- contrato: contract-r2.md\n- branch: feat/PROJ-1-x\n- worktree: /w\n"
            "- último commit validado: deadbeef\n\n## Notas\n")
        for nome in ("contract-r1.md", "contract-r2.md", "round-01-build.md", "round-02-build.md"):
            (self.run_dir / nome).write_text("x")

    def test_arquivo_fora_de_utf8_sai_2(self):
        (self.run_dir / "run.md").write_bytes(b"# Fire PROJ-1\n- contrato: contract-r2.md \xe9\n\n## Notas\n")
        erro = io.StringIO()
        with contextlib.redirect_stderr(erro), contextlib.redirect_stdout(io.StringIO()):
            codigo = final.main([str(self.run_dir)])
        self.assertEqual(codigo, 2)
        self.assertIn("ilegível", erro.getvalue())

    def revisao(self, n: str, linhas: str, veredito: str = "APROVA", nome: str | None = None):
        (self.run_dir / (nome or f"review-{n}.md")).write_text(REVISAO.format(n=n, veredito=veredito, linhas=linhas))

    def piloto(self, nome: str, gate: str, linhas: str):
        (self.run_dir / nome).write_text(
            f"# Piloto\n- execução: X\n- gate: {gate}\n- opção: Corrigir uma seleção\n\n## Achados\n"
            f"| Id | Severidade | Ação | Motivo |\n|---|---|---|---|\n{linhas}\n")

    def diario(self, linhas: str):
        (self.run_dir / "piloto.md").write_text(linhas)

    def test_resume_contratos_rodadas_e_ultimo_commit(self):
        saida = final.montar(self.run_dir)
        self.assertIn("revisões de contrato: 2 (contract-r1.md, contract-r2.md); vigente contract-r2.md", saida)
        self.assertIn("rodadas: 2", saida)
        self.assertIn("último commit validado: deadbeef", saida)
        self.assertIn("branch: feat/PROJ-1-x", saida)

    def test_acoes_do_piloto_e_menor_sem_piloto_adiado(self):
        self.revisao("01", "| F1 | menor | a.swift:1 | x | y |")
        self.piloto("piloto-02.md", "review-01", "| F1 | menor | corrigir | motivo |")
        self.revisao("02", "| F1 | menor | b.swift:2 | x | y |")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: F1 de review-01 (menor): corrigir (motivo)", saida)
        self.assertIn("`menor` adiados: F1 de review-02 (menor): sem Piloto (teto)", saida)
        self.assertIn("`menor` pendentes: nenhum", saida)

    def test_pendente_documental_vai_para_adiados_e_historico_para_pendentes(self):
        self.revisao("01", "| F1 | menor | a | x | y |\n| F2 | menor | b | x | y |")
        self.piloto("piloto-01.md", "review-01",
                    "| F1 | menor | pendente | documental |\n| F2 | menor | pendente | reescreve histórico |")
        self.diario("| 2026-11-23T18:59:14Z | final | inicio-etapa | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`menor` adiados: F1 de review-01 (menor): pendente (documental)", saida)
        self.assertIn("pendentes de histórico: F2 de review-01 (menor): pendente (reescreve histórico)", saida)
        self.assertIn("recomendada: Enviar para review", saida)

    def test_pendente_do_teto_do_contrato_sobrevive_a_ajuste_final_sem_novo_contrato(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisões\n'
                       '- 2026-11-23T17:53:50Z aprovação contract-r2 [contrato] (piloto): "Aprovar"\n'
                       '- 2026-11-23T19:00:35Z ajuste final: "Corrigir os testes"\n')
        self.piloto("piloto-05.md", "contrato",
                    "| **A1** | `menor` | pendente | teto |\n| A2 | menor | recusar | fora |")
        self.piloto("piloto-06.md", "contrato", "| A3 | menor | pendente | teto |")
        self.diario("| 2026-11-23T17:53:50Z | contrato | gate | Aprovar | teto | piloto-05.md |\n"
                    "| 2026-11-23T20:15:01Z | final | inicio-etapa | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`menor` pendentes: A1 de contract-r2 (menor): pendente (teto)", saida)
        self.assertNotIn("A2 de", saida)
        self.assertNotIn("A3 de", saida)
        self.assertIn("recomendada: Corrigir", saida)

    def test_pendente_do_teto_com_explicacao_no_formato_do_piloto(self):
        # PROJ-202/20261128T123450Z, piloto-14.md (aprova o contract-r11 no teto): o motivo vem como
        # `teto: <explicação>`; a 4ª abertura do gate
        # `final` saiu com "`menor` pendentes: nenhum" e "recomendada: Enviar para review".
        c1 = ("teto: busca de Pendências com lista em branco depois de rolar até o fim no vidro do iOS 27.2 (E13, R8); "
              "lista, busca e LazyVStack não mudam no diff, vai ao gate final como menor adiado")
        c2 = ("teto: redação de Dynamic Type em `## Fora de escopo` contra o invariante de Acessibilidade do AGENTS.md; "
              "só redação, vai ao gate final como menor adiado")
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("contract-r2.md", "contract-r11.md") + '\n## Decisões\n'
                       '- 2026-11-29T00:13:10Z aprovação contract-r11 [contrato] (piloto): "Aprovar"\n')
        (self.run_dir / "contract-r11.md").write_text("x")
        self.piloto("piloto-14.md", "contrato", f"| C1 | menor | pendente | {c1} |\n| C2 | menor | pendente | {c2} |")
        self.diario("| 2026-11-29T00:13:10Z | contrato | gate | Aprovar | teto | piloto-14.md |\n"
                    "| 2026-11-29T03:24:00Z | final | inicio-etapa | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn(f"`menor` pendentes: C1 de contract-r11 (menor): pendente ({c1}); "
                      f"C2 de contract-r11 (menor): pendente ({c2})", saida)
        self.assertIn("recomendada: Corrigir", saida)

    def test_pendente_do_teto_aceita_explicacao_entre_parenteses_e_so_o_prefixo_inteiro(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisões\n'
                       '- 2026-11-23T17:53:50Z aprovação contract-r2 [contrato] (piloto): "Aprovar"\n')
        self.piloto("piloto-05.md", "contrato", "| A1 | menor | pendente | teto (3ª revisão) |\n"
                                                "| A2 | menor | pendente | tetos baixos |")
        self.diario("| 2026-11-23T17:53:50Z | contrato | gate | Aprovar | teto | piloto-05.md |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`menor` pendentes: A1 de contract-r2 (menor): pendente (teto (3ª revisão))\n", saida)

    def test_pendente_documental_do_contrato_vai_para_adiados_e_nao_para_pendentes(self):
        # R4 (PROJ-202): o `menor` de ontologia do gate `contrato` é `pendente` com o motivo `documental`
        # e, como no `review-NN`, vai ao gate `final` como `menor` adiado, sem tirar a recomendação de Enviar para review.
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisões\n'
                       '- 2026-11-29T10:00:00Z aprovação contract-r2 [contrato] (piloto): "Aprovar"\n')
        self.piloto("piloto-03.md", "contrato", "| C1 | menor | pendente | documental: regra sem linha em ## Ontologia |")
        self.diario("| 2026-11-29T10:00:00Z | contrato | gate | Aprovar | 1 menor documental | piloto-03.md |\n"
                    "| 2026-11-29T11:00:00Z | final | inicio-etapa | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`menor` adiados: C1 de contract-r2 (menor): pendente (documental: regra sem linha em ## Ontologia)",
                      saida)
        self.assertIn("`menor` pendentes: nenhum", saida)
        self.assertIn("recomendada: Enviar para review", saida)

    def test_contrato_aprovado_no_teto_separa_o_teto_pendente_do_documental_adiado(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisões\n'
                       '- 2026-11-29T10:00:00Z aprovação contract-r2 [contrato] (piloto): "Aprovar"\n')
        self.piloto("piloto-03.md", "contrato",
                    "| C1 | menor | pendente | teto: mecanismo de altura não dito |\n"
                    "| C2 | menor | pendente | documental: regra sem linha em ## Ontologia |\n"
                    "| C3 | menor | recusar | fora |")
        self.diario("| 2026-11-29T10:00:00Z | contrato | gate | Aprovar | teto | piloto-03.md |\n"
                    "| 2026-11-29T11:00:00Z | final | inicio-etapa | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`menor` pendentes: C1 de contract-r2 (menor): pendente (teto: mecanismo de altura não dito)\n",
                      saida)
        self.assertIn("`menor` adiados: C2 de contract-r2 (menor): pendente (documental: regra sem linha em ## Ontologia)\n",
                      saida)
        self.assertNotIn("C3 de", saida)
        self.assertIn("recomendada: Corrigir", saida)

    def test_pendente_documental_e_historico_com_explicacao(self):
        self.revisao("01", "| F1 | menor | a | x | y |\n| F2 | menor | b | x | y |")
        self.piloto("piloto-01.md", "review-01",
                    "| F1 | menor | pendente | documental: nome do teste |\n"
                    "| F2 | menor | pendente | reescreve histórico (corpo do commit documental) |")
        self.diario("| 2026-11-23T18:59:14Z | final | inicio-etapa | - | pronto | - |\n")
        saida = final.montar(self.run_dir)
        self.assertIn("`menor` adiados: F1 de review-01 (menor): pendente (documental: nome do teste)\n", saida)
        self.assertIn("pendentes de histórico: F2 de review-01 (menor): pendente (reescreve histórico (corpo do "
                      "commit documental))", saida)
        self.assertIn("recomendada: Enviar para review", saida)

    def test_revisoes_de_contrato_em_ordem_numerica(self):
        for nome in ("contract-r10.md", "contract-r11.md"):
            (self.run_dir / nome).write_text("x")
        self.assertIn("revisões de contrato: 4 (contract-r1.md, contract-r2.md, contract-r10.md, contract-r11.md)",
                      final.montar(self.run_dir))

    def test_revisao_sem_piloto_so_e_adiada_quando_diario_registra(self):
        self.revisao("03", "| F1 | menor | a.swift:1 | x | y |")
        for decisao, grupo, recomendada in (
            ("-", "pendentes", "Corrigir"),
            ("menor adiado", "adiados", "Enviar para review"),
        ):
            with self.subTest(decisao=decisao):
                self.diario(f"| 2026-11-23T18:59:14Z | final | inicio-etapa | {decisao} | pronto | - |\n")
                saida = final.montar(self.run_dir)
                self.assertIn(f"`menor` {grupo}: F1 de review-03 (menor): sem Piloto (teto)", saida)
                self.assertIn(f"recomendada: {recomendada}", saida)

    def test_recomendacao_de_falha_depende_do_motivo_do_gate_aberto(self):
        falha = "| 2026-11-23T17:25:47Z | final | falha | - | teto com bloqueante | contract-r2-critica.md |\n"
        self.diario(falha)
        self.assertIn("resultado: falha (teto com bloqueante)", final.montar(self.run_dir))
        self.assertIn("recomendada: nenhuma", final.montar(self.run_dir))
        resposta = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.run_dir), "--recomendada-na-falha", "Rever o contrato"],
            check=True, capture_output=True, text=True,
        )
        self.assertIn("recomendada: Rever o contrato", resposta.stdout)
        self.diario(falha + "| 2026-11-23T17:28:17Z | final | fim | Rever o contrato | resposta | - |\n")
        self.assertIn("recomendada: nenhuma", final.montar(self.run_dir, "Rever o contrato"))

    def test_achado_ausente_na_revisao_seguinte_vira_corrigido(self):
        # PROJ-306/20261119T134013Z: pendente documental e teto corrigidos por `ajuste final`.
        self.revisao("01", "| F1 | menor | t.swift:659 | x | y |\n| F2 | menor | r.swift:9 | x | y |")
        self.piloto("piloto-01.md", "review-01", "| F1 | menor | pendente | documental |\n| F2 | menor | recusar | fora |")
        self.revisao("02", "| F1 | menor | v.swift:3 | x | y |")
        self.revisao("03", "| F1 | menor | v.swift:3 | x | y |")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: F1 de review-01 (menor): pendente (documental); ausente em review-02", saida)
        self.assertIn("achados recusados: F2 de review-01 (menor): recusar (fora)", saida)
        # O achado que a revisão seguinte repete (mesmo Id e Local) aparece uma vez, pela aparição mais recente.
        self.assertIn("`menor` adiados: F1 de review-03 (menor): sem Piloto (teto)", saida)
        self.assertNotIn("F1 de review-02", saida)

    def test_revisao_de_correcao_so_prova_o_achado_corrigido(self):
        # A revisão de correção julga só os achados selecionados: a ausência de um não selecionado não prova nada.
        self.revisao("01", "| F1 | menor | a.swift:1 | x | y |\n| F2 | menor | b.swift:2 | x | y |")
        self.piloto("piloto-01.md", "review-01", "| F1 | menor | corrigir | m |\n| F2 | menor | pendente | documental |")
        self.revisao("02", "")
        escopo = (self.run_dir / "review-02.md").read_text().replace("- commit: abc\n", "- commit: abc\n- escopo: correção review-01\n")
        (self.run_dir / "review-02.md").write_text(escopo)
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: F1 de review-01 (menor): corrigir (m); ausente em review-02", saida)
        self.assertIn("`menor` adiados: F2 de review-01 (menor): pendente (documental)", saida)
        self.assertNotIn("F2 de review-01 (menor): pendente (documental); ausente", saida)

    def escopo(self, numero, base):
        arquivo = self.run_dir / f"review-{numero}.md"
        arquivo.write_text(arquivo.read_text().replace("- commit: abc\n", f"- commit: abc\n- escopo: correção review-{base}\n"))

    def test_revisao_completa_depois_da_de_correcao_prova_o_achado_nao_selecionado(self):
        # review-01, review-02 de correção, review-03 completa que não repete F2: F2 foi corrigido (regressão PROJ-306).
        self.revisao("01", "| F1 | menor | a.swift:1 | x | y |\n| F2 | menor | b.swift:2 | x | y |")
        self.piloto("piloto-01.md", "review-01", "| F1 | menor | corrigir | m |\n| F2 | menor | pendente | documental |")
        self.revisao("02", "")
        self.escopo("02", "01")
        self.revisao("03", "")
        saida = final.montar(self.run_dir)
        self.assertIn("F1 de review-01 (menor): corrigir (m); ausente em review-02", saida)
        self.assertIn("F2 de review-01 (menor): pendente (documental); ausente em review-03", saida)
        self.assertIn("`menor` adiados: nenhum", saida)

    def test_achado_corrigir_repetido_na_revisao_de_correcao_nao_conta_como_corrigido(self):
        self.revisao("01", "| F1 | menor | a.swift:1 | x | y |")
        self.piloto("piloto-01.md", "review-01", "| F1 | menor | corrigir | m |")
        self.revisao("02", "| F1 | menor | a.swift:1 | x | y |")
        self.escopo("02", "01")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: nenhum", saida)
        self.assertNotIn("F1 de review-01", saida)
        self.assertIn("`menor` adiados: F1 de review-02 (menor): sem Piloto (teto)", saida)

    def test_correcoes_encadeadas_provam_o_achado_pela_ultima_aparicao(self):
        # review-02 de correção repete F1; nova correção; review-03 de correção de 02 não o repete: F1 foi corrigido.
        self.revisao("01", "| F1 | bloqueante | a.swift:1 | x | y |")
        self.piloto("piloto-01.md", "review-01", "| F1 | bloqueante | corrigir | m |")
        self.revisao("02", "| F1 | bloqueante | a.swift:1 | x | y |")
        self.escopo("02", "01")
        self.piloto("piloto-02.md", "review-02", "| F1 | bloqueante | corrigir | m |")
        self.revisao("03", "")
        self.escopo("03", "02")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: F1 de review-02 (bloqueante): corrigir (m); ausente em review-03", saida)
        self.assertNotIn("F1 de review-01", saida)
        self.assertIn("`menor` pendentes: nenhum", saida)

    def test_corrigir_repetido_pela_revisao_completa_nao_conta_como_corrigido(self):
        self.revisao("01", "| F1 | menor | a.swift:1 | x | y |")
        self.piloto("piloto-01.md", "review-01", "| F1 | menor | corrigir | m |")
        self.revisao("02", "| F1 | menor | a.swift:1 | x | y |")
        saida = final.montar(self.run_dir)
        self.assertIn("achados corrigidos: nenhum", saida)

    def test_novo_pedido_da_revisao_vale_mais_que_o_nome_base(self):
        self.revisao("01", "| F9 | menor | a | x | y |", veredito="INVÁLIDO")
        self.revisao("01", "| F1 | menor | a | x | y |", nome="review-01-retry.md")
        saida = final.montar(self.run_dir)
        self.assertIn("review-01: APROVA; 1 achado(s)", saida)
        self.assertNotIn("F9", saida)

    def test_observacoes_do_qa_da_ultima_rodada(self):
        (self.run_dir / "round-01-qa.md").write_text("# QA\n\n## Observações\n- antiga\n")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n\n## Observações\n- teste fora do plano\n- segunda\n")
        saida = final.montar(self.run_dir)
        self.assertIn("observações do QA (round-02-qa.md):", saida)
        self.assertIn("  - teste fora do plano", saida)
        self.assertNotIn("antiga", saida)

    def test_premissas_desmentidas_de_todas_as_rodadas_no_resumo(self):
        (self.run_dir / "round-01-build.md").write_text(
            "# Build\n## Limitações\n- premissa desmentida: R6 flag impede vidro — sheet flutua no 27.2\n")
        (self.run_dir / "round-01-qa.md").write_text("# QA\n\n## Observações\n- premissa desmentida: R6 — r01-e11.txt\n")
        (self.run_dir / "round-02-qa.md").write_text(
            "# QA\n\n## Observações\n- premissa desmentida: <só quando houver; trecho> — <medição>\n")
        saida = final.montar(self.run_dir)
        self.assertIn("- premissas desmentidas:\n  - round-01-build.md: premissa desmentida: R6 flag impede vidro", saida)
        self.assertIn("  - round-01-qa.md: premissa desmentida: R6 — r01-e11.txt", saida)
        self.assertNotIn("só quando houver", saida)

    def test_premissas_imprime_so_as_linhas_e_nenhuma_sem_elas(self):
        resultado = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), "--premissas"],
                                   capture_output=True, text=True)
        self.assertEqual((resultado.returncode, resultado.stdout), (0, "nenhuma\n"))
        (self.run_dir / "round-02-qa-reask.md").write_text("# QA\n## Observações\n- premissa desmentida: X — Y\n")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n## Observações\n- premissa desmentida: velha — Z\n")
        resultado = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), "--premissas"],
                                   capture_output=True, text=True)
        self.assertEqual(resultado.stdout, "round-02-qa-reask.md: premissa desmentida: X — Y\n")

    def test_sem_run_md_sai_com_2(self):
        with tempfile.TemporaryDirectory() as vazio:
            resultado = subprocess.run([sys.executable, str(SCRIPT), vazio], capture_output=True, text=True)
        self.assertEqual(resultado.returncode, 2)
        self.assertIn("run.md ilegível", resultado.stderr)


if __name__ == "__main__":
    unittest.main()
