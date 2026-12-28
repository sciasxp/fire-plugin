"""Registro de decisões e diário com hora real e recuperação por chave (`scripts/record.py`)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "skills/fire/scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(TESTS))
import final  # noqa: E402
import record  # noqa: E402
from harness import fire_format as ff  # noqa: E402

SCRIPT = SCRIPTS / "record.py"
RUN = (
    "# Fire PROJ-1\n- ticket: PROJ-1\n- run: 20261123T170633Z\n- phase: awaiting-contract\n"
    "- next action: gate contract\n\n## Notes\n- nota antiga\n\n## Decisions\n"
    '- 2026-01-01T00:00:00Z approval execution: "sim"\n'
)
PILOTO_GATE = ["--decision", "approval", "contract-r1", "Approve.", "--gate", "contract",
               "--journal", "contract", "gate", "Approve", "contrato pronto", "pilot-01.md"]
RESPOSTA_FINAL = ["--decision", "adjustment", "final", "Corrija o título.",
                  "--journal", "final", "end", "Fix", "resposta do humano", "-"]
ABERTURA_FINAL = ["--journal", "final", "stage-start", "-", "gate final", "-"]


class QuedaSimulada(OSError):
    pass


class RegistroTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        (self.run_dir / "run.md").write_text(RUN, encoding="utf-8")
        (self.run_dir / "pilot-01.md").write_text("# Pilot\n- gate: contrato\n", encoding="utf-8")

    def gravar(self, chave: str, args: list[str]) -> dict:
        opcoes = record.argparse.ArgumentParser()
        opcoes.add_argument("--decision", nargs=3)
        opcoes.add_argument("--gate")
        opcoes.add_argument("--journal", nargs=5)
        lido = opcoes.parse_args(args)
        linhas = record.modelo(self.run_dir, lido.decision, lido.gate, lido.journal)
        return record.registrar(self.run_dir, chave, linhas)

    def ler(self, nome: str) -> str:
        return (self.run_dir / nome).read_text(encoding="utf-8")

    def decisoes(self) -> list[ff.Decision]:
        return ff.decisions(final.secao(self.ler("run.md"), "Decisions"))

    def diario(self) -> list[ff.PilotoRow]:
        titulado, malformadas = ff.piloto_malformed(self.ler("pilot.md"))
        self.assertTrue(titulado)
        self.assertEqual(malformadas, [])
        return ff.piloto_rows(self.ler("pilot.md"))

    def cair_no_diario(self, parcial: bool):
        """Grava a decisão e cai no append do diário, com metade da linha escrita ou nenhuma."""
        original = record.anexar

        def anexar(run_dir, anexo):
            if anexo["arquivo"] != "pilot.md":
                return original(run_dir, anexo)
            if parcial:
                with (run_dir / "pilot.md").open("ab") as arquivo:
                    arquivo.write(anexo["texto"].encode()[: len(anexo["texto"]) // 2])
            raise QuedaSimulada("queda simulada")

        return mock.patch.object(record, "anexar", anexar)

    def test_iso_vem_do_relogio_e_preserva_bytes_antigos(self):
        antes_run = (self.run_dir / "run.md").read_bytes()
        inicio = record.agora()
        resultado = self.gravar("pilot-01.md", PILOTO_GATE)
        fim = record.agora()

        self.assertEqual(resultado["resultado"], "gravado")
        self.assertTrue(inicio <= resultado["iso"] <= fim, (inicio, resultado["iso"], fim))
        depois_run = (self.run_dir / "run.md").read_bytes()
        self.assertTrue(depois_run.startswith(antes_run))
        decisao = self.decisoes()[-1]
        self.assertEqual((decisao.at, decisao.kind, decisao.ref, decisao.gate, decisao.autor, decisao.reply),
                         (resultado["iso"], "approval", "contract-r1", "contract", "pilot", "Approve."))
        linha = self.diario()[-1]
        self.assertEqual(linha, ff.PilotoRow(resultado["iso"], "contract", "gate", "Approve",
                                             "contrato pronto", "pilot-01.md"))
        self.assertEqual(list(final.linhas_tabela(self.ler("pilot.md"), 6))[-1][0], resultado["iso"])

        antes_diario = (self.run_dir / "pilot.md").read_bytes()
        self.gravar("build-r01", ["--journal", "build", "stage-start", "-", "rodada 01", "-"])
        self.assertTrue((self.run_dir / "pilot.md").read_bytes().startswith(antes_diario))

    def test_queda_no_diario_recupera_com_iso_original(self):
        for parcial in (False, True):
            with self.subTest(parcial=parcial):
                self.setUp()
                with self.cair_no_diario(parcial), self.assertRaises(QuedaSimulada):
                    self.gravar("pilot-01.md", PILOTO_GATE)
                iso = json.loads(self.ler(".record.json"))["pendente"]["iso"]
                self.assertEqual([d.at for d in self.decisoes() if d.autor], [iso])

                # O Orchestrator muda o cabeçalho entre as chamadas: o prefixo conta a partir de `## Decisions`.
                run = self.ler("run.md").replace("- phase: awaiting-contract", "- phase: paused\n- extra: yes")
                (self.run_dir / "run.md").write_text(run, encoding="utf-8")

                self.assertEqual(record.registrar(self.run_dir), {"resultado": "recuperado", "chave": "pilot-01.md"})
                repetido = self.gravar("pilot-01.md", PILOTO_GATE)
                self.assertEqual(repetido, {"resultado": "já gravado", "chave": "pilot-01.md", "iso": iso})
                self.assertEqual(record.registrar(self.run_dir), {"resultado": "sem pendências"})

                self.assertEqual([d.at for d in self.decisoes() if d.autor], [iso])
                self.assertEqual([(l.iso, l.evento) for l in self.diario()], [(iso, "gate")])

    def test_chave_reusada_com_outro_conteudo_e_recusada(self):
        self.gravar("pilot-01.md", PILOTO_GATE)
        alterado = PILOTO_GATE.copy()
        alterado[3] = "Outra resposta."
        antes = (self.run_dir / "run.md").read_bytes(), (self.run_dir / "pilot.md").read_bytes()
        with self.assertRaisesRegex(ValueError, "já usada com outro conteúdo"):
            self.gravar("pilot-01.md", alterado)
        self.assertEqual(((self.run_dir / "run.md").read_bytes(), (self.run_dir / "pilot.md").read_bytes()), antes)

    def test_ocorrencias_distintas_com_texto_igual(self):
        args = ["--journal", "qa", "stage-start", "-", "rodada 01", "-"]
        primeiro = self.gravar("qa-r01-a", args)
        segundo = self.gravar("qa-r01-b", args)
        self.assertLess(primeiro["iso"], segundo["iso"])
        self.assertEqual([l.iso for l in self.diario()], [primeiro["iso"], segundo["iso"]])

    def test_gate_final_retomado_abre_uma_rodada(self):
        self.gravar("final-1-abertura", ABERTURA_FINAL)
        with self.cair_no_diario(parcial=True), self.assertRaises(QuedaSimulada):
            self.gravar("final-1-resposta", RESPOSTA_FINAL)

        # Retomada: completa o registro, repete as chaves do gate e abre a rodada pelo efeito pendente.
        record.registrar(self.run_dir)
        self.assertEqual(self.gravar("final-1-abertura", ABERTURA_FINAL)["resultado"], "já gravado")
        self.assertEqual(self.gravar("final-1-resposta", RESPOSTA_FINAL)["resultado"], "já gravado")
        abertura = ["--journal", "build", "stage-start", "-", "rodada 03", "-"]
        self.gravar("build-r03", abertura)
        self.assertEqual(self.gravar("build-r03", abertura)["resultado"], "já gravado")

        eventos = [(l.etapa, l.evento) for l in self.diario()]
        self.assertEqual(eventos, [("final", "stage-start"), ("final", "end"), ("build", "stage-start")])
        finais = [d for d in self.decisoes() if d.ref == "final"]
        self.assertEqual([(d.kind, d.autor, d.reply) for d in finais], [("adjustment", "", "Corrija o título.")])
        self.assertEqual(finais[0].at, self.diario()[1].iso)

    def test_recuperacao_legada_sem_pendente_nao_altera_arquivos(self):
        run = RUN + '- 2026-01-01T00:01:00Z approval contract-r1 [contract] (pilot): "Approve."\n'
        (self.run_dir / "run.md").write_text(run, encoding="utf-8")
        self.assertEqual(record.registrar(self.run_dir), {"resultado": "sem pendências"})
        self.assertEqual(self.ler("run.md"), run)
        self.assertFalse((self.run_dir / "pilot.md").exists())

    def test_modelo_recusa_pares_incompletos(self):
        casos = {
            "gate do Pilot sem decisão": ["--journal", "contract", "gate", "Approve", "x", "pilot-01.md"],
            "decisão final sem diário": ["--decision", "adjustment", "final", "x"],
            "fim sem decisão": ["--journal", "final", "end", "Fix", "x", "-"],
            "campo com quebra de linha": ["--journal", "qa", "failure", "-", "a\nb", "-"],
        }
        for nome, args in casos.items():
            with self.subTest(nome), self.assertRaises(ValueError):
                self.gravar("k", args)

    def test_cli_grava_e_retoma(self):
        comando = [sys.executable, str(SCRIPT)]
        gravado = subprocess.run([*comando, "write", str(self.run_dir), "final-1-abertura", *ABERTURA_FINAL],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(gravado.stdout)["resultado"], "gravado")
        retomado = subprocess.run([*comando, "resume", str(self.run_dir)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(retomado.stdout), {"resultado": "sem pendências"})
        erro = subprocess.run([*comando, "write", str(self.run_dir), "k", "--journal", "final", "end", "x", "y", "-"],
                              capture_output=True, text=True)
        self.assertEqual(erro.returncode, 2)
        self.assertIn("registro:", erro.stderr)

    def test_cli_anotar(self):
        comando = [sys.executable, str(SCRIPT), "note", str(self.run_dir), "refinamento: sem sugestão", "--once"]
        primeira = subprocess.run(comando, capture_output=True, text=True)
        segunda = subprocess.run(comando, capture_output=True, text=True)
        self.assertEqual((primeira.returncode, segunda.returncode), (0, 0), primeira.stderr + segunda.stderr)
        self.assertRegex(primeira.stdout.strip(), r"^- \S+Z refinamento: sem sugestão$")
        self.assertEqual(segunda.stdout.strip(), "já registrada")
        notas = (self.run_dir / "run.md").read_text(encoding="utf-8").split("## Notes", 1)[1]
        self.assertEqual(notas.count("refinamento: sem sugestão"), 1)
        ausente = subprocess.run([sys.executable, str(SCRIPT), "note", str(self.run_dir / "nao-existe"), "x"],
                                 capture_output=True, text=True)
        self.assertEqual(ausente.returncode, 2)
        self.assertIn("registro:", ausente.stderr)

    def test_pedido_de_fire_ajuste_grava_a_marca_ajuste(self):
        self.assertIn("adjustment", record.GATES)
        self.gravar("ajuste-01", ["--decision", "adjustment", "contract-r1", "Botão some.", "--gate", "adjustment"])
        self.assertIn(' adjustment contract-r1 [adjustment]: "Botão some."', self.ler("run.md"))
        self.assertEqual(self.decisoes()[-1].gate, "adjustment")

    def test_normalizar_reordena_so_o_gate_no_meio(self):
        meio = ["--decision", "approval", "contract-r1", "--gate", "contract", "Approve."]
        canonica = ["--decision", "approval", "contract-r1", "Approve.", "--gate", "contract"]
        self.assertEqual(record.normalizar(meio), canonica)
        diario = ["--journal", "a", "b", "c", "d", "e"]
        self.assertEqual(record.normalizar(meio + diario), canonica + diario)

    def test_normalizar_deixa_as_outras_formas_como_estao(self):
        for argv in (PILOTO_GATE,
                     ["--decision", "approval", "contract-r1", "--gate", "contract"],
                     ["--decision", "approval", "contract-r1", "--gate", "contract",
                      "--journal", "contract", "gate", "A", "b", "c"],
                     [], ["--gate", "contract"]):
            with self.subTest(argv):
                self.assertEqual(record.normalizar(argv), argv)

    def test_cli_aceita_gate_no_meio_e_grava_igual_a_ordem_canonica(self):
        outro = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (outro / "run.md").write_text(RUN, encoding="utf-8")
        (outro / "pilot-01.md").write_text("# Pilot\n- gate: contrato\n", encoding="utf-8")
        meio = ["--decision", "approval", "contract-r1", "--gate", "contract", "Approve.",
                "--journal", "contract", "gate", "Approve", "contrato pronto", "pilot-01.md"]
        for run_dir, args in ((self.run_dir, meio), (outro, PILOTO_GATE)):
            feito = subprocess.run([sys.executable, str(SCRIPT), "write", str(run_dir), "k", *args],
                                   capture_output=True, text=True)
            self.assertEqual(feito.returncode, 0, feito.stderr)
        campos = lambda run_dir: [(d.kind, d.ref, d.gate, d.reply) for d in ff.decisions(
            final.secao((run_dir / "run.md").read_text(encoding="utf-8"), "Decisions"))]
        self.assertEqual(campos(self.run_dir), campos(outro))
        self.assertIn(("approval", "contract-r1", "contract", "Approve."), campos(self.run_dir))

    def test_cli_decisao_com_dois_valores_continua_erro_de_uso(self):
        feito = subprocess.run([sys.executable, str(SCRIPT), "write", str(self.run_dir), "k",
                                "--decision", "approval", "contract-r1", "--gate", "contract"],
                               capture_output=True, text=True)
        self.assertEqual(feito.returncode, 2)
        self.assertNotEqual(feito.stderr, "")


class AnotarTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        self.run_md = self.run_dir / "run.md"

    def escrever(self, texto):
        self.run_md.write_text(texto, encoding="utf-8")

    def test_nota_entra_no_fim_de_notas_antes_de_decisoes(self):
        self.escrever(
            "# Fire PROJ-1\n\n## Notes\n- 2026-11-24T10:00:00Z roots: x\n\n## Decisions\n"
            '- 2026-11-24T10:01:00Z approval contract-r1 [contract]: "ok"\n'
        )
        linha = record.anotar(self.run_dir, "gate r01: 0")
        self.assertRegex(linha, r"^- \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z gate r01: 0$")
        texto = self.run_md.read_text(encoding="utf-8")
        notas = texto.split("## Notes\n")[1].split("## Decisions")[0]
        self.assertEqual(notas.splitlines()[:2], ["- 2026-11-24T10:00:00Z roots: x", linha])
        self.assertTrue(notas.endswith("\n\n"))
        record.inicio_decisoes(self.run_md.read_bytes())

    def test_sem_notas_cria_a_secao_antes_de_decisoes(self):
        self.escrever("# Fire PROJ-1\n\n## Decisions\n- 2026-11-24T10:01:00Z aprovação x: \"ok\"\n")
        linha = record.anotar(self.run_dir, "setup: 0")
        texto = self.run_md.read_text(encoding="utf-8")
        self.assertIn(f"## Notes\n{linha}\n\n## Decisions", texto)
        record.inicio_decisoes(self.run_md.read_bytes())

    def test_sem_notas_nem_decisoes_acrescenta_no_fim(self):
        self.escrever("# Fire PROJ-1\n- ticket: PROJ-1\n")
        linha = record.anotar(self.run_dir, "setup: 0")
        self.assertEqual(self.run_md.read_text(encoding="utf-8"),
                         f"# Fire PROJ-1\n- ticket: PROJ-1\n\n## Notes\n{linha}\n")

    def test_unica_nao_duplica(self):
        self.escrever("# Fire PROJ-1\n\n## Notes\n\n## Decisions\n")
        self.assertIsNotNone(record.anotar(self.run_dir, "build r01: rounds.py 0", unica=True))
        self.assertIsNone(record.anotar(self.run_dir, "build r01: rounds.py 0", unica=True))
        self.assertEqual(self.run_md.read_text(encoding="utf-8").count("build r01: rounds.py 0"), 1)

    def test_sem_unica_acrescenta_de_novo(self):
        self.escrever("# Fire PROJ-1\n\n## Notes\n\n## Decisions\n")
        primeira = record.anotar(self.run_dir, "gate r01: 1")
        segunda = record.anotar(self.run_dir, "gate r01: 0")
        notas = self.run_md.read_text(encoding="utf-8").split("## Notes\n")[1].split("## Decisions")[0]
        self.assertEqual([l for l in notas.splitlines() if l], [primeira, segunda])

    def test_texto_com_quebra_de_linha_e_recusado(self):
        self.escrever("# Fire PROJ-1\n\n## Notes\n\n## Decisions\n")
        with self.assertRaises(ValueError):
            record.anotar(self.run_dir, "gate r01: 0\n- falsa")


if __name__ == "__main__":
    unittest.main()
