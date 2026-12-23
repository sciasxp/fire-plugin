"""Registro de decisões e diário com hora real e recuperação por chave (`scripts/registro.py`)."""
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
import registro  # noqa: E402
from harness import fire_format as ff  # noqa: E402

SCRIPT = SCRIPTS / "registro.py"
RUN = (
    "# Fire PROJ-1\n- ticket: PROJ-1\n- execução: 20261123T170633Z\n- fase: aguardando-contrato\n"
    "- próxima ação: gate contrato\n\n## Notas\n- nota antiga\n\n## Decisões\n"
    '- 2026-01-01T00:00:00Z aprovação execucao: "sim"\n'
)
PILOTO_GATE = ["--decisao", "aprovação", "contract-r1", "Aprovar.", "--gate", "contrato",
               "--diario", "contrato", "gate", "Aprovar", "contrato pronto", "piloto-01.md"]
RESPOSTA_FINAL = ["--decisao", "ajuste", "final", "Corrija o título.",
                  "--diario", "final", "fim", "Corrigir", "resposta do humano", "-"]
ABERTURA_FINAL = ["--diario", "final", "inicio-etapa", "-", "gate final", "-"]


class QuedaSimulada(OSError):
    pass


class RegistroTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        (self.run_dir / "run.md").write_text(RUN, encoding="utf-8")
        (self.run_dir / "piloto-01.md").write_text("# Piloto\n- gate: contrato\n", encoding="utf-8")

    def gravar(self, chave: str, args: list[str]) -> dict:
        opcoes = registro.argparse.ArgumentParser()
        opcoes.add_argument("--decisao", nargs=3)
        opcoes.add_argument("--gate")
        opcoes.add_argument("--diario", nargs=5)
        lido = opcoes.parse_args(args)
        linhas = registro.modelo(self.run_dir, lido.decisao, lido.gate, lido.diario)
        return registro.registrar(self.run_dir, chave, linhas)

    def ler(self, nome: str) -> str:
        return (self.run_dir / nome).read_text(encoding="utf-8")

    def decisoes(self) -> list[ff.Decision]:
        return ff.decisions(final.secao(self.ler("run.md"), "Decisões"))

    def diario(self) -> list[ff.PilotoRow]:
        titulado, malformadas = ff.piloto_malformed(self.ler("piloto.md"))
        self.assertTrue(titulado)
        self.assertEqual(malformadas, [])
        return ff.piloto_rows(self.ler("piloto.md"))

    def cair_no_diario(self, parcial: bool):
        """Grava a decisão e cai no append do diário, com metade da linha escrita ou nenhuma."""
        original = registro.anexar

        def anexar(run_dir, anexo):
            if anexo["arquivo"] != "piloto.md":
                return original(run_dir, anexo)
            if parcial:
                with (run_dir / "piloto.md").open("ab") as arquivo:
                    arquivo.write(anexo["texto"].encode()[: len(anexo["texto"]) // 2])
            raise QuedaSimulada("queda simulada")

        return mock.patch.object(registro, "anexar", anexar)

    def test_iso_vem_do_relogio_e_preserva_bytes_antigos(self):
        antes_run = (self.run_dir / "run.md").read_bytes()
        inicio = registro.agora()
        resultado = self.gravar("piloto-01.md", PILOTO_GATE)
        fim = registro.agora()

        self.assertEqual(resultado["resultado"], "gravado")
        self.assertTrue(inicio <= resultado["iso"] <= fim, (inicio, resultado["iso"], fim))
        depois_run = (self.run_dir / "run.md").read_bytes()
        self.assertTrue(depois_run.startswith(antes_run))
        decisao = self.decisoes()[-1]
        self.assertEqual((decisao.at, decisao.kind, decisao.ref, decisao.gate, decisao.autor, decisao.reply),
                         (resultado["iso"], "aprovação", "contract-r1", "contrato", "piloto", "Aprovar."))
        linha = self.diario()[-1]
        self.assertEqual(linha, ff.PilotoRow(resultado["iso"], "contrato", "gate", "Aprovar",
                                             "contrato pronto", "piloto-01.md"))
        self.assertEqual(list(final.linhas_tabela(self.ler("piloto.md"), 6))[-1][0], resultado["iso"])

        antes_diario = (self.run_dir / "piloto.md").read_bytes()
        self.gravar("build-r01", ["--diario", "build", "inicio-etapa", "-", "rodada 01", "-"])
        self.assertTrue((self.run_dir / "piloto.md").read_bytes().startswith(antes_diario))

    def test_queda_no_diario_recupera_com_iso_original(self):
        for parcial in (False, True):
            with self.subTest(parcial=parcial):
                self.setUp()
                with self.cair_no_diario(parcial), self.assertRaises(QuedaSimulada):
                    self.gravar("piloto-01.md", PILOTO_GATE)
                iso = json.loads(self.ler(".registro.json"))["pendente"]["iso"]
                self.assertEqual([d.at for d in self.decisoes() if d.autor], [iso])

                # O Orquestrador muda o cabeçalho entre as chamadas: o prefixo conta a partir de `## Decisões`.
                run = self.ler("run.md").replace("- fase: aguardando-contrato", "- fase: pausada\n- extra: sim")
                (self.run_dir / "run.md").write_text(run, encoding="utf-8")

                self.assertEqual(registro.registrar(self.run_dir), {"resultado": "recuperado", "chave": "piloto-01.md"})
                repetido = self.gravar("piloto-01.md", PILOTO_GATE)
                self.assertEqual(repetido, {"resultado": "já gravado", "chave": "piloto-01.md", "iso": iso})
                self.assertEqual(registro.registrar(self.run_dir), {"resultado": "sem pendências"})

                self.assertEqual([d.at for d in self.decisoes() if d.autor], [iso])
                self.assertEqual([(l.iso, l.evento) for l in self.diario()], [(iso, "gate")])

    def test_chave_reusada_com_outro_conteudo_e_recusada(self):
        self.gravar("piloto-01.md", PILOTO_GATE)
        alterado = PILOTO_GATE.copy()
        alterado[3] = "Outra resposta."
        antes = (self.run_dir / "run.md").read_bytes(), (self.run_dir / "piloto.md").read_bytes()
        with self.assertRaisesRegex(ValueError, "já usada com outro conteúdo"):
            self.gravar("piloto-01.md", alterado)
        self.assertEqual(((self.run_dir / "run.md").read_bytes(), (self.run_dir / "piloto.md").read_bytes()), antes)

    def test_ocorrencias_distintas_com_texto_igual(self):
        args = ["--diario", "qa", "inicio-etapa", "-", "rodada 01", "-"]
        primeiro = self.gravar("qa-r01-a", args)
        segundo = self.gravar("qa-r01-b", args)
        self.assertLess(primeiro["iso"], segundo["iso"])
        self.assertEqual([l.iso for l in self.diario()], [primeiro["iso"], segundo["iso"]])

    def test_gate_final_retomado_abre_uma_rodada(self):
        self.gravar("final-1-abertura", ABERTURA_FINAL)
        with self.cair_no_diario(parcial=True), self.assertRaises(QuedaSimulada):
            self.gravar("final-1-resposta", RESPOSTA_FINAL)

        # Retomada: completa o registro, repete as chaves do gate e abre a rodada pelo efeito pendente.
        registro.registrar(self.run_dir)
        self.assertEqual(self.gravar("final-1-abertura", ABERTURA_FINAL)["resultado"], "já gravado")
        self.assertEqual(self.gravar("final-1-resposta", RESPOSTA_FINAL)["resultado"], "já gravado")
        abertura = ["--diario", "build", "inicio-etapa", "-", "rodada 03", "-"]
        self.gravar("build-r03", abertura)
        self.assertEqual(self.gravar("build-r03", abertura)["resultado"], "já gravado")

        eventos = [(l.etapa, l.evento) for l in self.diario()]
        self.assertEqual(eventos, [("final", "inicio-etapa"), ("final", "fim"), ("build", "inicio-etapa")])
        finais = [d for d in self.decisoes() if d.ref == "final"]
        self.assertEqual([(d.kind, d.autor, d.reply) for d in finais], [("ajuste", "", "Corrija o título.")])
        self.assertEqual(finais[0].at, self.diario()[1].iso)

    def test_recuperacao_legada_sem_pendente_nao_altera_arquivos(self):
        run = RUN + '- 2026-01-01T00:01:00Z aprovação contract-r1 [contrato] (piloto): "Aprovar."\n'
        (self.run_dir / "run.md").write_text(run, encoding="utf-8")
        self.assertEqual(registro.registrar(self.run_dir), {"resultado": "sem pendências"})
        self.assertEqual(self.ler("run.md"), run)
        self.assertFalse((self.run_dir / "piloto.md").exists())

    def test_modelo_recusa_pares_incompletos(self):
        casos = {
            "gate do Piloto sem decisão": ["--diario", "contrato", "gate", "Aprovar", "x", "piloto-01.md"],
            "decisão final sem diário": ["--decisao", "ajuste", "final", "x"],
            "fim sem decisão": ["--diario", "final", "fim", "Corrigir", "x", "-"],
            "campo com quebra de linha": ["--diario", "qa", "falha", "-", "a\nb", "-"],
        }
        for nome, args in casos.items():
            with self.subTest(nome), self.assertRaises(ValueError):
                self.gravar("k", args)

    def test_cli_grava_e_retoma(self):
        comando = [sys.executable, str(SCRIPT)]
        gravado = subprocess.run([*comando, "gravar", str(self.run_dir), "final-1-abertura", *ABERTURA_FINAL],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(gravado.stdout)["resultado"], "gravado")
        retomado = subprocess.run([*comando, "retomar", str(self.run_dir)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(retomado.stdout), {"resultado": "sem pendências"})
        erro = subprocess.run([*comando, "gravar", str(self.run_dir), "k", "--diario", "final", "fim", "x", "y", "-"],
                              capture_output=True, text=True)
        self.assertEqual(erro.returncode, 2)
        self.assertIn("registro:", erro.stderr)

    def test_cli_anotar(self):
        comando = [sys.executable, str(SCRIPT), "anotar", str(self.run_dir), "refinamento: sem sugestão", "--unica"]
        primeira = subprocess.run(comando, capture_output=True, text=True)
        segunda = subprocess.run(comando, capture_output=True, text=True)
        self.assertEqual((primeira.returncode, segunda.returncode), (0, 0), primeira.stderr + segunda.stderr)
        self.assertRegex(primeira.stdout.strip(), r"^- \S+Z refinamento: sem sugestão$")
        self.assertEqual(segunda.stdout.strip(), "já registrada")
        notas = (self.run_dir / "run.md").read_text(encoding="utf-8").split("## Notas", 1)[1]
        self.assertEqual(notas.count("refinamento: sem sugestão"), 1)
        ausente = subprocess.run([sys.executable, str(SCRIPT), "anotar", str(self.run_dir / "nao-existe"), "x"],
                                 capture_output=True, text=True)
        self.assertEqual(ausente.returncode, 2)
        self.assertIn("registro:", ausente.stderr)

    def test_pedido_de_fire_ajuste_grava_a_marca_ajuste(self):
        self.assertIn("ajuste", registro.GATES)
        self.gravar("ajuste-01", ["--decisao", "ajuste", "contract-r1", "Botão some.", "--gate", "ajuste"])
        self.assertIn(' ajuste contract-r1 [ajuste]: "Botão some."', self.ler("run.md"))
        self.assertEqual(self.decisoes()[-1].gate, "ajuste")

    def test_normalizar_reordena_so_o_gate_no_meio(self):
        meio = ["--decisao", "aprovação", "contract-r1", "--gate", "contrato", "Aprovar."]
        canonica = ["--decisao", "aprovação", "contract-r1", "Aprovar.", "--gate", "contrato"]
        self.assertEqual(registro.normalizar(meio), canonica)
        diario = ["--diario", "a", "b", "c", "d", "e"]
        self.assertEqual(registro.normalizar(meio + diario), canonica + diario)

    def test_normalizar_deixa_as_outras_formas_como_estao(self):
        for argv in (PILOTO_GATE,
                     ["--decisao", "aprovação", "contract-r1", "--gate", "contrato"],
                     ["--decisao", "aprovação", "contract-r1", "--gate", "contrato",
                      "--diario", "contrato", "gate", "A", "b", "c"],
                     [], ["--gate", "contrato"]):
            with self.subTest(argv):
                self.assertEqual(registro.normalizar(argv), argv)

    def test_cli_aceita_gate_no_meio_e_grava_igual_a_ordem_canonica(self):
        outro = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (outro / "run.md").write_text(RUN, encoding="utf-8")
        (outro / "piloto-01.md").write_text("# Piloto\n- gate: contrato\n", encoding="utf-8")
        meio = ["--decisao", "aprovação", "contract-r1", "--gate", "contrato", "Aprovar.",
                "--diario", "contrato", "gate", "Aprovar", "contrato pronto", "piloto-01.md"]
        for run_dir, args in ((self.run_dir, meio), (outro, PILOTO_GATE)):
            feito = subprocess.run([sys.executable, str(SCRIPT), "gravar", str(run_dir), "k", *args],
                                   capture_output=True, text=True)
            self.assertEqual(feito.returncode, 0, feito.stderr)
        campos = lambda run_dir: [(d.kind, d.ref, d.gate, d.reply) for d in ff.decisions(
            final.secao((run_dir / "run.md").read_text(encoding="utf-8"), "Decisões"))]
        self.assertEqual(campos(self.run_dir), campos(outro))
        self.assertIn(("aprovação", "contract-r1", "contrato", "Aprovar."), campos(self.run_dir))

    def test_cli_decisao_com_dois_valores_continua_erro_de_uso(self):
        feito = subprocess.run([sys.executable, str(SCRIPT), "gravar", str(self.run_dir), "k",
                                "--decisao", "aprovação", "contract-r1", "--gate", "contrato"],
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
            "# Fire PROJ-1\n\n## Notas\n- 2026-11-24T10:00:00Z raízes: x\n\n## Decisões\n"
            '- 2026-11-24T10:01:00Z aprovação contract-r1 [contrato]: "ok"\n'
        )
        linha = registro.anotar(self.run_dir, "gate r01: 0")
        self.assertRegex(linha, r"^- \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z gate r01: 0$")
        texto = self.run_md.read_text(encoding="utf-8")
        notas = texto.split("## Notas\n")[1].split("## Decisões")[0]
        self.assertEqual(notas.splitlines()[:2], ["- 2026-11-24T10:00:00Z raízes: x", linha])
        self.assertTrue(notas.endswith("\n\n"))
        registro.inicio_decisoes(self.run_md.read_bytes())

    def test_sem_notas_cria_a_secao_antes_de_decisoes(self):
        self.escrever("# Fire PROJ-1\n\n## Decisões\n- 2026-11-24T10:01:00Z aprovação x: \"ok\"\n")
        linha = registro.anotar(self.run_dir, "preparo: 0")
        texto = self.run_md.read_text(encoding="utf-8")
        self.assertIn(f"## Notas\n{linha}\n\n## Decisões", texto)
        registro.inicio_decisoes(self.run_md.read_bytes())

    def test_sem_notas_nem_decisoes_acrescenta_no_fim(self):
        self.escrever("# Fire PROJ-1\n- ticket: PROJ-1\n")
        linha = registro.anotar(self.run_dir, "preparo: 0")
        self.assertEqual(self.run_md.read_text(encoding="utf-8"),
                         f"# Fire PROJ-1\n- ticket: PROJ-1\n\n## Notas\n{linha}\n")

    def test_unica_nao_duplica(self):
        self.escrever("# Fire PROJ-1\n\n## Notas\n\n## Decisões\n")
        self.assertIsNotNone(registro.anotar(self.run_dir, "build r01: rodada.py 0", unica=True))
        self.assertIsNone(registro.anotar(self.run_dir, "build r01: rodada.py 0", unica=True))
        self.assertEqual(self.run_md.read_text(encoding="utf-8").count("build r01: rodada.py 0"), 1)

    def test_sem_unica_acrescenta_de_novo(self):
        self.escrever("# Fire PROJ-1\n\n## Notas\n\n## Decisões\n")
        primeira = registro.anotar(self.run_dir, "gate r01: 1")
        segunda = registro.anotar(self.run_dir, "gate r01: 0")
        notas = self.run_md.read_text(encoding="utf-8").split("## Notas\n")[1].split("## Decisões")[0]
        self.assertEqual([l for l in notas.splitlines() if l], [primeira, segunda])

    def test_texto_com_quebra_de_linha_e_recusado(self):
        self.escrever("# Fire PROJ-1\n\n## Notas\n\n## Decisões\n")
        with self.assertRaises(ValueError):
            registro.anotar(self.run_dir, "gate r01: 0\n- falsa")


if __name__ == "__main__":
    unittest.main()
