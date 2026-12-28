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

    def write_decision(self, key: str, args: list[str]) -> dict:
        options = record.argparse.ArgumentParser()
        options.add_argument("--decision", nargs=3)
        options.add_argument("--gate")
        options.add_argument("--journal", nargs=5)
        read_text = options.parse_args(args)
        lines = record.template(self.run_dir, read_text.decision, read_text.gate, read_text.journal)
        return record.register(self.run_dir, key, lines)

    def ler(self, name: str) -> str:
        return (self.run_dir / name).read_text(encoding="utf-8")

    def decisions(self) -> list[ff.Decision]:
        return ff.decisions(final.section(self.ler("run.md"), "Decisions"))

    def journal(self) -> list[ff.PilotoRow]:
        titulado, malformadas = ff.piloto_malformed(self.ler("pilot.md"))
        self.assertTrue(titulado)
        self.assertEqual(malformadas, [])
        return ff.piloto_rows(self.ler("pilot.md"))

    def cair_no_diario(self, parcial: bool):
        """Grava a decisão e cai no append do diário, com metade da linha escrita ou nenhuma."""
        original = record.append

        def append(run_dir, attachment):
            if attachment["file"] != "pilot.md":
                return original(run_dir, attachment)
            if parcial:
                with (run_dir / "pilot.md").open("ab") as file:
                    file.write(attachment["text"].encode()[: len(attachment["text"]) // 2])
            raise QuedaSimulada("queda simulada")

        return mock.patch.object(record, "append", append)

    def test_iso_vem_do_relogio_e_preserva_bytes_antigos(self):
        antes_run = (self.run_dir / "run.md").read_bytes()
        start = record.now()
        outcome = self.write_decision("pilot-01.md", PILOTO_GATE)
        end = record.now()

        self.assertEqual(outcome["outcome"], "written")
        self.assertTrue(start <= outcome["iso"] <= end, (start, outcome["iso"], end))
        depois_run = (self.run_dir / "run.md").read_bytes()
        self.assertTrue(depois_run.startswith(antes_run))
        decision = self.decisions()[-1]
        self.assertEqual((decision.at, decision.kind, decision.ref, decision.gate, decision.author, decision.reply),
                         (outcome["iso"], "approval", "contract-r1", "contract", "pilot", "Approve."))
        line = self.journal()[-1]
        self.assertEqual(line, ff.PilotoRow(outcome["iso"], "contract", "gate", "Approve",
                                             "contrato pronto", "pilot-01.md"))
        self.assertEqual(list(final.table_rows(self.ler("pilot.md"), 6))[-1][0], outcome["iso"])

        antes_diario = (self.run_dir / "pilot.md").read_bytes()
        self.write_decision("build-r01", ["--journal", "build", "stage-start", "-", "rodada 01", "-"])
        self.assertTrue((self.run_dir / "pilot.md").read_bytes().startswith(antes_diario))

    def test_queda_no_diario_recupera_com_iso_original(self):
        for parcial in (False, True):
            with self.subTest(parcial=parcial):
                self.setUp()
                with self.cair_no_diario(parcial), self.assertRaises(QuedaSimulada):
                    self.write_decision("pilot-01.md", PILOTO_GATE)
                iso = json.loads(self.ler(".record.json"))["pending"]["iso"]
                self.assertEqual([d.at for d in self.decisions() if d.author], [iso])

                # O Orchestrator muda o cabeçalho entre as chamadas: o prefixo conta a partir de `## Decisions`.
                run = self.ler("run.md").replace("- phase: awaiting-contract", "- phase: paused\n- extra: yes")
                (self.run_dir / "run.md").write_text(run, encoding="utf-8")

                self.assertEqual(record.register(self.run_dir), {"outcome": "recovered", "key": "pilot-01.md"})
                repeated = self.write_decision("pilot-01.md", PILOTO_GATE)
                self.assertEqual(repeated, {"outcome": "already written", "key": "pilot-01.md", "iso": iso})
                self.assertEqual(record.register(self.run_dir), {"outcome": "nothing pending"})

                self.assertEqual([d.at for d in self.decisions() if d.author], [iso])
                self.assertEqual([(l.iso, l.event) for l in self.journal()], [(iso, "gate")])

    def test_chave_reusada_com_outro_conteudo_e_recusada(self):
        self.write_decision("pilot-01.md", PILOTO_GATE)
        alterado = PILOTO_GATE.copy()
        alterado[3] = "Outra resposta."
        before = (self.run_dir / "run.md").read_bytes(), (self.run_dir / "pilot.md").read_bytes()
        with self.assertRaisesRegex(ValueError, "already used with other content"):
            self.write_decision("pilot-01.md", alterado)
        self.assertEqual(((self.run_dir / "run.md").read_bytes(), (self.run_dir / "pilot.md").read_bytes()), before)

    def test_ocorrencias_distintas_com_texto_igual(self):
        args = ["--journal", "qa", "stage-start", "-", "rodada 01", "-"]
        primeiro = self.write_decision("qa-r01-a", args)
        segundo = self.write_decision("qa-r01-b", args)
        self.assertLess(primeiro["iso"], segundo["iso"])
        self.assertEqual([l.iso for l in self.journal()], [primeiro["iso"], segundo["iso"]])

    def test_gate_final_retomado_abre_uma_rodada(self):
        self.write_decision("final-1-abertura", ABERTURA_FINAL)
        with self.cair_no_diario(parcial=True), self.assertRaises(QuedaSimulada):
            self.write_decision("final-1-resposta", RESPOSTA_FINAL)

        # Retomada: completa o registro, repete as chaves do gate e abre a rodada pelo efeito pendente.
        record.register(self.run_dir)
        self.assertEqual(self.write_decision("final-1-abertura", ABERTURA_FINAL)["outcome"], "already written")
        self.assertEqual(self.write_decision("final-1-resposta", RESPOSTA_FINAL)["outcome"], "already written")
        abertura = ["--journal", "build", "stage-start", "-", "rodada 03", "-"]
        self.write_decision("build-r03", abertura)
        self.assertEqual(self.write_decision("build-r03", abertura)["outcome"], "already written")

        eventos = [(l.stage, l.event) for l in self.journal()]
        self.assertEqual(eventos, [("final", "stage-start"), ("final", "end"), ("build", "stage-start")])
        finais = [d for d in self.decisions() if d.ref == "final"]
        self.assertEqual([(d.kind, d.author, d.reply) for d in finais], [("adjustment", "", "Corrija o título.")])
        self.assertEqual(finais[0].at, self.journal()[1].iso)

    def test_recuperacao_legada_sem_pendente_nao_altera_arquivos(self):
        run = RUN + '- 2026-01-01T00:01:00Z approval contract-r1 [contract] (pilot): "Approve."\n'
        (self.run_dir / "run.md").write_text(run, encoding="utf-8")
        self.assertEqual(record.register(self.run_dir), {"outcome": "nothing pending"})
        self.assertEqual(self.ler("run.md"), run)
        self.assertFalse((self.run_dir / "pilot.md").exists())

    def test_modelo_recusa_pares_incompletos(self):
        casos = {
            "gate do Pilot sem decisão": ["--journal", "contract", "gate", "Approve", "x", "pilot-01.md"],
            "decisão final sem diário": ["--decision", "adjustment", "final", "x"],
            "fim sem decisão": ["--journal", "final", "end", "Fix", "x", "-"],
            "campo com quebra de linha": ["--journal", "qa", "failure", "-", "a\nb", "-"],
        }
        for name, args in casos.items():
            with self.subTest(name), self.assertRaises(ValueError):
                self.write_decision("k", args)

    def test_cli_grava_e_retoma(self):
        command = [sys.executable, str(SCRIPT)]
        gravado = subprocess.run([*command, "write", str(self.run_dir), "final-1-abertura", *ABERTURA_FINAL],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(gravado.stdout)["outcome"], "written")
        retomado = subprocess.run([*command, "resume", str(self.run_dir)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(retomado.stdout), {"outcome": "nothing pending"})
        error = subprocess.run([*command, "write", str(self.run_dir), "k", "--journal", "final", "end", "x", "y", "-"],
                              capture_output=True, text=True)
        self.assertEqual(error.returncode, 2)
        self.assertIn("record:", error.stderr)

    def test_cli_anotar(self):
        command = [sys.executable, str(SCRIPT), "note", str(self.run_dir), "refinamento: sem sugestão", "--once"]
        first = subprocess.run(command, capture_output=True, text=True)
        segunda = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual((first.returncode, segunda.returncode), (0, 0), first.stderr + segunda.stderr)
        self.assertRegex(first.stdout.strip(), r"^- \S+Z refinamento: sem sugestão$")
        self.assertEqual(segunda.stdout.strip(), "already recorded")
        notes = (self.run_dir / "run.md").read_text(encoding="utf-8").split("## Notes", 1)[1]
        self.assertEqual(notes.count("refinamento: sem sugestão"), 1)
        ausente = subprocess.run([sys.executable, str(SCRIPT), "note", str(self.run_dir / "nao-existe"), "x"],
                                 capture_output=True, text=True)
        self.assertEqual(ausente.returncode, 2)
        self.assertIn("record:", ausente.stderr)

    def test_pedido_de_fire_ajuste_grava_a_marca_ajuste(self):
        self.assertIn("adjustment", record.GATES)
        self.write_decision("ajuste-01", ["--decision", "adjustment", "contract-r1", "Botão some.", "--gate", "adjustment"])
        self.assertIn(' adjustment contract-r1 [adjustment]: "Botão some."', self.ler("run.md"))
        self.assertEqual(self.decisions()[-1].gate, "adjustment")

    def test_normalizar_reordena_so_o_gate_no_meio(self):
        meio = ["--decision", "approval", "contract-r1", "--gate", "contract", "Approve."]
        canonica = ["--decision", "approval", "contract-r1", "Approve.", "--gate", "contract"]
        self.assertEqual(record.normalize(meio), canonica)
        journal = ["--journal", "a", "b", "c", "d", "e"]
        self.assertEqual(record.normalize(meio + journal), canonica + journal)

    def test_normalizar_deixa_as_outras_formas_como_estao(self):
        for argv in (PILOTO_GATE,
                     ["--decision", "approval", "contract-r1", "--gate", "contract"],
                     ["--decision", "approval", "contract-r1", "--gate", "contract",
                      "--journal", "contract", "gate", "A", "b", "c"],
                     [], ["--gate", "contract"]):
            with self.subTest(argv):
                self.assertEqual(record.normalize(argv), argv)

    def test_cli_aceita_gate_no_meio_e_grava_igual_a_ordem_canonica(self):
        other = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (other / "run.md").write_text(RUN, encoding="utf-8")
        (other / "pilot-01.md").write_text("# Pilot\n- gate: contrato\n", encoding="utf-8")
        meio = ["--decision", "approval", "contract-r1", "--gate", "contract", "Approve.",
                "--journal", "contract", "gate", "Approve", "contrato pronto", "pilot-01.md"]
        for run_dir, args in ((self.run_dir, meio), (other, PILOTO_GATE)):
            result = subprocess.run([sys.executable, str(SCRIPT), "write", str(run_dir), "k", *args],
                                   capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        fields = lambda run_dir: [(d.kind, d.ref, d.gate, d.reply) for d in ff.decisions(
            final.section((run_dir / "run.md").read_text(encoding="utf-8"), "Decisions"))]
        self.assertEqual(fields(self.run_dir), fields(other))
        self.assertIn(("approval", "contract-r1", "contract", "Approve."), fields(self.run_dir))

    def test_cli_decisao_com_dois_valores_continua_erro_de_uso(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "write", str(self.run_dir), "k",
                                "--decision", "approval", "contract-r1", "--gate", "contract"],
                               capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertNotEqual(result.stderr, "")


class AnotarTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        self.run_md = self.run_dir / "run.md"

    def escrever(self, text):
        self.run_md.write_text(text, encoding="utf-8")

    def test_nota_entra_no_fim_de_notas_antes_de_decisoes(self):
        self.escrever(
            "# Fire PROJ-1\n\n## Notes\n- 2026-11-24T10:00:00Z roots: x\n\n## Decisions\n"
            '- 2026-11-24T10:01:00Z approval contract-r1 [contract]: "ok"\n'
        )
        line = record.add_note(self.run_dir, "gate r01: 0")
        self.assertRegex(line, r"^- \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z gate r01: 0$")
        text = self.run_md.read_text(encoding="utf-8")
        notes = text.split("## Notes\n")[1].split("## Decisions")[0]
        self.assertEqual(notes.splitlines()[:2], ["- 2026-11-24T10:00:00Z roots: x", line])
        self.assertTrue(notes.endswith("\n\n"))
        record.decisions_start(self.run_md.read_bytes())

    def test_sem_notas_cria_a_secao_antes_de_decisoes(self):
        self.escrever("# Fire PROJ-1\n\n## Decisions\n- 2026-11-24T10:01:00Z aprovação x: \"ok\"\n")
        line = record.add_note(self.run_dir, "setup: 0")
        text = self.run_md.read_text(encoding="utf-8")
        self.assertIn(f"## Notes\n{line}\n\n## Decisions", text)
        record.decisions_start(self.run_md.read_bytes())

    def test_sem_notas_nem_decisoes_acrescenta_no_fim(self):
        self.escrever("# Fire PROJ-1\n- ticket: PROJ-1\n")
        line = record.add_note(self.run_dir, "setup: 0")
        self.assertEqual(self.run_md.read_text(encoding="utf-8"),
                         f"# Fire PROJ-1\n- ticket: PROJ-1\n\n## Notes\n{line}\n")

    def test_unica_nao_duplica(self):
        self.escrever("# Fire PROJ-1\n\n## Notes\n\n## Decisions\n")
        self.assertIsNotNone(record.add_note(self.run_dir, "build r01: rounds.py 0", once=True))
        self.assertIsNone(record.add_note(self.run_dir, "build r01: rounds.py 0", once=True))
        self.assertEqual(self.run_md.read_text(encoding="utf-8").count("build r01: rounds.py 0"), 1)

    def test_sem_unica_acrescenta_de_novo(self):
        self.escrever("# Fire PROJ-1\n\n## Notes\n\n## Decisions\n")
        first = record.add_note(self.run_dir, "gate r01: 1")
        segunda = record.add_note(self.run_dir, "gate r01: 0")
        notes = self.run_md.read_text(encoding="utf-8").split("## Notes\n")[1].split("## Decisions")[0]
        self.assertEqual([l for l in notes.splitlines() if l], [first, segunda])

    def test_texto_com_quebra_de_linha_e_recusado(self):
        self.escrever("# Fire PROJ-1\n\n## Notes\n\n## Decisions\n")
        with self.assertRaises(ValueError):
            record.add_note(self.run_dir, "gate r01: 0\n- falsa")


if __name__ == "__main__":
    unittest.main()
