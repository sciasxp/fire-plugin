"""Conferência do pedido ao Programador e ao QA contra o `run.md` (`scripts/request.py`)."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import assemble  # noqa: E402
import request  # noqa: E402

SCRIPT = SCRIPTS / "request.py"
RUN_ID = "20261113T190702Z"
ANTIGO = "20261113T171210Z"


class PedidoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        raiz = Path(tmp.name)
        self.worktree = raiz / "wt" / "proj-fire-PROJ-1"
        self.worktree.mkdir(parents=True)
        ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        git = lambda *a: subprocess.run(["git", "-C", str(self.worktree), *a], check=True,
                                        capture_output=True, text=True, env=ambiente)
        git("init", "-q")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        self.head = git("rev-parse", "HEAD").stdout.strip()
        self.run_dir = raiz / "out" / "PROJ-1" / RUN_ID
        self.run_dir.mkdir(parents=True)
        self.insumos = raiz / "wt" / f".fire-insumos-{RUN_ID}"
        self.gravar_run(fase="build")

    def gravar_run(self, fase: str, autorizacao: bool = True):
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- execução: {RUN_ID}\n- fase: {fase}\n- rodada: 01\n"
            f"- contrato: contract-r1.md\n- worktree: {self.worktree}\n\n## Notas\n"
            f"- 2026-11-13T19:07:28Z raízes: FIRE_OUT={self.run_dir.parents[1]} "
            f"FIRE_WORKTREE_ROOT={self.worktree.parent}\n")
        (self.run_dir / "projeto.md").write_text(
            "- nome: proj\n" + ("- autorizacao_execucao: contrato\n" if autorizacao else ""))

    def programador(self, **troca) -> str:
        saida = troca.pop("saida", self.insumos / "round-01-build.md")
        campos = {"papel": "Programador", "execução": RUN_ID, "fase": "build", "rodada": "01",
                  "contrato": "contract-r1.md", "diretório": str(self.worktree), "saída": str(saida),
                  "critério": f"relatório gravado; depois responda FIRE-DONE {saida} ou FIRE-BLOCKED {saida}"}
        campos.update(troca)
        cabecalho = "\n".join(f"{k}: {v}" for k, v in campos.items() if v is not None)
        return (f"{cabecalho}\n\nImplemente o ticket. {request.TRABALHE_SO}\n\n"
                f"{request.AUTORIZACAO['Programador']}\n\n# Build rodada 01\n- contrato: contract-r1.md\n")

    def qa(self, **troca) -> str:
        saida = troca.pop("saida", self.run_dir / "round-01-qa.md")
        campos = {"papel": "QA", "execução": RUN_ID, "fase": "qa", "rodada": "01",
                  "contrato": "contract-r1.md", "diretório": str(self.worktree), "saída": str(saida),
                  "commit": self.head, "critério": f"depois responda FIRE-DONE {saida}"}
        campos.update(troca)
        cabecalho = "\n".join(f"{k}: {v}" for k, v in campos.items())
        return (f"{cabecalho}\n\nValide. Contrato: {self.run_dir}/contract-r1.md. {request.TRABALHE_SO}\n\n"
                f"{request.AUTORIZACAO['QA']}\nGate: ./gradlew assembleDebug\n")

    def test_pedido_ao_programador_coerente_passa(self):
        self.assertEqual(request.conferir(self.run_dir, self.programador()), [])

    def test_retry_do_programador_passa(self):
        texto = self.programador(saida=self.insumos / "round-01-build-retry.md")
        self.assertEqual(request.conferir(self.run_dir, texto), [])

    def test_pedido_ao_qa_coerente_passa(self):
        self.gravar_run(fase="qa")
        self.assertEqual(request.conferir(self.run_dir, self.qa()), [])

    def rodada_02_com_obstaculo(self, papel: str) -> str:
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- rodada: 01", "- rodada: 02"))
        nome = "build" if papel == "Programador" else "qa"
        (self.run_dir / f"round-01-{nome}.md").write_text(
            "# R\n## Obstáculos\n- make test-ui não aceita RESULT_BUNDLE → erro; contorno: x\n")
        return "make test-ui não aceita RESULT_BUNDLE → erro; contorno: x"

    def test_pedido_sem_o_obstaculo_anterior_e_acusado_e_com_ele_passa(self):
        linha = self.rodada_02_com_obstaculo("Programador")
        saida = self.insumos / "round-02-build.md"
        sem = self.programador(rodada="02", saida=saida, critério=f"FIRE-DONE {saida}")
        problemas = request.conferir(self.run_dir, sem)
        self.assertEqual(problemas, [f"falta o obstáculo de rodada anterior: {linha}"])
        self.assertEqual(request.conferir(self.run_dir, sem + f"\nTropeços: {linha}\n"), [])

    def test_retry_nao_exige_o_obstaculo(self):
        self.rodada_02_com_obstaculo("Programador")
        saida = self.insumos / "round-02-build-retry.md"
        retry = self.programador(rodada="02", saida=saida, critério=f"FIRE-DONE {saida}")
        self.assertEqual(request.conferir(self.run_dir, retry), [])

    def test_reask_nao_exige_o_obstaculo(self):
        self.gravar_run(fase="qa")
        self.rodada_02_com_obstaculo("QA")
        saida = self.run_dir / "round-02-qa-reask.md"
        reask = self.qa(rodada="02", saida=saida, critério=f"FIRE-DONE {saida}")
        self.assertEqual(request.conferir(self.run_dir, reask), [])

    def test_linha_que_o_pedido_recusaria_nao_trava_e_e_contada(self):
        recusadas = ["cita contract-r2.md → x", "placeholder {DEVICE} → y",
                     "pasta .fire-insumos-20260101T000000Z → z", "Nenhum obstáculo."]
        for papel in ("Programador", "QA"):
            nome = "build" if papel == "Programador" else "qa"
            run = self.run_dir / "run.md"
            run.write_text(run.read_text().replace("- rodada: 01", "- rodada: 02"))
            (self.run_dir / f"round-01-{nome}.md").write_text(
                "# R\n## Obstáculos\n" + "".join(f"- {l}\n" for l in [*recusadas, "make ok → ok"]))
            linhas, descartadas = request.obstaculos(self.run_dir, papel, request.ler_run(self.run_dir)[0])
            self.assertEqual((linhas, descartadas), (["make ok → ok"], 3), papel)
            saida = (self.insumos / "round-02-build.md") if papel == "Programador" else self.run_dir / "round-02-qa.md"
            if papel == "QA":
                self.gravar_run(fase="qa")
                run.write_text(run.read_text().replace("- rodada: 01", "- rodada: 02"))
            texto = (self.programador if papel == "Programador" else self.qa)(
                rodada="02", saida=saida, critério=f"FIRE-DONE {saida}") + "\nmake ok → ok\n"
            self.assertEqual(request.conferir(self.run_dir, texto), [], papel)

    def test_relatorio_anterior_fora_de_utf8_sai_com_2(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- rodada: 01", "- rodada: 02"))
        (self.run_dir / "round-01-build.md").write_bytes(b"# R\n## Obst\xc3\xa1culos\n- \xff\xfe\n")
        arquivo = self.run_dir / "pedidos" / "programador-r02.md"
        arquivo.parent.mkdir()
        saida = self.insumos / "round-02-build.md"
        arquivo.write_text(self.programador(rodada="02", saida=saida, critério=f"FIRE-DONE {saida}"))
        feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                               capture_output=True, text=True)
        self.assertEqual(feito.returncode, 2, feito.stderr)
        self.assertIn("fora de UTF-8", feito.stderr)
        self.assertNotIn("Traceback", feito.stderr)

    def test_qa_exige_o_obstaculo_de_qa(self):
        self.gravar_run(fase="qa")
        linha = self.rodada_02_com_obstaculo("QA")
        saida = self.run_dir / "round-02-qa.md"
        sem = self.qa(rodada="02", saida=saida, critério=f"FIRE-DONE {saida}")
        self.assertEqual(request.conferir(self.run_dir, sem), [f"falta o obstáculo de rodada anterior: {linha}"])
        self.assertEqual(request.conferir(self.run_dir, sem + linha), [])

    def test_rodada_01_nao_exige_obstaculo(self):
        (self.run_dir / "round-01-build.md").write_text("# R\n## Obstáculos\n- algo → erro\n")
        self.assertEqual(request.conferir(self.run_dir, self.programador()), [])

    def test_copia_de_outra_execucao_e_recusada(self):
        """O defeito da requalificação PROJ-301: pedido copiado da execução anterior."""
        velho = self.programador(contrato="contract-r2.md").replace(RUN_ID, ANTIGO)
        problemas = "\n".join(request.conferir(self.run_dir, velho))
        for trecho in ("execução:", "contrato: 'contract-r2.md'", "saída:",
                       "contrato citado não é o vigente: contract-r2.md", f"caminho de outra execução: {ANTIGO}"):
            self.assertIn(trecho, problemas)

    def test_contrato_antigo_no_texto_livre_e_recusado(self):
        texto = self.programador() + "\n- contrato: contract-r2.md\n"
        self.assertEqual(request.conferir(self.run_dir, texto),
                         ["contrato citado não é o vigente: contract-r2.md"])

    def test_fase_diferente_do_run_e_recusada(self):
        self.gravar_run(fase="worktree")
        self.assertEqual(request.conferir(self.run_dir, self.programador()),
                         ["fase: 'build', run.md tem fase 'worktree'"])

    def test_qa_com_commit_diferente_do_head_e_recusado(self):
        self.gravar_run(fase="qa")
        problemas = request.conferir(self.run_dir, self.qa(commit="a" * 40))
        self.assertEqual(len(problemas), 1)
        self.assertTrue(problemas[0].startswith("commit: "))

    def test_campos_ausentes_e_commit_no_programador(self):
        problemas = request.conferir(self.run_dir, self.programador(rodada=None, commit=self.head))
        self.assertIn("rodada: ausente", problemas)
        self.assertIn("commit: só o pedido ao QA e ao Revisor leva commit", problemas)

    def test_programador_nao_recebe_run_dir_nem_placeholder(self):
        texto = self.programador() + f"\nVeja {self.run_dir}/ticket.md e rode make SIMULATOR_DEVICE={{SIMULADOR}} ${{HOME}}\n"
        self.assertEqual(request.conferir(self.run_dir, texto),
                         ["o pedido ao Programador cita o run_dir", "placeholder sem troca: {SIMULADOR}"])

    def test_programador_nao_recebe_id_de_expectations(self):
        (self.run_dir / "contract-r1.md").write_text(
            "# Contrato PROJ-1 r1\n## Intent\nCódigo de erro E42 do produto.\n"
            "## Expectations\n- E1: abre\n- E18: ordena\n## Arquivos\n- a.swift\n")
        texto = self.programador() + "\nA ordem da E18 não muda; o erro E42 continua. Veja E1.\n"
        self.assertEqual(request.conferir(self.run_dir, texto),
                         ["o pedido ao Programador cita ID de Expectations: E1, E18"])
        self.assertEqual(request.conferir(self.run_dir, self.programador()), [])

    def test_textos_literais_obrigatorios(self):
        texto = self.programador().replace(request.TRABALHE_SO, "").replace(request.AUTORIZACAO["Programador"], "")
        self.assertEqual(len(request.conferir(self.run_dir, texto)), 2)
        self.gravar_run(fase="build", autorizacao=False)
        self.assertEqual(len(request.conferir(self.run_dir, texto)), 1)

    def test_arquivo_do_pedido_fora_de_pedidos_e_recusado(self):
        """Programador e QA: o arquivo é `<run_dir>/pedidos/<papel em minúsculas>-rNN.md`, com `-retry`/`-reask`."""
        pedidos = self.run_dir / "pedidos"
        esperado = pedidos / "programador-r01.md"
        saida = self.insumos / "round-01-build.md"
        self.assertEqual(request.conferir(self.run_dir, self.programador(), esperado), [])
        for errado in (self.run_dir / "pedido.txt", pedidos / "Programador-r01.md", pedidos / "programador-r02.md",
                       pedidos / "qa-r01.md", pedidos / "programador-r01-reask.md",
                       pedidos / "programador-r01-retry.md",
                       self.run_dir / "pedidos" / "x" / ".." / ".." / "p.md"):
            problemas = request.conferir(self.run_dir, self.programador(), errado)
            self.assertEqual(problemas, [f"arquivo: {str(errado)!r}, esperado {str(esperado)!r} (saída: {str(saida)!r})"])
        self.gravar_run(fase="qa")
        self.assertEqual(request.conferir(self.run_dir, self.qa(), pedidos / "qa-r01.md"), [])
        for errado in (pedidos / "programador-r01.md", pedidos / "qa-r01-retry.md", pedidos / "qa-r01-reask.md"):
            self.assertEqual(len(request.conferir(self.run_dir, self.qa(), errado)), 1)

    def test_sufixo_do_arquivo_acompanha_a_saida(self):
        """`-retry`/`-reask` no arquivo se e somente se a `saída:` é o relatório refeito."""
        pedidos = self.run_dir / "pedidos"
        retry = self.programador(saida=self.insumos / "round-01-build-retry.md")
        self.assertEqual(request.conferir(self.run_dir, retry, pedidos / "programador-r01-retry.md"), [])
        problemas = request.conferir(self.run_dir, retry, pedidos / "programador-r01.md")
        self.assertEqual(len(problemas), 1)
        self.assertIn("programador-r01-retry.md", problemas[0])
        self.gravar_run(fase="qa")
        reask = self.qa(saida=str(self.run_dir / "round-01-qa-reask.md"))
        self.assertEqual(request.conferir(self.run_dir, reask, pedidos / "qa-r01-reask.md"), [])
        problemas = request.conferir(self.run_dir, reask, pedidos / "qa-r01.md")
        self.assertEqual(len(problemas), 1)
        self.assertIn("qa-r01-reask.md", problemas[0])

    def test_cli(self):
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        for texto, codigo, saida in ((self.programador(), 0, f"ok\nenvie: {self.insumos / 'pedido-programador-r01.md'}\n"),
                                     (self.programador(fase="qa"), 1, "fase: 'qa', run.md tem fase 'build'\n"),
                                     (self.programador(papel="Explorador"), 2, "")):
            arquivo.write_text(texto)
            feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                                   capture_output=True, text=True)
            self.assertEqual((feito.returncode, feito.stdout), (codigo, saida), feito.stderr)

    def test_cli_indica_o_caminho_a_enviar_e_copia_o_do_programador_para_insumos(self):
        """Saída 0 imprime `envie: <caminho>`: o Programador recebe a cópia em `<insumos>`, nunca o `run_dir`."""
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        for nome, texto, copia in (
                ("programador-r01.md", self.programador(), self.insumos / "pedido-programador-r01.md"),
                ("programador-r01-retry.md", self.programador(saida=self.insumos / "round-01-build-retry.md"),
                 self.insumos / "pedido-programador-r01-retry.md")):
            arquivo = pedidos / nome
            arquivo.write_text(texto)
            feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                                   capture_output=True, text=True)
            self.assertEqual((feito.returncode, feito.stdout), (0, f"ok\nenvie: {copia}\n"), feito.stderr)
            self.assertEqual(copia.read_text(), texto)
            self.assertNotIn(str(self.run_dir), str(copia))
        self.gravar_run(fase="qa")
        arquivo = pedidos / "qa-r01.md"
        arquivo.write_text(self.qa())
        feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                               capture_output=True, text=True)
        self.assertEqual((feito.returncode, feito.stdout), (0, f"ok\nenvie: {arquivo.resolve()}\n"), feito.stderr)
        self.assertFalse((self.insumos / "pedido-qa-r01.md").exists())

    def test_cli_pedido_recusado_nao_copia(self):
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        arquivo.write_text(self.programador(fase="qa"))
        feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                               capture_output=True, text=True)
        self.assertEqual(feito.returncode, 1)
        self.assertNotIn("envie:", feito.stdout)
        self.assertFalse((self.insumos / "pedido-programador-r01.md").exists())

    def test_cli_recusa_arquivo_fora_de_pedidos_e_outros_papeis_seguem_fora_do_escopo(self):
        fora = self.run_dir.parent / "pedido.txt"
        for texto, codigo in ((self.programador(), 1), (self.programador(papel="Explorador"), 2)):
            fora.write_text(texto)
            feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(fora)],
                                   capture_output=True, text=True)
            self.assertEqual(feito.returncode, codigo, feito.stderr)
        self.assertIn("papel fora do escopo", feito.stderr)

    def test_completar_saida_troca_so_no_criterio_do_cabecalho(self):
        saida = self.insumos / "round-01-build.md"
        literal = self.programador(critério="relatório gravado; depois responda FIRE-DONE <saída> ou FIRE-BLOCKED <saída>")
        novo = request.completar_saida(literal)
        self.assertIn(f"critério: relatório gravado; depois responda FIRE-DONE {saida} ou FIRE-BLOCKED {saida}\n", novo)
        self.assertEqual(request.conferir(self.run_dir, novo), [])
        corpo = request.completar_saida(literal + "\nCite <saída> no relatório.\n")
        self.assertTrue(corpo.endswith("\nCite <saída> no relatório.\n"))
        self.assertNotIn("FIRE-DONE <saída>", corpo)
        for igual in (self.programador(saída=None, critério="FIRE-DONE <saída>"), self.programador()):
            with self.subTest(igual.splitlines()[-1]):
                self.assertEqual(request.completar_saida(igual), igual)

    def test_cli_com_saida_literal_no_criterio_passa_e_regrava_o_arquivo(self):
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        arquivo.write_text(self.programador(critério="depois responda FIRE-DONE <saída>"))
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = arquivo.read_text()
        self.assertIn(f"critério: depois responda FIRE-DONE {self.insumos / 'round-01-build.md'}\n", texto)
        self.assertNotIn("<saída>", texto)
        self.assertEqual((self.insumos / "pedido-programador-r01.md").read_text(), texto)
        self.assertEqual(self.rodar(arquivo).returncode, 0)
        self.assertEqual(arquivo.read_text(), texto)
        notas = re.findall(r"^- \S+ pedido programador-r01: request\.py 0$", (self.run_dir / "run.md").read_text(), re.M)
        self.assertEqual(len(notas), 1)

    def test_cli_recusado_nao_regrava_e_completa_depois_da_correcao(self):
        """Recusado por outro campo, o arquivo fica com `<saída>`, que vale a `saída:` corrigida na volta seguinte."""
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        errado = self.insumos / "round-02-build.md"
        original = self.programador(saida=errado, critério="depois responda FIRE-DONE <saída>")
        arquivo.write_text(original)
        self.assertEqual(self.rodar(arquivo).returncode, 1)
        self.assertEqual(arquivo.read_text(), original)
        arquivo.write_text(original.replace(f"saída: {errado}", f"saída: {self.insumos / 'round-01-build.md'}"))
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"FIRE-DONE {self.insumos / 'round-01-build.md'}\n", arquivo.read_text())

    def test_cli_criterio_com_outro_caminho_continua_recusado(self):
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        original = self.programador(critério="depois responda FIRE-DONE /outro/round-01-build.md")
        arquivo.write_text(original)
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 1)
        self.assertIn("critério: não cita FIRE-DONE com a saída\n", feito.stdout)
        self.assertEqual(arquivo.read_text(), original)

    def sem_literais(self, texto: str, papel: str = "Programador") -> str:
        return texto.replace(request.TRABALHE_SO, "").replace(request.AUTORIZACAO[papel], "")

    def test_completar_literais_acrescenta_o_que_falta(self):
        sem = self.sem_literais(self.programador())
        novo = request.completar_literais(self.run_dir, sem)
        self.assertIn(request.TRABALHE_SO, novo)
        self.assertTrue(novo.endswith(request.AUTORIZACAO["Programador"] + "\n"))
        self.assertEqual(request.conferir(self.run_dir, novo), [])
        self.assertEqual(request.completar_literais(self.run_dir, self.programador()), self.programador())
        planejador = self.sem_literais(self.programador(papel="Planejador"))
        self.assertEqual(request.completar_literais(self.run_dir, planejador), planejador)
        self.gravar_run(fase="build", autorizacao=False)
        so_trabalhe = request.completar_literais(self.run_dir, sem)
        self.assertIn(request.TRABALHE_SO, so_trabalhe)
        self.assertNotIn(request.AUTORIZACAO["Programador"], so_trabalhe)
        (self.run_dir / "projeto.md").unlink()
        self.assertEqual(request.completar_literais(self.run_dir, sem), so_trabalhe)

    def test_completar_literais_do_qa_usa_a_autorizacao_do_qa(self):
        self.gravar_run(fase="qa")
        novo = request.completar_literais(self.run_dir, self.sem_literais(self.qa(), "QA"))
        self.assertIn(request.TRABALHE_SO, novo)
        self.assertIn(request.AUTORIZACAO["QA"], novo)
        self.assertNotIn(request.AUTORIZACAO["Programador"], novo)
        self.assertEqual(request.conferir(self.run_dir, novo), [])

    def test_completar_literais_com_parafrase_acrescenta_o_literal(self):
        parafrase = self.programador().replace(request.TRABALHE_SO, "Trabalhe só no diretório da worktree.")
        novo = request.completar_literais(self.run_dir, parafrase)
        self.assertIn(request.TRABALHE_SO, novo)
        self.assertEqual(request.conferir(self.run_dir, novo), [])

    def test_cli_sem_literais_passa_e_regrava_o_arquivo_e_a_copia(self):
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        arquivo.write_text(self.sem_literais(self.programador(critério="depois responda FIRE-DONE <saída>")))
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = arquivo.read_text()
        for trecho in (request.TRABALHE_SO, request.AUTORIZACAO["Programador"],
                       f"FIRE-DONE {self.insumos / 'round-01-build.md'}\n"):
            self.assertIn(trecho, texto)
        self.assertEqual((self.insumos / "pedido-programador-r01.md").read_text(), texto)
        self.assertEqual(self.rodar(arquivo).returncode, 0)
        self.assertEqual(arquivo.read_text(), texto)
        notas = re.findall(r"^- \S+ pedido programador-r01: request\.py 0$", (self.run_dir / "run.md").read_text(), re.M)
        self.assertEqual(len(notas), 1)

    def test_cli_sem_literais_recusado_por_outro_campo_nao_altera(self):
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        original = self.sem_literais(self.programador(fase="qa"))
        arquivo.write_text(original)
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 1)
        self.assertEqual(feito.stdout, "fase: 'qa', run.md tem fase 'build'\n")
        self.assertEqual(arquivo.read_text(), original)

    def test_cli_regravado_avisa_o_que_entrou(self):
        """Hosts que enviam o texto do pedido precisam saber que o arquivo mudou."""
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        arquivo.write_text(self.sem_literais(self.programador(critério="depois responda FIRE-DONE <saída>")))
        copia = self.insumos / "pedido-programador-r01.md"
        feito = self.rodar(arquivo)
        self.assertEqual(feito.stdout, "regravado com <saída> no critério, parágrafo Trabalhe só em, autorização do "
                                       f"Programador: envie o texto do arquivo como está agora\nok\nenvie: {copia}\n",
                         feito.stderr)
        self.assertEqual(self.rodar(arquivo).stdout, f"ok\nenvie: {copia}\n")

    def test_autorizacao_de_outro_papel_e_recusada(self):
        self.gravar_run(fase="qa")
        problema = "autorização literal de outro papel: Programador"
        self.assertIn(problema, request.conferir(self.run_dir, self.qa() + f"\n{request.AUTORIZACAO['Programador']}\n"))
        trocada = self.qa().replace(request.AUTORIZACAO["QA"], request.AUTORIZACAO["Programador"])
        self.assertIn(problema, request.conferir(self.run_dir, request.completar_literais(self.run_dir, trocada)))

    def rodar(self, arquivo: Path):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                              capture_output=True, text=True)

    def test_cli_aprovado_grava_a_nota_uma_vez(self):
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        arquivo.write_text(self.programador())
        for _ in range(2):
            feito = self.rodar(arquivo)
            self.assertEqual(feito.returncode, 0, feito.stderr)
            self.assertEqual(feito.stdout, f"ok\nenvie: {self.insumos / 'pedido-programador-r01.md'}\n")
        notas = re.findall(r"^- \S+ pedido programador-r01: request\.py 0$", (self.run_dir / "run.md").read_text(), re.M)
        self.assertEqual(len(notas), 1)

    def test_cli_reask_do_qa_usa_o_nome_do_arquivo(self):
        self.gravar_run(fase="qa")
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "qa-r01-reask.md"
        arquivo.write_text(self.qa(saida=self.run_dir / "round-01-qa-reask.md"))
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertRegex((self.run_dir / "run.md").read_text(), r"(?m)^- \S+ pedido qa-r01-reask: request\.py 0$")

    def test_cli_recusado_nao_grava_nota(self):
        pedidos = self.run_dir / "pedidos"
        pedidos.mkdir()
        arquivo = pedidos / "programador-r01.md"
        for texto, codigo in ((self.programador(fase="qa"), 1), (self.programador(papel="Explorador"), 2)):
            arquivo.write_text(texto)
            self.assertEqual(self.rodar(arquivo).returncode, codigo)
        self.assertNotIn("request.py 0", (self.run_dir / "run.md").read_text())

UDID = "14dcf604-d5ef-5fea-ad08-9cd016b0e1b5"
PERFIL = ("- nome: proj\n- autorizacao_execucao: contrato\n- plataforma: ios-simulator\n- branch_bug: fix\n"
          "- gatilho_banco: realm\n- testes_caminhos: *Tests*\n"
          "- teste_alvo: make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULADOR}'\n"
          "- gate_canônico: make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULADOR}'\n"
          "\n## Pilha\n3. A\n4. B\n")


def ligar_ontologia(run_dir: Path) -> None:
    projeto = run_dir / "projeto.md"
    projeto.write_text(projeto.read_text().replace("\n- ", "\n- ontologia: sim\n- ", 1))


class MontarTest(unittest.TestCase):
    """`request.py montar`: o pedido inteiro sai do modelo e dos arquivos da execução."""
    gravar_run = PedidoTest.gravar_run

    def setUp(self):
        PedidoTest.setUp(self)
        self.gravar_execucao()
        (self.run_dir / "projeto.md").write_text(PERFIL)
        (self.run_dir / "ambiente.md").write_text(
            f"# Ambiente\n- worktree: {self.worktree}\n- simulador: {UDID} fire-{RUN_ID} rt\n- teardown: pendente\n")
        self.gravar_contrato()

    def gravar_execucao(self, fase="build", rodada="01", contrato="contract-r1.md", host="claude-code",
                        notas="", extra=""):
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- execução: {RUN_ID}\n- host: {host}\n- fase: {fase}\n- rodada: {rodada}\n"
            f"- contrato: {contrato}\n- worktree: {self.worktree}\n- repositório: {self.worktree}\n"
            f"- base: main @ {self.head}\n{extra}\n## Notas\n"
            f"- 2026-11-13T19:07:28Z raízes: FIRE_OUT={self.run_dir.parents[1]} "
            f"FIRE_WORKTREE_ROOT={self.worktree.parent}\n{notas}")

    def gravar_contrato(self, nome="contract-r1.md", arquivos="- Sources/A.swift", conhecimento="-", ontologia="-"):
        (self.run_dir / nome).write_text(
            f"# Contrato PROJ-1 r1\n## Intent\nPrazo.\n## Expectations\n- E1: mostra o prazo\n"
            f"## Ontologia\n{ontologia}\n## Conhecimento\n{conhecimento}\n## Arquivos\n{arquivos}\n"
            f"## Decisões e lacunas\n- gatilho de design: nenhum\n")

    def montar(self, papel="Programador", *opcoes, nota=None, shell="/bin/zsh"):
        args = [sys.executable, str(SCRIPT), "montar", str(self.run_dir), papel, *opcoes]
        if nota is not None:
            args += ["--nota", "-"]
        return subprocess.run(args, capture_output=True, text=True, input=nota, env={**os.environ, "SHELL": shell})

    def test_aviso_do_zsh_so_no_zsh(self):
        for shell, avisa in (("/bin/zsh", True), ("/bin/bash", False), ("", False)):
            with self.subTest(shell):
                self.assertEqual(self.montar(shell=shell).returncode, 0)
                self.assertEqual("O shell dos seus comandos é zsh" in self.pedido(), avisa)

    def pedido(self, nome="programador-r01.md") -> str:
        return (self.run_dir / "pedidos" / nome).read_text()

    def test_montar_programador_preenche_e_passa_na_conferencia(self):
        feito = self.montar()
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"envie: {self.insumos / 'pedido-programador-r01.md'}", feito.stdout)
        texto = self.pedido()
        for trecho in (request.TRABALHE_SO, request.AUTORIZACAO["Programador"], "- Sources/A.swift", "3. A", "4. B",
                       f"id={UDID}", f"name=fire-{RUN_ID}", "O shell dos seus comandos é zsh",
                       "Não envie mensagem a outros workers.", "Escreva o menor código", "# Build rodada 01"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertIn("Esta é a rodada 01 de até 5;", texto)
        self.assertRegex(texto, r"Não rode o gate canônico \(`[^`]+`\), nem para diagnóstico: o Orquestrador o roda na revisão")
        self.assertIn("não cite o gate em `## Verificações`", texto)
        self.assertNotIn("motivo de diagnóstico", texto)
        self.assertNotRegex(texto, r"\n- `make verify[^`]*`\n")
        self.assertNotIn("{{", texto)
        self.assertNotIn(str(self.run_dir), texto)
        self.assertIn("pedido programador-r01: request.py 0", (self.run_dir / "run.md").read_text())

    def test_montar_condicionais_do_contrato(self):
        self.montar()
        texto = self.pedido()
        self.assertNotIn("Documento declarado em `Conhecimento`", texto)
        self.assertNotIn("Regra nova ou alterada", texto)
        ligar_ontologia(self.run_dir)
        self.gravar_contrato(conhecimento="- _docs/x.md", arquivos="- Sources/A.swift\n- _docs/x.md",
                             ontologia="- cria: X1")
        self.assertEqual(self.montar().returncode, 0)
        texto = self.pedido()
        self.assertIn("Documento declarado em `Conhecimento`", texto)
        self.assertIn("Regra nova ou alterada", texto)

    def test_montar_obstaculos_na_rodada_02(self):
        self.gravar_execucao(rodada="02")
        (self.run_dir / "round-01-build.md").write_text(
            f"# Build rodada 01\n- execução: {RUN_ID}\n## Obstáculos\n- make x → erro; contorno: y; fonte: -\n")
        feito = self.montar()
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("programador-r02.md")
        self.assertIn("Tropeços já registrados nesta execução", texto)
        self.assertIn("- make x → erro; contorno: y; fonte: -", texto)

    def test_montar_nota_entra_com_titulo(self):
        self.assertEqual(self.montar(nota="Corrija o fuso.\n").returncode, 0)
        self.assertIn("Observações do Orquestrador para este pedido:\n\nCorrija o fuso.", self.pedido())

    def test_montar_nota_com_run_dir_e_recusada_e_arquivo_fica(self):
        feito = self.montar(nota=f"Veja {self.run_dir}/round-01-qa.md\n")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("o pedido ao Programador cita o run_dir", feito.stdout)
        self.assertTrue((self.run_dir / "pedidos" / "programador-r01.md").is_file())
        self.assertNotIn("request.py 0", (self.run_dir / "run.md").read_text())

    def test_montar_contrato_sem_arquivos_sai_1(self):
        self.gravar_contrato(arquivos="-")
        feito = self.montar()
        self.assertEqual(feito.returncode, 1)
        self.assertIn("contrato sem ## Arquivos", feito.stdout)

    def test_montar_sem_placeholder_de_plataforma(self):
        (self.run_dir / "projeto.md").write_text(
            "- nome: proj\n- plataforma: jvm-gradle\n- teste_alvo: ./gradlew test\n"
            "- gate_canônico: ./gradlew check\n\n## Pilha\n3. A\n4. B\n")
        self.assertEqual(self.montar().returncode, 0)
        self.assertIn("./gradlew test", self.pedido())

    def test_montar_usa_nota_teste_alvo_efetivo(self):
        self.gravar_execucao(notas="- 2026-11-13T19:08:00Z teste_alvo efetivo: make t X=1\n")
        self.assertEqual(self.montar().returncode, 0)
        self.assertIn("make t X=1", self.pedido())

    def test_montar_host_sem_literais_sai_2(self):
        self.gravar_execucao(host="outro")
        feito = self.montar()
        self.assertEqual(feito.returncode, 2)
        self.assertIn("host sem literais: outro", feito.stderr)

    def preparar_qa(self, nota_build=True):
        self.gravar_execucao(fase="qa", notas="- 2026-11-13T19:30:00Z build r01: rounds.py 0\n" if nota_build else "")

    def evidencia_do_gate(self, rodada="01"):
        evidencias = self.run_dir / "evidence"
        evidencias.mkdir(exist_ok=True)
        (evidencias / f"r{rodada}-gate-orquestrador.txt").write_text(f"commit: {self.head}\n$ make verify\nerro: lint\n")
        (evidencias / f"r{rodada}-gate-xcresult-1.json").write_text("{}")

    def preparar_correcao(self, codigo="2"):
        self.gravar_execucao(fase="revisao", extra=f"- último commit validado: {self.head}\n",
                             notas=f"- 2026-11-13T19:30:00Z gate r01: {codigo}\n" if codigo else "")
        self.evidencia_do_gate()

    def test_montar_correcao_rapida_leva_o_log_sem_citar_o_run_dir(self):
        self.preparar_correcao()
        feito = self.montar("Programador", "--variante", "gate")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"envie: {self.insumos / 'pedido-programador-r01-gate-1.md'}", feito.stdout)
        texto = self.pedido("programador-r01-gate-1.md")
        log = self.insumos / "gate-r01-correcao-1.log"
        self.assertIn("erro: lint", log.read_text())
        for trecho in (str(log), f"saída: {self.insumos / 'gate-r01-correcao-1.md'}\n", "fase: revisao\n",
                       "não rode o gate inteiro", "Não desligue regra, teste nem verificação para passar",
                       "FIRE-BLOCKED", str(self.insumos / "implementacao.md"), f"id={UDID}", request.TRABALHE_SO,
                       request.AUTORIZACAO["Programador"], "O shell dos seus comandos é zsh"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        for fora in (str(self.run_dir), "{{", "# Build rodada", "Altere só esses caminhos", "de até 5"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)

    def test_montar_correcao_rapida_tem_duas_tentativas_por_rodada(self):
        self.preparar_correcao()
        self.insumos.mkdir(parents=True, exist_ok=True)
        self.assertEqual(self.montar("Programador", "--variante", "gate").returncode, 0)
        self.assertEqual(self.montar("Programador", "--variante", "gate").returncode, 0)  # retomada: a mesma tentativa
        self.assertFalse((self.run_dir / "pedidos" / "programador-r01-gate-2.md").exists())
        (self.insumos / "gate-r01-correcao-1.md").write_text("- commit: x\n")
        self.assertEqual(self.montar("Programador", "--variante", "gate").returncode, 0)
        self.assertIn("gate-r01-correcao-2.md", self.pedido("programador-r01-gate-2.md"))
        (self.insumos / "gate-r01-correcao-2.md").write_text("- commit: x\n")
        feito = self.montar("Programador", "--variante", "gate")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("duas correções rápidas já feitas em r01", feito.stdout)

    def test_montar_correcao_rapida_exige_gate_vermelho(self):
        for codigo in ("0", None):
            with self.subTest(codigo=codigo):
                self.preparar_correcao(codigo)
                feito = self.montar("Programador", "--variante", "gate")
                self.assertEqual(feito.returncode, 1)
                self.assertIn("gate r01 sem falha registrada", feito.stdout)

    def test_montar_qa_leva_commit_e_proibe_o_gate(self):
        self.preparar_qa()
        feito = self.montar("QA")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"envie: {(self.run_dir / 'pedidos' / 'qa-r01.md').resolve()}", feito.stdout)
        texto = self.pedido("qa-r01.md")
        for trecho in (f"commit: {self.head}", "evidence/r01-",
                       "Não rode o gate canônico: o Orquestrador o roda na revisão.",
                       "suítes existentes que exercitam os arquivos alterados",
                       request.AUTORIZACAO["QA"], "# QA rodada 01", f"id={UDID}"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        for fora in ("{{", "gate-orquestrador", "log do gate"):
            self.assertNotIn(fora, texto)

    def test_montar_qa_com_classe_na_aparencia_leva_o_formato_das_medidas(self):
        self.preparar_qa()
        self.assertNotIn("fire-medidas/1", (self.montar("QA"), self.pedido("qa-r01.md"))[1])
        contrato = self.run_dir / "contract-r1.md"
        contrato.write_text(contrato.read_text().replace(
            "## Expectations", "## Context\n| modo | elemento | propriedade | classe | valor | fonte |\n"
            "| - | - | - | - | - | - |\n| todos | A | altura | fixo | 50 | t |\n\n- variantes: -\n## Expectations"))
        (self.run_dir / "pedidos" / "qa-r01.md").unlink()
        feito = self.montar("QA")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("qa-r01.md")
        for trecho in ("fire-medidas/1", f'"commit": "{self.head}"', "evidence/r01-medidas-<variante>.json",
                       "dá `BLOCKED` na expectativa"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertNotIn("{{", texto)

    def test_montar_qa_sem_nota_de_build_sai_1(self):
        self.preparar_qa(nota_build=False)
        feito = self.montar("QA")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("build r01 sem nota: rode step.py build", feito.stdout)

    def test_montar_reask_sem_veredito_fora_do_criterio(self):
        self.preparar_qa()
        feito = self.montar("QA", "--variante", "reask", nota="defeito: a tabela não cita o arquivo de evidência\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("qa-r01-reask.md")
        self.assertIn(f"saída: {self.run_dir / 'round-01-qa-reask.md'}", texto)
        self.assertIn("defeito: a tabela não cita o arquivo de evidência", texto)
        fora = [linha for linha in texto.splitlines() if not linha.startswith("critério:")]
        self.assertEqual([l for l in fora if re.search(r"PASS|FAIL|BLOCKED|veredito", l)], [])
        self.assertNotIn("# QA rodada", texto)

    def test_montar_retry_programador_reduzido(self):
        feito = self.montar("Programador", "--variante", "retry", nota="commit ausente no relatório\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("programador-r01-retry.md")
        self.assertIn(request.TRABALHE_SO, texto)
        self.assertIn("commit ausente no relatório", texto)
        self.assertNotIn("Escreva o menor código", texto)
        self.assertNotIn("# Build rodada", texto)

    def test_retry_com_a_linha_do_rodada_build_na_nota(self):
        feito = self.montar("Programador", "--variante", "retry", nota="relatório ausente: round-01-build.md\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)

    def test_montar_seguimento_sem_nota_sai_1(self):
        feito = self.montar("Programador", "--variante", "retry")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("nota obrigatória no seguimento", feito.stdout)


    def preparar_planejador(self, tipo="Bug", contrato="contract-r1.md", extra=""):
        self.gravar_execucao(fase="contrato", rodada="00", contrato=contrato, extra=extra)
        (self.run_dir / "ticket.md").write_text(f"- fonte: jira\n- coleta: 2026-11-13T19:00:00Z\n- tipo: {tipo}\n"
                                                "# PROJ-1 Prazo\n## Descrição\nx\n")

    def test_montar_planejador_literais_e_opcionais_desligados(self):
        self.preparar_planejador()
        feito = self.montar("Planejador")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"envie: {(self.run_dir / 'pedidos' / 'planejador-r1.md').resolve()}", feito.stdout)
        texto = self.pedido("planejador-r1.md")
        for trecho in ("Registre cada requisito uma vez",
                       "realm", "# Contrato",
                       f"diretório: {self.run_dir}", f"saída: {self.run_dir / 'contract-r1.md'}", self.head,
                       "Expectations descreve comportamento observável", "Fora de Expectations, não cite os IDs"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertNotIn(request.TRABALHE_SO, texto)
        self.assertNotIn("{{", texto)
        for desligado in ("ontologia", "Ontologia", "acervo", "busque lições"):
            self.assertNotIn(desligado, texto)


    def test_montar_planejador_revisao_cita_anterior(self):
        self.preparar_planejador(contrato="contract-r2.md")
        self.no_perfil("- conhecimento_comando: busca-licoes --limite 5")
        feito = self.montar("Planejador", nota="O humano pediu prazo em dias úteis.\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("planejador-r2.md")
        self.assertIn(str(self.run_dir / "contract-r1.md"), texto)
        self.assertIn("Mantenha do contrato anterior as linhas `- risco conhecido:`", texto)
        self.assertNotIn("busca-licoes", texto)  # só a r1 consulta o acervo
        feito = self.montar("Planejador", nota="Compare com contract-r3.md\n")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("contrato citado não é o vigente: contract-r3.md", feito.stdout)

    def test_montar_planejador_cita_revisao_mais_antiga(self):
        self.preparar_planejador(contrato="contract-r3.md")
        feito = self.montar("Planejador", nota="Volte ao texto de contract-r1.md\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        feito = self.montar("Planejador", nota="Compare com contract-r4.md\n")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("contrato citado não é o vigente: contract-r4.md", feito.stdout)

    def test_gravar_atomico_troca_por_os_replace(self):
        alvo = self.run_dir / "pedidos" / "x.md"
        alvo.parent.mkdir(exist_ok=True)
        alvo.write_text("velho")
        with mock.patch("os.replace", wraps=os.replace) as troca:
            request.gravar_atomico(alvo, "novo".encode())
        self.assertEqual(alvo.read_text(), "novo")
        self.assertEqual(Path(troca.call_args[0][1]), alvo)
        self.assertEqual([p.name for p in alvo.parent.iterdir()], ["x.md"])

    def test_montar_grava_o_pedido_por_gravar_atomico(self):
        import assemble
        with mock.patch.object(request, "gravar_atomico", wraps=request.gravar_atomico) as gravar:
            arquivo = assemble.montar(self.run_dir, "Programador")
        self.assertIn(arquivo, [Path(c[0][0]) for c in gravar.call_args_list])

    def test_montar_sonda_literal_e_papel(self):
        feito = self.montar("Sonda")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"envie: {(self.run_dir / 'pedidos' / 'sonda.md').resolve()}", feito.stdout)
        texto = self.pedido("sonda.md")
        self.assertTrue(texto.startswith("papel: Sonda\n"))
        self.assertIn("Execute, sem alterar nem reescrever, `sh ", texto)
        self.assertRegex(texto, rf"sh '[^']+/scripts/probe\.sh' '[^']+' '[^']+' '{re.escape(str(self.run_dir))}/sonda\.md' ")
        self.assertIn("xcrun simctl list devices", texto)
        self.assertIn(f"FIRE-DONE {self.run_dir}/sonda.md", texto)

    def test_montar_sonda_antes_da_primeira_rodada(self):
        # A etapa 3 recruta a sonda com `rodada: 00`; a rodada só avança depois dela.
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- rodada: 01", "- rodada: 00"))
        feito = self.montar("Sonda")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn("rodada: 00\n", self.pedido("sonda.md"))

    def test_limite_rodadas_segue_as_decisoes_limite(self):
        import assemble
        cab = "## Decisões\n"
        self.assertEqual(assemble.limite_rodadas(cab), 5)
        um = cab + '- 2026-10-16T12:30:00Z limite contract-r1 [limite]: "aumentar para 10"\n'
        self.assertEqual(assemble.limite_rodadas(um), 10)
        sem_numero = cab + '- 2026-10-16T12:30:00Z limite contract-r1 [limite] (piloto): "Aumentar"\n'
        self.assertEqual(assemble.limite_rodadas(sem_numero), 10)
        dois = um + '- 2026-10-16T13:30:00Z limite contract-r1 [limite]: "limite de 12"\n'
        self.assertEqual(assemble.limite_rodadas(dois), 12)

    def test_montar_programador_recusa_rodada_00(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- rodada: 01", "- rodada: 00"))
        feito = self.montar("Programador")
        self.assertEqual(feito.returncode, 2)
        self.assertIn("rodada vigente ilegível em run.md: '00'", feito.stderr)

    def test_conferir_planejador_com_diretorio_errado(self):
        self.preparar_planejador()
        self.assertEqual(self.montar("Planejador").returncode, 0)
        arquivo = self.run_dir / "pedidos" / "planejador-r1.md"
        texto = arquivo.read_text().replace(f"diretório: {self.run_dir}", f"diretório: {self.worktree}")
        problemas = request.conferir(self.run_dir, texto, arquivo)
        self.assertTrue(any(p.startswith("diretório:") for p in problemas), problemas)


    def test_montar_retry_planejador_reduzido(self):
        self.preparar_planejador(contrato="contract-r2.md")
        feito = self.montar("Planejador", "--variante", "retry", nota="falta a linha - gatilho de design:\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("planejador-r2-retry.md")
        self.assertIn(f"saída: {self.run_dir / 'contract-r2.md'}", texto)
        self.assertIn("falta a linha - gatilho de design:", texto)
        self.assertNotIn(request.TRABALHE_SO, texto)

    def test_montar_variante_errada_para_o_papel_sai_2(self):
        self.preparar_qa()
        for papel, variante in (("QA", "retry"), ("Programador", "reask"), ("Sonda", "retry")):
            with self.subTest(papel=papel, variante=variante):
                feito = self.montar(papel, "--variante", variante, nota="x\n")
                self.assertEqual(feito.returncode, 2)
                self.assertIn(f"variante {variante} não vale para {papel}", feito.stderr)

    def test_montar_consulta_ao_acervo_com_titulo_com_crase_e_cifrao_vai_entre_aspas_simples(self):
        self.preparar_planejador()
        (self.run_dir / "ticket.md").write_text("- fonte: jira\n- tipo: Bug\n# PROJ-1 Crash em `X` com $HOME\n")
        self.no_perfil("- conhecimento_comando: busca-licoes --limite 5", "- conhecimento: docs/adr;docs/lições boas")
        self.assertEqual(self.montar("Planejador").returncode, 0)
        texto = self.pedido("planejador-r1.md")
        self.assertIn("`busca-licoes --limite 5 'PROJ-1 Crash em `X` com $HOME'`", texto)
        self.assertIn("-- docs/adr 'docs/lições boas'`", texto)

    def no_perfil(self, *linhas):
        projeto = self.run_dir / "projeto.md"
        projeto.write_text(projeto.read_text().replace("\n- ", "\n" + "\n".join(linhas) + "\n- ", 1))

    def test_montar_revisao_do_contrato_sem_nota_sai_1(self):
        self.preparar_planejador(contrato="contract-r2.md")
        feito = self.montar("Planejador")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("nota obrigatória na revisão do contrato", feito.stdout)


    def test_preencher_bloco_e_campo_ausente(self):
        import assemble
        self.assertEqual(assemble.preencher("a{{#x}}b{{/x}}{{y}}", {"y": "1"}, set()), "a1")
        self.assertEqual(assemble.preencher("a{{#x}}b{{/x}}", {}, {"x"}), "ab")
        self.assertEqual(assemble.preencher("a{{#x}}b{{#y}}c{{/y}}{{/x}}", {}, {"x"}), "ab")
        with self.assertRaises(request.Uso):
            assemble.preencher("{{z}}", {}, set())


AUTODRIVE = (SCRIPTS.parent / "modos" / "autodrive.md").read_text(encoding="utf-8")
REVISAO = (SCRIPTS.parent / "modos" / "revisao.md").read_text(encoding="utf-8")
T0, T1, T2, T3 = ("2026-11-13T19:10:00Z", "2026-11-13T19:20:00Z", "2026-11-13T19:30:00Z", "2026-11-13T19:40:00Z")


class MontarLeitoresTest(unittest.TestCase):
    """`request.py montar` para Crítico, Revisor e Piloto (R3 do PROJ-202): o Orquestrador deixa de montá-los à mão."""
    gravar_run = PedidoTest.gravar_run
    gravar_execucao = MontarTest.gravar_execucao
    montar = MontarTest.montar
    pedido = MontarTest.pedido
    preparar_qa = MontarTest.preparar_qa
    evidencia_do_gate = MontarTest.evidencia_do_gate

    def setUp(self):
        MontarTest.setUp(self)
        (self.run_dir / "ticket.md").write_text("- fonte: jira\n# PROJ-1 Prazo\n")

    def gravar_contrato(self, n=3, lacunas=""):
        (self.run_dir / f"contract-r{n}.md").write_text(
            f"# Contrato PROJ-1 r{n}\n## Intent\nPrazo.\n## Expectations\n- E1: mostra o prazo\n## Arquivos\n- A.swift\n"
            f"## Decisões e lacunas\n- gatilho de design: nenhum\n{lacunas}- nota: x\n")

    def preparar_piloto(self, fase="aguardando-contrato", rodada="00", contrato="contract-r3.md", extra="",
                        notas="", decisoes=""):
        self.gravar_execucao(fase=fase, rodada=rodada, contrato=contrato, extra="- autodrive: sim\n" + extra,
                             notas=f"- {T2} planejador: pedido de novo (mecânico)\n- {T0} planejador: pedido de novo "
                                   f"(mecânico)\n{notas}\n## Decisões\n- {T1} ajuste final: \"Rever o contrato\"\n"
                                   f"{decisoes}")
        (self.run_dir / "piloto.md").write_text(
            "# Piloto PROJ-1 x\n| ISO | etapa | evento | decisão | detalhe | ref |\n|---|---|---|---|---|---|\n"
            f"| {T0} | contrato | relatorio | - | r1 | contract-r1.md |\n"
            f"| {T0} | revisao | relatorio | APROVA | - | review-01.md |\n"
            f"| {T2} | contrato | relatorio | - | r2 | contract-r2.md |\n"
            f"| {T2} | contrato | relatorio | PRONTO | - | contract-r2-critica.md |\n"
            f"| {T3} | contrato | relatorio | - | r3 | contract-r3.md |\n"
            f"| {T3} | qa | gate | Aumentar para 10 | - | piloto-01.md |\n")
        for nome in ("piloto-01.md", "piloto-02.md"):
            (self.run_dir / nome).write_text("# Piloto\n")

    def test_montar_piloto_contrato_leva_lacunas_contadores_e_literais(self):
        self.preparar_piloto()
        self.gravar_contrato(lacunas="- lacuna resolvida: D1, cor do check (leitura adotada: verde; motivo: humano)\n"
                                     "- lacuna resolvida: teto de altura (leitura adotada: 0,8; motivo: base)\n"
                                     "- lacuna aberta: ícone do filtro sem fonte\n")
        for nome in ("contract-r3-critica.md", "contract-r3-critica-retry.md"):
            (self.run_dir / nome).write_text("# Crítica contract-r3\n")
        feito = self.montar("Piloto", "--gate", "contrato")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"envie: {(self.run_dir / 'pedidos' / 'piloto-03.md').resolve()}", feito.stdout)
        texto = self.pedido("piloto-03.md")
        politica = AUTODRIVE.split("## Política por gate\n\n", 1)[1].split("\n\n", 1)[0]
        linha = re.search(r"^\| `contrato` \|[^\n]*", AUTODRIVE, re.M).group(0)
        teto = re.search(r"^- No máximo 3 revisões de contrato[^\n]*", AUTODRIVE, re.M).group(0)
        resposta = re.search(r"literalmente: \"(Você responde no lugar do humano[^\"]*)\"", AUTODRIVE).group(1)
        for trecho in ("papel: Piloto\n", f"diretório: {self.run_dir}\n", f"saída: {self.run_dir / 'piloto-03.md'}\n",
                       "fase: aguardando-contrato\n", str(self.run_dir / "run.md"), str(self.run_dir / "contract-r3.md"),
                       str(self.run_dir / "ticket.md"), str(self.run_dir / "contract-r3-critica-retry.md"),
                       "Aprovar; Ajustar", "Falha", politica, linha, teto, resposta,
                       f"desde o último `ajuste final` ({T1})", "revisões de contrato: 2 (contract-r2, contract-r3)",
                       "gates `planejador`: 1", "com o arquivo de cada uma):\nnenhuma", "3 ao todo",
                       "- 10: lacuna resolvida: D1, cor do check\n", "- 11: lacuna resolvida: teto de altura\n",
                       "- 12: lacuna aberta: ícone do filtro sem fonte\n", "Modelo de `piloto-NN.md`", "## Achados\n"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        for fora in (str(self.run_dir / "contract-r3-critica.md"), "Encerrar;", "No máximo 3 revisões de código",
                     "leitura adotada: verde", "{{"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)
        self.assertIn("pedido piloto-03: request.py 0", (self.run_dir / "run.md").read_text())

    def test_montar_piloto_review_tem_catalogo_fixo_e_tetos_de_codigo(self):
        self.preparar_piloto(fase="aguardando-decisao", rodada="02",
                             extra="- próxima ação: decidir achados de review-02\n")
        self.gravar_contrato()
        (self.run_dir / "review-02.md").write_text("# Revisão 02\n")
        with (self.run_dir / "piloto.md").open("a") as diario:
            diario.write(f"| {T3} | revisao | relatorio | PEDE-MUDANÇAS | - | review-02.md |\n")
        feito = self.montar("Piloto", "--gate", "review-02")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("piloto-03.md")
        for trecho in ("Corrigir uma seleção (`resposta:` com os ids, ex.: `corrigir F1 F2`); Aprovar sem correções; Falha",
                       str(self.run_dir / "review-02.md"), re.search(r"^\| `review-NN` \|[^\n]*", AUTODRIVE, re.M).group(0),
                       "- No máximo 3 revisões de código", "- No máximo uma rodada de correção só de `menor`",
                       "revisões de código: 1 (review-02)", "aumentos de limite: 1"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        catalogo = texto.split("Catálogo de opções", 1)[1].split("\n", 1)[0]
        self.assertNotIn("Corrigir todos os bloqueantes", catalogo)
        self.assertNotIn("Encerrar", catalogo)
        for fora in ("- No máximo 3 revisões de contrato", "ao todo"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)

    def test_montar_piloto_decisao_so_oferece_errata_com_pass_formal(self):
        self.preparar_piloto(fase="aguardando-decisao", rodada="02")
        self.gravar_contrato()
        (self.run_dir / "round-02-build.md").write_text("# Build\n## Limitações\n-\n")
        (self.run_dir / "round-02-qa.md").write_text(
            "# QA\n- veredito: PASS\n## Observações\n- premissa desmentida: R2 diz fundo nil; mede alpha 0\n")
        feito = self.montar("Piloto", "--gate", "decisao")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("piloto-03.md")
        for trecho in ("Orientar (detalhe pela resposta livre); Rever o contrato; Falha",
                       "round-02-qa.md: premissa desmentida: R2 diz fundo nil; mede alpha 0",
                       str(self.run_dir / "round-02-qa.md"), "- A regra da skill de duas tentativas"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertNotIn("Registrar errata", texto.split("Linha do gate", 1)[0])
        self.assertNotIn(str(self.run_dir / "round-02-build.md"), texto)
        for notas, errata in ((f"- {T3} qa r02: rounds.py qa 0, PASS formal (E1-E20)\n", True),
                              (f"- {T2} qa r02: rounds.py qa 0, PASS formal\n- {T3} qa r02: rounds.py qa 1, FAIL\n", False),
                              (f"- {T3} qa r01: rounds.py qa 0, PASS formal\n", False)):
            with self.subTest(notas=notas):
                self.preparar_piloto(fase="aguardando-decisao", rodada="02", notas=notas)
                self.assertEqual(self.montar("Piloto", "--gate", "decisao").returncode, 0)
                (self.assertIn if errata else self.assertNotIn)(
                    "Rever o contrato; Registrar errata (só com `PASS` formal e sem gate canônico vermelho); Falha", self.pedido("piloto-03.md"))

    def test_montar_piloto_limite_soma_cinco_e_leva_as_duas_ultimas_rodadas(self):
        self.preparar_piloto(fase="aguardando-decisao", rodada="05",
                             extra="- próxima ação: limite de 5 rodadas atingido\n")
        self.gravar_contrato()
        for nome in ("round-03-qa.md", "round-04-qa.md", "round-05-qa.md", "round-05-qa-reask.md"):
            (self.run_dir / nome).write_text("# QA\n")
        feito = self.montar("Piloto", "--gate", "limite")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("piloto-03.md")
        self.assertIn("Aumentar para 10; Rever o contrato; Falha", texto)
        self.assertIn("- Rodadas:", texto)
        for nome, dentro in (("round-05-qa-reask.md", True), ("round-04-qa.md", True), ("round-05-qa.md", False),
                             ("round-03-qa.md", False)):
            with self.subTest(nome=nome):
                (self.assertIn if dentro else self.assertNotIn)(str(self.run_dir / nome), texto)

    def test_montar_piloto_exige_gate_valido(self):
        self.preparar_piloto()
        self.gravar_contrato()
        for opcoes, codigo, mensagem in (((), 2, "--gate"), (("--gate", "final"), 2, "gate fora do Piloto"),
                                         (("--gate", "review-01"), 1, "review-01")):
            with self.subTest(opcoes=opcoes):
                feito = self.montar("Piloto", *opcoes)
                self.assertEqual(feito.returncode, codigo, feito.stdout + feito.stderr)
                self.assertIn(mensagem, feito.stdout + feito.stderr)
        self.preparar_qa()
        feito = self.montar("QA", "--gate", "contrato")
        self.assertEqual(feito.returncode, 2)
        self.assertIn("--gate só vale para o Piloto", feito.stderr)

    def test_montar_piloto_retry_ao_mesmo_worker_usa_o_proximo_arquivo(self):
        self.preparar_piloto()
        self.gravar_contrato()
        feito = self.montar("Piloto", "--gate", "contrato", "--variante", "retry", nota="## Lacunas cobre 1 de 3\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("piloto-03.md")
        self.assertIn(f"saída: {self.run_dir / 'piloto-03.md'}", texto)
        self.assertIn("## Lacunas cobre 1 de 3", texto)
        self.assertNotIn("Política", texto)

    def test_montar_critico_leva_base_literal_e_modelo_do_skill(self):
        self.gravar_execucao(fase="critica", rodada="00", contrato="contract-r2.md")
        self.gravar_contrato(n=2)
        (self.run_dir / "design").mkdir()
        feito = self.montar("Crítico")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("critico-r2.md")
        for trecho in ("papel: Crítico\n", "fase: critica\n", f"diretório: {self.run_dir}\n",
                       f"saída: {self.run_dir / 'contract-r2-critica.md'}\n", str(self.run_dir / "ticket.md"),
                       str(self.run_dir / "contract-r2.md"), str(self.run_dir / "design"),
                       f"git -C {self.worktree} show {self.head}:<caminho>` para qualquer arquivo, a começar por `AGENTS.md`",
                       "Você só lê: não edita, não faz commit e não executa build nem testes.",
                       "# Crítica contract-r2\n", f"- execução: {RUN_ID}\n", "| Id | Tipo | Severidade | Onde | Fonte |",
                       "`veredito` é `PRONTO` ou `AJUSTAR`", "O shell dos seus comandos é zsh"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertNotIn("{{", texto)
        feito = self.montar("Crítico", "--variante", "retry", nota="falta ## Compreensão\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        retry = self.pedido("critico-r2-retry.md")
        self.assertIn(f"saída: {self.run_dir / 'contract-r2-critica-retry.md'}", retry)
        self.assertIn("falta ## Compreensão", retry)

    def test_montar_piloto_recusa_contrato_com_caminho_sensivel(self):
        self.preparar_piloto()
        self.gravar_contrato()
        projeto = self.run_dir / "projeto.md"
        projeto.write_text(projeto.read_text().replace("- testes_caminhos:", "- caminhos_sensíveis: A.swift\n- testes_caminhos:"))
        feito = self.montar("Piloto", "--gate", "contrato")
        self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
        self.assertIn("contrato altera caminho sensível (A.swift): o gate contrato é do humano", feito.stdout)
        self.assertFalse((self.run_dir / "pedidos" / "piloto-03.md").exists())
        # só o gate do contrato muda de dono
        self.preparar_piloto(fase="aguardando-decisao", rodada="02")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n- veredito: FAIL\n")
        feito = self.montar("Piloto", "--gate", "decisao")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)

    def preparar_revisor(self, nn="01", escopo="completa", decisoes="", autorizacao=True, notas=None):
        extra = (f"- último commit validado: {self.head}\n- próxima ação: aguardar Revisor review-{nn} ({escopo})\n"
                 "- autodrive: sim\n")
        self.gravar_execucao(fase="revisao", rodada="02", contrato="contract-r3.md", extra=extra,
                             notas=f"{f'- {T3} gate r02: 0' if notas is None else notas}\n\n## Decisões\n{decisoes}")
        self.evidencia_do_gate("02")
        self.gravar_contrato()
        if not autorizacao:
            perfil = self.run_dir / "projeto.md"
            perfil.write_text(perfil.read_text().replace("- autorizacao_execucao: contrato\n", ""))

    def test_montar_revisor_recusa_log_do_gate_de_outro_commit(self):
        self.preparar_revisor()
        log = self.run_dir / "evidence" / "r02-gate-orquestrador.txt"
        for texto in (f"commit: {'a' * 40}\n$ make verify\n", None):
            with self.subTest(texto=texto):
                log.write_text(texto) if texto else log.unlink()
                feito = self.montar("Revisor")
                self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
                self.assertIn("log do gate r02 não é do último commit validado: rode step.py gate", feito.stdout)

    def test_montar_revisor_completo_leva_lentes_literais_e_modelo(self):
        self.preparar_revisor()
        (self.run_dir / "design").mkdir()
        feito = self.montar("Revisor")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("revisor-01.md")
        literais = re.findall(r"literalmente: \"([^\"]+)\"", REVISAO.split("\n3. ", 1)[1].split("\n4. ", 1)[0])
        self.assertEqual(len(literais), 6)
        for trecho in ("papel: Revisor\n", f"diretório: {self.worktree}\n", f"commit: {self.head}\n",
                       f"saída: {self.run_dir / 'review-01.md'}\n", f"{self.head}..{self.head}",
                       str(self.run_dir / "contract-r3.md"), str(self.run_dir / "ticket.md"), str(self.run_dir / "design"),
                       str(self.run_dir / "evidence" / "r02-gate-orquestrador.txt"), "r02-gate-xcresult-1.json",
                       "aderência ao contrato", "o teste novo roda no `gate_canônico`", *literais,
                       "# Revisão 01\n", f"- execução: {RUN_ID}\n", "- revisão: 01\n", f"- commit: {self.head}\n",
                       "| Id | Severidade | Local | Achado | Sugestão |"):
            with self.subTest(trecho=trecho[:60]):
                self.assertIn(trecho, texto)
        for fora in ("- escopo:", "Esta é uma revisão de correção", "correção rápida", "{{"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)
        self.preparar_revisor(autorizacao=False)
        self.assertEqual(self.montar("Revisor").returncode, 0)
        self.assertNotIn(literais[-1], self.pedido("revisor-01.md"))

    def test_montar_revisor_aponta_a_correcao_rapida_que_o_qa_nao_validou(self):
        self.preparar_revisor(notas=f"- {T2} correção rápida r01: {'c' * 40}..{'d' * 40}\n"
                                    f"- {T3} gate r02: 0\n- {T3} correção rápida r02: {'a' * 40}..{self.head}")
        self.assertEqual(self.montar("Revisor").returncode, 0)
        texto = self.pedido("revisor-01.md")
        self.assertIn(f"`{'a' * 40}..{self.head}`", texto)
        self.assertIn("sem nova validação do QA", texto)
        self.assertNotIn("c" * 40, texto)

    def commitar(self, arquivos):
        """Grava (ou apaga, com `None`) cada arquivo na worktree, faz o commit e devolve o SHA."""
        for nome, texto in arquivos.items():
            caminho = self.worktree / nome
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.unlink() if texto is None else caminho.write_text(texto)
        for args in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")):
            subprocess.run(["git", "-C", str(self.worktree), *args], check=True, capture_output=True)
        return subprocess.run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"], check=True, capture_output=True,
                              text=True).stdout.strip()

    def test_montar_revisor_lista_os_testes_existentes_alterados(self):
        base = self.commitar({"AppTests/PrazoTests.swift": "a\n", "AppTests/Ação Tests.swift": "a\n",
                              "AppTests/VelhoTests.swift": "a\n", "AppTests/IntactoTests.swift": "a\n", "A.swift": "a\n"})
        meio = self.commitar({"AppTests/PrazoTests.swift": "b\n", "AppTests/VelhoTests.swift": None,
                              "AppTests/NovoTests.swift": "a\n", "A.swift": "b\n"})
        self.head = self.commitar({"AppTests/Ação Tests.swift": "b\n", "AppTests/NovoTests.swift": "b\n"})
        self.preparar_revisor()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(f"- base: main @ {self.head}", f"- base: main @ {base}"))
        feito = self.montar("Revisor")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("revisor-01.md")
        self.assertIn("já existiam e mudaram neste intervalo: `AppTests/Ação Tests.swift`, `AppTests/PrazoTests.swift`, "
                      "`AppTests/VelhoTests.swift` (apagado).", texto)
        for fora in ("NovoTests", "IntactoTests", "`A.swift`", "{{"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)
        # Na revisão de correção, o intervalo parte do commit da revisão anterior
        (self.run_dir / "review-01.md").write_text(
            f"# Revisão 01\n- commit: {meio}\n- veredito: PEDE-MUDANÇAS\n\n| Id | Severidade | Local | Achado | Sugestão |\n"
            "|---|---|---|---|---|\n| F1 | menor | A.swift:1 | erro | troca |\n")
        self.preparar_revisor(nn="02", escopo="correção review-01",
                              decisoes=f"- {T1} ajuste review-01 (piloto): \"corrigir F1\"\n")
        feito = self.montar("Revisor")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("revisor-02.md")
        self.assertIn("mudaram neste intervalo: `AppTests/Ação Tests.swift`, `AppTests/NovoTests.swift`.", texto)
        self.assertNotIn("PrazoTests", texto)

    def test_montar_revisor_sem_teste_existente_alterado_omite_o_aviso(self):
        base = self.head
        self.head = self.commitar({"AppTests/NovoTests.swift": "a\n", "A.swift": "b\n"})
        self.preparar_revisor()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(f"- base: main @ {self.head}", f"- base: main @ {base}"))
        self.assertEqual(self.montar("Revisor").returncode, 0)
        self.assertNotIn("já existiam e mudaram", self.pedido("revisor-01.md"))

    def test_montar_revisor_com_intervalo_invalido_sai_1(self):
        self.preparar_revisor()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(f"- base: main @ {self.head}", f"- base: main @ {'a' * 40}"))
        feito = self.montar("Revisor")
        self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
        self.assertIn(f"git diff falhou no intervalo {'a' * 40}..{self.head}", feito.stdout)

    def test_montar_revisor_sem_gate_verde_sai_1(self):
        for notas in ("", f"- {T3} gate r01: 0", f"- {T2} gate r02: 0\n- {T3} gate r02: 2"):
            with self.subTest(notas=notas):
                self.preparar_revisor(notas=notas)
                feito = self.montar("Revisor")
                self.assertEqual(feito.returncode, 1)
                self.assertIn("gate r02 sem código 0: rode step.py gate", feito.stdout)

    def test_montar_piloto_decisao_com_gate_vermelho_leva_o_log_e_nao_oferece_errata(self):
        self.preparar_piloto(fase="aguardando-decisao", rodada="02",
                             notas=f"- {T2} qa r02: rounds.py PASS formal\n- {T3} gate r02: 2\n")
        self.gravar_contrato()
        self.evidencia_do_gate("02")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n- veredito: PASS\n")
        self.insumos.mkdir(parents=True, exist_ok=True)
        (self.insumos / "gate-r02-correcao-1.md").write_text("- commit: -\n")
        self.assertEqual(self.montar("Piloto", "--gate", "decisao").returncode, 0)
        texto = self.pedido("piloto-03.md")
        self.assertIn(str(self.run_dir / "evidence" / "r02-gate-orquestrador.txt"), texto)
        self.assertIn(str(self.insumos / "gate-r02-correcao-1.md"), texto)
        self.assertNotIn("Registrar errata", texto.split("Linha do gate", 1)[0])

    def test_montar_revisor_de_correcao_leva_so_os_achados_selecionados(self):
        tabela = ("| Id | Severidade | Local | Achado | Sugestão |\n|---|---|---|---|---|\n"
                  "| F1 | bloqueante | A.swift:1 | erro um | troca um |\n| F2 | menor | A.swift:2 | erro dois | troca dois |\n"
                  "| F3 | menor | A.swift:3 | erro três | troca três |\n")
        anterior, self.head = self.head, self.commitar({"A.swift": "b\n"})
        (self.run_dir / "review-01.md").write_text(f"# Revisão 01\n- commit: {anterior}\n- veredito: PEDE-MUDANÇAS\n\n{tabela}")
        correcao = re.search(r"literalmente: \"(Esta é uma revisão de correção[^\"]+)\"", REVISAO).group(1)
        for resposta, ficam, saem in (("corrigir F1 F3", ("F1", "F3"), ("F2",)),
                                      ("Corrigir todos os bloqueantes", ("F1",), ("F2", "F3"))):
            with self.subTest(resposta=resposta):
                self.preparar_revisor(nn="02", escopo="correção review-01",
                                      decisoes=f"- {T1} ajuste review-01 (piloto): \"{resposta}\"\n")
                feito = self.montar("Revisor")
                self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
                texto = self.pedido("revisor-02.md")
                self.assertIn(f"{anterior}..{self.head}", texto)
                self.assertIn(correcao.replace("review-MM", "review-01"), texto)
                self.assertIn("- escopo: correção review-01\n", texto)
                for f in ficam:
                    self.assertIn(f"| {f} |", texto)
                for f in saem:
                    self.assertNotIn(f"| {f} |", texto)

    def test_montar_revisor_sem_registro_da_revisao_sai_1(self):
        self.preparar_revisor()
        run = self.run_dir / "run.md"
        run.write_text(re.sub(r"- próxima ação: [^\n]*\n", "", run.read_text()))
        feito = self.montar("Revisor")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("aguardar Revisor review-NN", feito.stdout)

    def test_conferir_recusa_saida_e_commit_errados_dos_leitores(self):
        self.preparar_revisor()
        self.assertEqual(self.montar("Revisor").returncode, 0)
        arquivo = self.run_dir / "pedidos" / "revisor-01.md"
        texto = arquivo.read_text().replace(f"commit: {self.head}\n", f"commit: {'b' * 40}\n", 1)
        self.assertTrue(any(p.startswith("commit:") for p in request.conferir(self.run_dir, texto, arquivo)))
        self.gravar_execucao(fase="critica", rodada="00", contrato="contract-r2.md")
        self.gravar_contrato(n=2)
        self.assertEqual(self.montar("Crítico").returncode, 0)
        arquivo = self.run_dir / "pedidos" / "critico-r2.md"
        texto = arquivo.read_text().replace("contract-r2-critica.md", "contract-r1-critica.md")
        self.assertTrue(any(p.startswith("saída:") for p in request.conferir(self.run_dir, texto, arquivo)))
        self.preparar_piloto()
        self.gravar_contrato()
        self.assertEqual(self.montar("Piloto", "--gate", "contrato").returncode, 0)
        arquivo = self.run_dir / "pedidos" / "piloto-03.md"
        texto = arquivo.read_text().replace("piloto-03.md", "piloto-02.md")
        self.assertTrue(any(p.startswith("saída:") for p in request.conferir(self.run_dir, texto, arquivo)))


    def commitar_na_base(self, arquivos: dict[str, str]) -> str:
        """Grava os arquivos na base (o repositório da execução), commita e registra o novo SHA em `run.md`."""
        ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        for nome, texto in arquivos.items():
            (self.worktree / nome).parent.mkdir(parents=True, exist_ok=True)
            (self.worktree / nome).write_text(texto)
        for args in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "ontologia")):
            subprocess.run(["git", "-C", str(self.worktree), *args], check=True, capture_output=True, env=ambiente)
        self.head = subprocess.run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"], check=True, env=ambiente,
                                   capture_output=True, text=True).stdout.strip()
        return self.head

    def pedidos_do_indice(self) -> dict[str, str]:
        MontarTest.preparar_planejador(self)
        self.assertEqual(self.montar("Planejador").returncode, 0)
        self.gravar_execucao(fase="critica", rodada="00", contrato="contract-r2.md")
        self.gravar_contrato(n=2)
        feito = self.montar("Crítico")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        return {"Planejador": self.pedido("planejador-r1.md"), "Crítico": self.pedido("critico-r2.md")}

    def test_pedido_cita_o_indice_da_base(self):
        novo = '{"indice": "_docs/ddd/state/ontology-index.jsonl", "testes": "AppTests", "dominio": "DomainInvariants"}\n'
        for rotulo, arquivos, indice in (
                ("base com ontologia.json", {"ontologia.json": novo}, "_docs/ddd/state/ontology-index.jsonl"),
                ("indice próprio do produto", {"ontologia.json": '{"indice": "docs/ontologia/indice.jsonl", "testes": "AppTests", "dominio": "Regras"}\n'},
                 "docs/ontologia/indice.jsonl"),
                ("base só com o marcador antigo", {"flows/_quality/ontology-tools.py": "# motor antigo\n"},
                 "_docs/ddd/state/ontology-index.jsonl")):
            with self.subTest(rotulo):
                MontarTest.setUp(self)
                ligar_ontologia(self.run_dir)
                self.commitar_na_base(arquivos)
                for papel, texto in self.pedidos_do_indice().items():
                    self.assertIn(f"git -C {self.worktree} show {self.head}:{indice}`", texto, papel)
                    self.assertNotIn("{{", texto, papel)
                    self.assertIsNone(re.search(r"ontology-index\.json\b", texto), papel)

    def test_pedido_cita_a_pasta_de_regras_da_base(self):
        do_produto = '{"indice": "i.jsonl", "testes": "DemoLegacyTests", "dominio": "DomainInvariants"}\n'
        for rotulo, arquivos, pasta in (
                ("pasta do produto", {"ontologia.json": do_produto}, "DemoLegacyTests/DomainInvariants"),
                ("base sem ontologia.json", {"README.md": "x\n"}, "DemoAppTests/DomainInvariants")):
            with self.subTest(rotulo):
                MontarTest.setUp(self)
                ligar_ontologia(self.run_dir)
                self.commitar_na_base(arquivos)
                for papel, texto in self.pedidos_do_indice().items():
                    self.assertIn(f"grep -i <palavra> {self.head} -- {pasta}`", texto, papel)

    def test_pedido_do_programador_cita_a_pasta_de_regras_da_base(self):
        ligar_ontologia(self.run_dir)
        self.commitar_na_base({"ontologia.json": '{"indice": "i.jsonl", "testes": "DemoLegacyTests", '
                                                 '"dominio": "DomainInvariants"}\n'})
        MontarTest.gravar_execucao(self)
        MontarTest.gravar_contrato(self, ontologia="- cria: x1")
        feito = self.montar()
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn("em `DemoLegacyTests/DomainInvariants/<BC>/`, seguido de", self.pedido())

    def test_pasta_de_regras_sem_testes_ou_dominio_falha_citando_o_campo_e_o_sha(self):
        for campo, texto in (("testes", '{"indice": "i.jsonl", "dominio": "D"}\n'),
                             ("dominio", '{"indice": "i.jsonl", "testes": "T", "dominio": ""}\n')):
            with self.subTest(campo):
                MontarTest.setUp(self)
                sha = self.commitar_na_base({"ontologia.json": texto})
                with self.assertRaises(assemble.Falta) as erro:
                    assemble.dominio_da_ontologia(str(self.worktree), sha)
                self.assertIn(f"`{campo}`", str(erro.exception))
                self.assertIn(sha, str(erro.exception))

    def test_pedido_do_planejador_cobre_o_indice_da_base_na_conferencia_do_contrato(self):
        for rotulo, arquivos, indice in (
                ("indice próprio do produto", {"ontologia.json": '{"indice": "docs/ontologia/indice.jsonl", "testes": "AppTests", "dominio": "Regras"}\n'},
                 "docs/ontologia/indice.jsonl"),
                ("base sem ontologia.json", {}, "_docs/ddd/state/ontology-index.jsonl")):
            with self.subTest(rotulo):
                MontarTest.setUp(self)
                ligar_ontologia(self.run_dir)
                self.commitar_na_base(arquivos or {"README.md": "x\n"})
                MontarTest.preparar_planejador(self)
                self.assertEqual(self.montar("Planejador").returncode, 0)
                self.assertIn(f"`## Arquivos` cobre `{indice}` (mais", self.pedido("planejador-r1.md"))

    def test_indice_da_ontologia_com_ontologia_json_quebrado_falha_citando_arquivo_e_sha(self):
        for rotulo, texto in (("json ilegível", "{não é json"), ("sem indice", '{"nome": "x"}\n'),
                              ("indice vazio", '{"indice": ""}\n'), ("indice que não é texto", '{"indice": 3}\n'),
                              ("json que não é objeto", "[]\n")):
            with self.subTest(rotulo):
                MontarTest.setUp(self)
                ligar_ontologia(self.run_dir)
                sha = self.commitar_na_base({"ontologia.json": texto})
                with self.assertRaises(assemble.Falta) as erro:
                    assemble.indice_da_ontologia(str(self.worktree), sha)
                self.assertIn("ontologia.json", str(erro.exception))
                self.assertIn(sha, str(erro.exception))
                MontarTest.preparar_planejador(self)
                feito = self.montar("Planejador")
                self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
                self.assertIn(sha, feito.stdout)
                self.assertFalse((self.run_dir / "pedidos" / "planejador-r1.md").exists())

    def test_indice_da_ontologia_com_ontologia_json_fora_de_utf8_falha_citando_arquivo_e_sha(self):
        (self.worktree / "ontologia.json").write_bytes(b'{"indice": "\xff"}')
        sha = self.commitar_na_base({})
        with self.assertRaises(assemble.Falta) as erro:
            assemble.indice_da_ontologia(str(self.worktree), sha)
        self.assertIn("ontologia.json", str(erro.exception))
        self.assertIn(sha, str(erro.exception))

    def test_indice_da_ontologia_com_base_ilegivel_falha_em_vez_de_cair_no_caminho_padrao(self):
        ligar_ontologia(self.run_dir)
        self.commitar_na_base({"ontologia.json": '{"indice": "docs/outro.jsonl"}\n'})
        ausente = "0" * 40
        for rotulo, repo, sha in (("SHA ausente do repositório", str(self.worktree), ausente),
                                  ("repositório inexistente", str(self.worktree / "nao-existe"), self.head)):
            with self.subTest(rotulo):
                with self.assertRaises(assemble.Falta) as erro:
                    assemble.indice_da_ontologia(repo, sha)
                self.assertIn(sha, str(erro.exception))
        MontarTest.preparar_planejador(self)
        run_md = self.run_dir / "run.md"
        run_md.write_text(run_md.read_text().replace(self.head, ausente))
        feito = self.montar("Planejador")
        self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
        self.assertIn(ausente, feito.stdout)
        self.assertFalse((self.run_dir / "pedidos" / "planejador-r1.md").exists())

    def test_indice_da_ontologia_nao_olha_o_checkout(self):
        base = self.commitar_na_base({"README.md": "x\n"})
        (self.worktree / "ontologia.json").write_text('{"indice": "docs/outro.jsonl"}\n')
        self.assertEqual(assemble.indice_da_ontologia(str(self.worktree), base), "_docs/ddd/state/ontology-index.jsonl")

if __name__ == "__main__":
    unittest.main()
