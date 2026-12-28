"""Conferência do pedido ao Developer e ao QA contra o `run.md` (`scripts/request.py`)."""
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
        self.insumos = raiz / "wt" / f".fire-inputs-{RUN_ID}"
        self.gravar_run(fase="build")

    def gravar_run(self, fase: str, autorizacao: bool = True):
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- run: {RUN_ID}\n- phase: {fase}\n- round: 01\n"
            f"- contract: contract-r1.md\n- worktree: {self.worktree}\n\n## Notes\n"
            f"- 2026-11-13T19:07:28Z roots: FIRE_OUT={self.run_dir.parents[1]} "
            f"FIRE_WORKTREE_ROOT={self.worktree.parent}\n")
        (self.run_dir / "project.md").write_text(
            "- name: proj\n" + ("- execution_authorization: contract\n" if autorizacao else ""))

    def programador(self, **troca) -> str:
        saida = troca.pop("saida", self.insumos / "round-01-build.md")
        campos = {"role": "Developer", "run": RUN_ID, "phase": "build", "round": "01",
                  "contract": "contract-r1.md", "directory": str(self.worktree), "output": str(saida),
                  "criteria": f"relatório gravado; depois responda FIRE-DONE {saida} ou FIRE-BLOCKED {saida}"}
        campos.update(troca)
        cabecalho = "\n".join(f"{k}: {v}" for k, v in campos.items() if v is not None)
        return (f"{cabecalho}\n\nImplemente o ticket. {request.TRABALHE_SO}\n\n"
                f"{request.AUTORIZACAO['Developer']}\n\n# Build round 01\n- contract: contract-r1.md\n")

    def qa(self, **troca) -> str:
        saida = troca.pop("saida", self.run_dir / "round-01-qa.md")
        campos = {"role": "QA", "run": RUN_ID, "phase": "qa", "round": "01",
                  "contract": "contract-r1.md", "directory": str(self.worktree), "output": str(saida),
                  "commit": self.head, "criteria": f"depois responda FIRE-DONE {saida}"}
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
        run.write_text(run.read_text().replace("- round: 01", "- round: 02"))
        nome = "build" if papel == "Developer" else "qa"
        (self.run_dir / f"round-01-{nome}.md").write_text(
            "# R\n## Obstacles\n- make test-ui não aceita RESULT_BUNDLE → erro; workaround: x\n")
        return "make test-ui não aceita RESULT_BUNDLE → erro; workaround: x"

    def test_pedido_sem_o_obstaculo_anterior_e_acusado_e_com_ele_passa(self):
        linha = self.rodada_02_com_obstaculo("Developer")
        saida = self.insumos / "round-02-build.md"
        sem = self.programador(round="02", saida=saida, criteria=f"FIRE-DONE {saida}")
        problemas = request.conferir(self.run_dir, sem)
        self.assertEqual(problemas, [f"falta o obstáculo de rodada anterior: {linha}"])
        self.assertEqual(request.conferir(self.run_dir, sem + f"\nTropeços: {linha}\n"), [])

    def test_retry_nao_exige_o_obstaculo(self):
        self.rodada_02_com_obstaculo("Developer")
        saida = self.insumos / "round-02-build-retry.md"
        retry = self.programador(round="02", saida=saida, criteria=f"FIRE-DONE {saida}")
        self.assertEqual(request.conferir(self.run_dir, retry), [])

    def test_reask_nao_exige_o_obstaculo(self):
        self.gravar_run(fase="qa")
        self.rodada_02_com_obstaculo("QA")
        saida = self.run_dir / "round-02-qa-reask.md"
        reask = self.qa(round="02", saida=saida, criteria=f"FIRE-DONE {saida}")
        self.assertEqual(request.conferir(self.run_dir, reask), [])

    def test_linha_que_o_pedido_recusaria_nao_trava_e_e_contada(self):
        recusadas = ["cita contract-r2.md → x", "placeholder {DEVICE} → y",
                     "pasta .fire-inputs-20260101T000000Z → z", "None today."]
        for papel in ("Developer", "QA"):
            nome = "build" if papel == "Developer" else "qa"
            run = self.run_dir / "run.md"
            run.write_text(run.read_text().replace("- round: 01", "- round: 02"))
            (self.run_dir / f"round-01-{nome}.md").write_text(
                "# R\n## Obstacles\n" + "".join(f"- {l}\n" for l in [*recusadas, "make ok → ok"]))
            linhas, descartadas = request.obstaculos(self.run_dir, papel, request.ler_run(self.run_dir)[0])
            self.assertEqual((linhas, descartadas), (["make ok → ok"], 3), papel)
            saida = (self.insumos / "round-02-build.md") if papel == "Developer" else self.run_dir / "round-02-qa.md"
            if papel == "QA":
                self.gravar_run(fase="qa")
                run.write_text(run.read_text().replace("- round: 01", "- round: 02"))
            texto = (self.programador if papel == "Developer" else self.qa)(
                round="02", saida=saida, criteria=f"FIRE-DONE {saida}") + "\nmake ok → ok\n"
            self.assertEqual(request.conferir(self.run_dir, texto), [], papel)

    def test_relatorio_anterior_fora_de_utf8_sai_com_2(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- round: 01", "- round: 02"))
        (self.run_dir / "round-01-build.md").write_bytes(b"# R\n## Obst\xc3\xa1culos\n- \xff\xfe\n")
        arquivo = self.run_dir / "requests" / "developer-r02.md"
        arquivo.parent.mkdir()
        saida = self.insumos / "round-02-build.md"
        arquivo.write_text(self.programador(round="02", saida=saida, criteria=f"FIRE-DONE {saida}"))
        feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                               capture_output=True, text=True)
        self.assertEqual(feito.returncode, 2, feito.stderr)
        self.assertIn("fora de UTF-8", feito.stderr)
        self.assertNotIn("Traceback", feito.stderr)

    def test_qa_exige_o_obstaculo_de_qa(self):
        self.gravar_run(fase="qa")
        linha = self.rodada_02_com_obstaculo("QA")
        saida = self.run_dir / "round-02-qa.md"
        sem = self.qa(round="02", saida=saida, criteria=f"FIRE-DONE {saida}")
        self.assertEqual(request.conferir(self.run_dir, sem), [f"falta o obstáculo de rodada anterior: {linha}"])
        self.assertEqual(request.conferir(self.run_dir, sem + linha), [])

    def test_rodada_01_nao_exige_obstaculo(self):
        (self.run_dir / "round-01-build.md").write_text("# R\n## Obstacles\n- algo → erro\n")
        self.assertEqual(request.conferir(self.run_dir, self.programador()), [])

    def test_copia_de_outra_execucao_e_recusada(self):
        """O defeito da requalificação PROJ-301: pedido copiado da execução anterior."""
        velho = self.programador(contract="contract-r2.md").replace(RUN_ID, ANTIGO)
        problemas = "\n".join(request.conferir(self.run_dir, velho))
        for trecho in ("run:", "contract: 'contract-r2.md'", "output:",
                       "contrato citado não é o vigente: contract-r2.md", f"caminho de outra execução: {ANTIGO}"):
            self.assertIn(trecho, problemas)

    def test_contrato_antigo_no_texto_livre_e_recusado(self):
        texto = self.programador() + "\n- contract: contract-r2.md\n"
        self.assertEqual(request.conferir(self.run_dir, texto),
                         ["contrato citado não é o vigente: contract-r2.md"])

    def test_fase_diferente_do_run_e_recusada(self):
        self.gravar_run(fase="worktree")
        self.assertEqual(request.conferir(self.run_dir, self.programador()),
                         ["phase: 'build', run.md tem phase 'worktree'"])

    def test_qa_com_commit_diferente_do_head_e_recusado(self):
        self.gravar_run(fase="qa")
        problemas = request.conferir(self.run_dir, self.qa(commit="a" * 40))
        self.assertEqual(len(problemas), 1)
        self.assertTrue(problemas[0].startswith("commit: "))

    def test_campos_ausentes_e_commit_no_programador(self):
        problemas = request.conferir(self.run_dir, self.programador(round=None, commit=self.head))
        self.assertIn("round: ausente", problemas)
        self.assertIn("commit: só o pedido ao QA e ao Reviewer leva commit", problemas)

    def test_programador_nao_recebe_run_dir_nem_placeholder(self):
        texto = self.programador() + f"\nVeja {self.run_dir}/ticket.md e rode make SIMULATOR_DEVICE={{SIMULATOR}} ${{HOME}}\n"
        self.assertEqual(request.conferir(self.run_dir, texto),
                         ["o pedido ao Developer cita o run_dir", "placeholder sem troca: {SIMULATOR}"])

    def test_programador_nao_recebe_id_de_expectations(self):
        (self.run_dir / "contract-r1.md").write_text(
            "# Contract PROJ-1 r1\n## Intent\nCódigo de erro E42 do produto.\n"
            "## Expectations\n- E1: abre\n- E18: ordena\n## Files\n- a.swift\n")
        texto = self.programador() + "\nA ordem da E18 não muda; o erro E42 continua. Veja E1.\n"
        self.assertEqual(request.conferir(self.run_dir, texto),
                         ["o pedido ao Developer cita ID de Expectations: E1, E18"])
        self.assertEqual(request.conferir(self.run_dir, self.programador()), [])

    def test_textos_literais_obrigatorios(self):
        texto = self.programador().replace(request.TRABALHE_SO, "").replace(request.AUTORIZACAO["Developer"], "")
        self.assertEqual(len(request.conferir(self.run_dir, texto)), 2)
        self.gravar_run(fase="build", autorizacao=False)
        self.assertEqual(len(request.conferir(self.run_dir, texto)), 1)

    def test_arquivo_do_pedido_fora_de_pedidos_e_recusado(self):
        """Developer e QA: o arquivo é `<run_dir>/requests/<papel em minúsculas>-rNN.md`, com `-retry`/`-reask`."""
        pedidos = self.run_dir / "requests"
        esperado = pedidos / "developer-r01.md"
        saida = self.insumos / "round-01-build.md"
        self.assertEqual(request.conferir(self.run_dir, self.programador(), esperado), [])
        for errado in (self.run_dir / "pedido.txt", pedidos / "Developer-r01.md", pedidos / "developer-r02.md",
                       pedidos / "qa-r01.md", pedidos / "developer-r01-reask.md",
                       pedidos / "developer-r01-retry.md",
                       self.run_dir / "requests" / "x" / ".." / ".." / "p.md"):
            problemas = request.conferir(self.run_dir, self.programador(), errado)
            self.assertEqual(problemas, [f"file: {str(errado)!r}, esperado {str(esperado)!r} (output: {str(saida)!r})"])
        self.gravar_run(fase="qa")
        self.assertEqual(request.conferir(self.run_dir, self.qa(), pedidos / "qa-r01.md"), [])
        for errado in (pedidos / "developer-r01.md", pedidos / "qa-r01-retry.md", pedidos / "qa-r01-reask.md"):
            self.assertEqual(len(request.conferir(self.run_dir, self.qa(), errado)), 1)

    def test_sufixo_do_arquivo_acompanha_a_saida(self):
        """`-retry`/`-reask` no arquivo se e somente se a `output:` é o relatório refeito."""
        pedidos = self.run_dir / "requests"
        retry = self.programador(saida=self.insumos / "round-01-build-retry.md")
        self.assertEqual(request.conferir(self.run_dir, retry, pedidos / "developer-r01-retry.md"), [])
        problemas = request.conferir(self.run_dir, retry, pedidos / "developer-r01.md")
        self.assertEqual(len(problemas), 1)
        self.assertIn("developer-r01-retry.md", problemas[0])
        self.gravar_run(fase="qa")
        reask = self.qa(saida=str(self.run_dir / "round-01-qa-reask.md"))
        self.assertEqual(request.conferir(self.run_dir, reask, pedidos / "qa-r01-reask.md"), [])
        problemas = request.conferir(self.run_dir, reask, pedidos / "qa-r01.md")
        self.assertEqual(len(problemas), 1)
        self.assertIn("qa-r01-reask.md", problemas[0])

    def test_cli(self):
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        for texto, codigo, saida in ((self.programador(), 0, f"ok\nsend: {self.insumos / 'request-developer-r01.md'}\n"),
                                     (self.programador(phase="qa"), 1, "phase: 'qa', run.md tem phase 'build'\n"),
                                     (self.programador(role="Explorador"), 2, "")):
            arquivo.write_text(texto)
            feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                                   capture_output=True, text=True)
            self.assertEqual((feito.returncode, feito.stdout), (codigo, saida), feito.stderr)

    def test_cli_indica_o_caminho_a_enviar_e_copia_o_do_programador_para_insumos(self):
        """Saída 0 imprime `send: <caminho>`: o Developer recebe a cópia em `<insumos>`, nunca o `run_dir`."""
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        for nome, texto, copia in (
                ("developer-r01.md", self.programador(), self.insumos / "request-developer-r01.md"),
                ("developer-r01-retry.md", self.programador(saida=self.insumos / "round-01-build-retry.md"),
                 self.insumos / "request-developer-r01-retry.md")):
            arquivo = pedidos / nome
            arquivo.write_text(texto)
            feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                                   capture_output=True, text=True)
            self.assertEqual((feito.returncode, feito.stdout), (0, f"ok\nsend: {copia}\n"), feito.stderr)
            self.assertEqual(copia.read_text(), texto)
            self.assertNotIn(str(self.run_dir), str(copia))
        self.gravar_run(fase="qa")
        arquivo = pedidos / "qa-r01.md"
        arquivo.write_text(self.qa())
        feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                               capture_output=True, text=True)
        self.assertEqual((feito.returncode, feito.stdout), (0, f"ok\nsend: {arquivo.resolve()}\n"), feito.stderr)
        self.assertFalse((self.insumos / "pedido-qa-r01.md").exists())

    def test_cli_pedido_recusado_nao_copia(self):
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        arquivo.write_text(self.programador(phase="qa"))
        feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                               capture_output=True, text=True)
        self.assertEqual(feito.returncode, 1)
        self.assertNotIn("send:", feito.stdout)
        self.assertFalse((self.insumos / "request-developer-r01.md").exists())

    def test_cli_recusa_arquivo_fora_de_pedidos_e_outros_papeis_seguem_fora_do_escopo(self):
        fora = self.run_dir.parent / "pedido.txt"
        for texto, codigo in ((self.programador(), 1), (self.programador(role="Explorador"), 2)):
            fora.write_text(texto)
            feito = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(fora)],
                                   capture_output=True, text=True)
            self.assertEqual(feito.returncode, codigo, feito.stderr)
        self.assertIn("papel fora do escopo", feito.stderr)

    def test_completar_saida_troca_so_no_criterio_do_cabecalho(self):
        saida = self.insumos / "round-01-build.md"
        literal = self.programador(criteria="relatório gravado; depois responda FIRE-DONE <saída> ou FIRE-BLOCKED <saída>")
        novo = request.completar_saida(literal)
        self.assertIn(f"criteria: relatório gravado; depois responda FIRE-DONE {saida} ou FIRE-BLOCKED {saida}\n", novo)
        self.assertEqual(request.conferir(self.run_dir, novo), [])
        corpo = request.completar_saida(literal + "\nCite <saída> no relatório.\n")
        self.assertTrue(corpo.endswith("\nCite <saída> no relatório.\n"))
        self.assertNotIn("FIRE-DONE <saída>", corpo)
        for igual in (self.programador(output=None, criteria="FIRE-DONE <saída>"), self.programador()):
            with self.subTest(igual.splitlines()[-1]):
                self.assertEqual(request.completar_saida(igual), igual)

    def test_cli_com_saida_literal_no_criterio_passa_e_regrava_o_arquivo(self):
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        arquivo.write_text(self.programador(criteria="depois responda FIRE-DONE <saída>"))
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = arquivo.read_text()
        self.assertIn(f"criteria: depois responda FIRE-DONE {self.insumos / 'round-01-build.md'}\n", texto)
        self.assertNotIn("<saída>", texto)
        self.assertEqual((self.insumos / "request-developer-r01.md").read_text(), texto)
        self.assertEqual(self.rodar(arquivo).returncode, 0)
        self.assertEqual(arquivo.read_text(), texto)
        notas = re.findall(r"^- \S+ pedido developer-r01: request\.py 0$", (self.run_dir / "run.md").read_text(), re.M)
        self.assertEqual(len(notas), 1)

    def test_cli_recusado_nao_regrava_e_completa_depois_da_correcao(self):
        """Recusado por outro campo, o arquivo fica com `<saída>`, que vale a `output:` corrigida na volta seguinte."""
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        errado = self.insumos / "round-02-build.md"
        original = self.programador(saida=errado, criteria="depois responda FIRE-DONE <saída>")
        arquivo.write_text(original)
        self.assertEqual(self.rodar(arquivo).returncode, 1)
        self.assertEqual(arquivo.read_text(), original)
        arquivo.write_text(original.replace(f"output: {errado}", f"output: {self.insumos / 'round-01-build.md'}"))
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"FIRE-DONE {self.insumos / 'round-01-build.md'}\n", arquivo.read_text())

    def test_cli_criterio_com_outro_caminho_continua_recusado(self):
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        original = self.programador(criteria="depois responda FIRE-DONE /outro/round-01-build.md")
        arquivo.write_text(original)
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 1)
        self.assertIn("criteria: não cita FIRE-DONE com a saída\n", feito.stdout)
        self.assertEqual(arquivo.read_text(), original)

    def sem_literais(self, texto: str, papel: str = "Developer") -> str:
        return texto.replace(request.TRABALHE_SO, "").replace(request.AUTORIZACAO[papel], "")

    def test_completar_literais_acrescenta_o_que_falta(self):
        sem = self.sem_literais(self.programador())
        novo = request.completar_literais(self.run_dir, sem)
        self.assertIn(request.TRABALHE_SO, novo)
        self.assertTrue(novo.endswith(request.AUTORIZACAO["Developer"] + "\n"))
        self.assertEqual(request.conferir(self.run_dir, novo), [])
        self.assertEqual(request.completar_literais(self.run_dir, self.programador()), self.programador())
        planejador = self.sem_literais(self.programador(role="Planner"))
        self.assertEqual(request.completar_literais(self.run_dir, planejador), planejador)
        self.gravar_run(fase="build", autorizacao=False)
        so_trabalhe = request.completar_literais(self.run_dir, sem)
        self.assertIn(request.TRABALHE_SO, so_trabalhe)
        self.assertNotIn(request.AUTORIZACAO["Developer"], so_trabalhe)
        (self.run_dir / "project.md").unlink()
        self.assertEqual(request.completar_literais(self.run_dir, sem), so_trabalhe)

    def test_completar_literais_do_qa_usa_a_autorizacao_do_qa(self):
        self.gravar_run(fase="qa")
        novo = request.completar_literais(self.run_dir, self.sem_literais(self.qa(), "QA"))
        self.assertIn(request.TRABALHE_SO, novo)
        self.assertIn(request.AUTORIZACAO["QA"], novo)
        self.assertNotIn(request.AUTORIZACAO["Developer"], novo)
        self.assertEqual(request.conferir(self.run_dir, novo), [])

    def test_completar_literais_com_parafrase_acrescenta_o_literal(self):
        parafrase = self.programador().replace(request.TRABALHE_SO, "Trabalhe só no diretório da worktree.")
        novo = request.completar_literais(self.run_dir, parafrase)
        self.assertIn(request.TRABALHE_SO, novo)
        self.assertEqual(request.conferir(self.run_dir, novo), [])

    def test_cli_sem_literais_passa_e_regrava_o_arquivo_e_a_copia(self):
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        arquivo.write_text(self.sem_literais(self.programador(criteria="depois responda FIRE-DONE <saída>")))
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = arquivo.read_text()
        for trecho in (request.TRABALHE_SO, request.AUTORIZACAO["Developer"],
                       f"FIRE-DONE {self.insumos / 'round-01-build.md'}\n"):
            self.assertIn(trecho, texto)
        self.assertEqual((self.insumos / "request-developer-r01.md").read_text(), texto)
        self.assertEqual(self.rodar(arquivo).returncode, 0)
        self.assertEqual(arquivo.read_text(), texto)
        notas = re.findall(r"^- \S+ pedido developer-r01: request\.py 0$", (self.run_dir / "run.md").read_text(), re.M)
        self.assertEqual(len(notas), 1)

    def test_cli_sem_literais_recusado_por_outro_campo_nao_altera(self):
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        original = self.sem_literais(self.programador(phase="qa"))
        arquivo.write_text(original)
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 1)
        self.assertEqual(feito.stdout, "phase: 'qa', run.md tem phase 'build'\n")
        self.assertEqual(arquivo.read_text(), original)

    def test_cli_regravado_avisa_o_que_entrou(self):
        """Hosts que enviam o texto do pedido precisam saber que o arquivo mudou."""
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        arquivo.write_text(self.sem_literais(self.programador(criteria="depois responda FIRE-DONE <saída>")))
        copia = self.insumos / "request-developer-r01.md"
        feito = self.rodar(arquivo)
        self.assertEqual(feito.stdout, "regravado com <saída> no critério, parágrafo Trabalhe só em, autorização do "
                                       f"Developer: envie o texto do arquivo como está agora\nok\nsend: {copia}\n",
                         feito.stderr)
        self.assertEqual(self.rodar(arquivo).stdout, f"ok\nsend: {copia}\n")

    def test_autorizacao_de_outro_papel_e_recusada(self):
        self.gravar_run(fase="qa")
        problema = "autorização literal de outro papel: Developer"
        self.assertIn(problema, request.conferir(self.run_dir, self.qa() + f"\n{request.AUTORIZACAO['Developer']}\n"))
        trocada = self.qa().replace(request.AUTORIZACAO["QA"], request.AUTORIZACAO["Developer"])
        self.assertIn(problema, request.conferir(self.run_dir, request.completar_literais(self.run_dir, trocada)))

    def rodar(self, arquivo: Path):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(arquivo)],
                              capture_output=True, text=True)

    def test_cli_aprovado_grava_a_nota_uma_vez(self):
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        arquivo.write_text(self.programador())
        for _ in range(2):
            feito = self.rodar(arquivo)
            self.assertEqual(feito.returncode, 0, feito.stderr)
            self.assertEqual(feito.stdout, f"ok\nsend: {self.insumos / 'request-developer-r01.md'}\n")
        notas = re.findall(r"^- \S+ pedido developer-r01: request\.py 0$", (self.run_dir / "run.md").read_text(), re.M)
        self.assertEqual(len(notas), 1)

    def test_cli_reask_do_qa_usa_o_nome_do_arquivo(self):
        self.gravar_run(fase="qa")
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "qa-r01-reask.md"
        arquivo.write_text(self.qa(saida=self.run_dir / "round-01-qa-reask.md"))
        feito = self.rodar(arquivo)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertRegex((self.run_dir / "run.md").read_text(), r"(?m)^- \S+ pedido qa-r01-reask: request\.py 0$")

    def test_cli_recusado_nao_grava_nota(self):
        pedidos = self.run_dir / "requests"
        pedidos.mkdir()
        arquivo = pedidos / "developer-r01.md"
        for texto, codigo in ((self.programador(phase="qa"), 1), (self.programador(role="Explorador"), 2)):
            arquivo.write_text(texto)
            self.assertEqual(self.rodar(arquivo).returncode, codigo)
        self.assertNotIn("request.py 0", (self.run_dir / "run.md").read_text())

UDID = "14dcf604-d5ef-5fea-ad08-9cd016b0e1b5"
PERFIL = ("- name: proj\n- execution_authorization: contract\n- platform: ios-simulator\n- bug_branch: fix\n"
          "- database_trigger: realm\n- test_paths: *Tests*\n"
          "- test: make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULATOR}'\n"
          "- gate: make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}'\n"
          "\n## Stack\n3. A\n4. B\n")


def ligar_ontologia(run_dir: Path) -> None:
    projeto = run_dir / "project.md"
    projeto.write_text(projeto.read_text().replace("\n- ", "\n- ontology: yes\n- ", 1))


class MontarTest(unittest.TestCase):
    """`request.py assemble`: o pedido inteiro sai do modelo e dos arquivos da execução."""
    gravar_run = PedidoTest.gravar_run

    def setUp(self):
        PedidoTest.setUp(self)
        self.gravar_execucao()
        (self.run_dir / "project.md").write_text(PERFIL)
        (self.run_dir / "environment.md").write_text(
            f"# Environment\n- worktree: {self.worktree}\n- simulator: {UDID} fire-{RUN_ID} rt\n- teardown: pending\n")
        self.gravar_contrato()

    def gravar_execucao(self, fase="build", rodada="01", contrato="contract-r1.md", host="claude-code",
                        notas="", extra=""):
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- run: {RUN_ID}\n- host: {host}\n- phase: {fase}\n- round: {rodada}\n"
            f"- contract: {contrato}\n- worktree: {self.worktree}\n- repository: {self.worktree}\n"
            f"- base: main @ {self.head}\n{extra}\n## Notes\n"
            f"- 2026-11-13T19:07:28Z roots: FIRE_OUT={self.run_dir.parents[1]} "
            f"FIRE_WORKTREE_ROOT={self.worktree.parent}\n{notas}")

    def gravar_contrato(self, nome="contract-r1.md", arquivos="- Sources/A.swift", conhecimento="-", ontologia="-"):
        (self.run_dir / nome).write_text(
            f"# Contract PROJ-1 r1\n## Intent\nPrazo.\n## Expectations\n- E1: mostra o prazo\n"
            f"## Ontology\n{ontologia}\n## Knowledge\n{conhecimento}\n## Files\n{arquivos}\n"
            f"## Decisions and gaps\n- design trigger: none\n")

    def montar(self, papel="Developer", *opcoes, nota=None, shell="/bin/zsh"):
        args = [sys.executable, str(SCRIPT), "assemble", str(self.run_dir), papel, *opcoes]
        if nota is not None:
            args += ["--note", "-"]
        return subprocess.run(args, capture_output=True, text=True, input=nota, env={**os.environ, "SHELL": shell})

    def test_aviso_do_zsh_so_no_zsh(self):
        for shell, avisa in (("/bin/zsh", True), ("/bin/bash", False), ("", False)):
            with self.subTest(shell):
                self.assertEqual(self.montar(shell=shell).returncode, 0)
                self.assertEqual("O shell dos seus comandos é zsh" in self.pedido(), avisa)

    def pedido(self, nome="developer-r01.md") -> str:
        return (self.run_dir / "requests" / nome).read_text()

    def test_montar_programador_preenche_e_passa_na_conferencia(self):
        feito = self.montar()
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"send: {self.insumos / 'request-developer-r01.md'}", feito.stdout)
        texto = self.pedido()
        for trecho in (request.TRABALHE_SO, request.AUTORIZACAO["Developer"], "- Sources/A.swift", "3. A", "4. B",
                       f"id={UDID}", f"name=fire-{RUN_ID}", "O shell dos seus comandos é zsh",
                       "Não envie mensagem a outros workers.", "Escreva o menor código", "# Build round 01"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertIn("Esta é a rodada 01 de até 5;", texto)
        self.assertRegex(texto, r"Não rode o gate canônico \(`[^`]+`\), nem para diagnóstico: o Orchestrator o roda na revisão")
        self.assertIn("não cite o gate em `## Checks`", texto)
        self.assertNotIn("motivo de diagnóstico", texto)
        self.assertNotRegex(texto, r"\n- `make verify[^`]*`\n")
        self.assertNotIn("{{", texto)
        self.assertNotIn(str(self.run_dir), texto)
        self.assertIn("pedido developer-r01: request.py 0", (self.run_dir / "run.md").read_text())

    def test_montar_condicionais_do_contrato(self):
        self.montar()
        texto = self.pedido()
        self.assertNotIn("Documento declarado em `Knowledge`", texto)
        self.assertNotIn("Regra nova ou alterada", texto)
        ligar_ontologia(self.run_dir)
        self.gravar_contrato(conhecimento="- _docs/x.md", arquivos="- Sources/A.swift\n- _docs/x.md",
                             ontologia="- creates: X1")
        self.assertEqual(self.montar().returncode, 0)
        texto = self.pedido()
        self.assertIn("Documento declarado em `Knowledge`", texto)
        self.assertIn("Regra nova ou alterada", texto)

    def test_montar_obstaculos_na_rodada_02(self):
        self.gravar_execucao(rodada="02")
        (self.run_dir / "round-01-build.md").write_text(
            f"# Build round 01\n- run: {RUN_ID}\n## Obstacles\n- make x → erro; workaround: y; source: -\n")
        feito = self.montar()
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("developer-r02.md")
        self.assertIn("Tropeços já registrados nesta execução", texto)
        self.assertIn("- make x → erro; workaround: y; source: -", texto)

    def test_montar_nota_entra_com_titulo(self):
        self.assertEqual(self.montar(nota="Corrija o fuso.\n").returncode, 0)
        self.assertIn("Observações do Orchestrator para este pedido:\n\nCorrija o fuso.", self.pedido())

    def test_montar_nota_com_run_dir_e_recusada_e_arquivo_fica(self):
        feito = self.montar(nota=f"Veja {self.run_dir}/round-01-qa.md\n")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("o pedido ao Developer cita o run_dir", feito.stdout)
        self.assertTrue((self.run_dir / "requests" / "developer-r01.md").is_file())
        self.assertNotIn("request.py 0", (self.run_dir / "run.md").read_text())

    def test_montar_contrato_sem_arquivos_sai_1(self):
        self.gravar_contrato(arquivos="-")
        feito = self.montar()
        self.assertEqual(feito.returncode, 1)
        self.assertIn("contrato sem ## Files", feito.stdout)

    def test_montar_sem_placeholder_de_plataforma(self):
        (self.run_dir / "project.md").write_text(
            "- name: proj\n- platform: jvm-gradle\n- test: ./gradlew test\n"
            "- gate: ./gradlew check\n\n## Stack\n3. A\n4. B\n")
        self.assertEqual(self.montar().returncode, 0)
        self.assertIn("./gradlew test", self.pedido())

    def test_montar_usa_nota_teste_alvo_efetivo(self):
        self.gravar_execucao(notas="- 2026-11-13T19:08:00Z effective test: make t X=1\n")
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
        (evidencias / f"r{rodada}-gate-orchestrator.txt").write_text(f"commit: {self.head}\n$ make verify\nerro: lint\n")
        (evidencias / f"r{rodada}-gate-xcresult-1.json").write_text("{}")

    def preparar_correcao(self, codigo="2"):
        self.gravar_execucao(fase="review", extra=f"- last validated commit: {self.head}\n",
                             notas=f"- 2026-11-13T19:30:00Z gate r01: {codigo}\n" if codigo else "")
        self.evidencia_do_gate()

    def test_montar_correcao_rapida_leva_o_log_sem_citar_o_run_dir(self):
        self.preparar_correcao()
        feito = self.montar("Developer", "--variant", "gate")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"send: {self.insumos / 'request-developer-r01-gate-1.md'}", feito.stdout)
        texto = self.pedido("developer-r01-gate-1.md")
        log = self.insumos / "gate-r01-fix-1.log"
        self.assertIn("erro: lint", log.read_text())
        for trecho in (str(log), f"output: {self.insumos / 'gate-r01-fix-1.md'}\n", "phase: review\n",
                       "não rode o gate inteiro", "Não desligue regra, teste nem verificação para passar",
                       "FIRE-BLOCKED", str(self.insumos / "implementation.md"), f"id={UDID}", request.TRABALHE_SO,
                       request.AUTORIZACAO["Developer"], "O shell dos seus comandos é zsh"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        for fora in (str(self.run_dir), "{{", "# Build round", "Altere só esses caminhos", "de até 5"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)

    def test_montar_correcao_rapida_tem_duas_tentativas_por_rodada(self):
        self.preparar_correcao()
        self.insumos.mkdir(parents=True, exist_ok=True)
        self.assertEqual(self.montar("Developer", "--variant", "gate").returncode, 0)
        self.assertEqual(self.montar("Developer", "--variant", "gate").returncode, 0)  # retomada: a mesma tentativa
        self.assertFalse((self.run_dir / "requests" / "developer-r01-gate-2.md").exists())
        (self.insumos / "gate-r01-fix-1.md").write_text("- commit: x\n")
        self.assertEqual(self.montar("Developer", "--variant", "gate").returncode, 0)
        self.assertIn("gate-r01-fix-2.md", self.pedido("developer-r01-gate-2.md"))
        (self.insumos / "gate-r01-fix-2.md").write_text("- commit: x\n")
        feito = self.montar("Developer", "--variant", "gate")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("duas correções rápidas já feitas em r01", feito.stdout)

    def test_montar_correcao_rapida_exige_gate_vermelho(self):
        for codigo in ("0", None):
            with self.subTest(codigo=codigo):
                self.preparar_correcao(codigo)
                feito = self.montar("Developer", "--variant", "gate")
                self.assertEqual(feito.returncode, 1)
                self.assertIn("gate r01 sem falha registrada", feito.stdout)

    def test_montar_qa_leva_commit_e_proibe_o_gate(self):
        self.preparar_qa()
        feito = self.montar("QA")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"send: {(self.run_dir / 'requests' / 'qa-r01.md').resolve()}", feito.stdout)
        texto = self.pedido("qa-r01.md")
        for trecho in (f"commit: {self.head}", "evidence/r01-",
                       "Não rode o gate canônico: o Orchestrator o roda na revisão.",
                       "suítes existentes que exercitam os arquivos alterados",
                       request.AUTORIZACAO["QA"], "# QA round 01", f"id={UDID}"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        for fora in ("{{", "gate-orchestrator", "log do gate"):
            self.assertNotIn(fora, texto)

    def test_montar_qa_com_classe_na_aparencia_leva_o_formato_das_medidas(self):
        self.preparar_qa()
        self.assertNotIn("fire-measurements/1", (self.montar("QA"), self.pedido("qa-r01.md"))[1])
        contrato = self.run_dir / "contract-r1.md"
        contrato.write_text(contrato.read_text().replace(
            "## Expectations", "## Context\n| mode | element | property | class | value | source |\n"
            "| - | - | - | - | - | - |\n| all | A | height | fixed | 50 | t |\n\n- variants: -\n## Expectations"))
        (self.run_dir / "requests" / "qa-r01.md").unlink()
        feito = self.montar("QA")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("qa-r01.md")
        for trecho in ("fire-measurements/1", f'"commit": "{self.head}"', "evidence/r01-measurements-<variante>.json",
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
        feito = self.montar("QA", "--variant", "reask", nota="defect: a tabela não cita o arquivo de evidência\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("qa-r01-reask.md")
        self.assertIn(f"output: {self.run_dir / 'round-01-qa-reask.md'}", texto)
        self.assertIn("defect: a tabela não cita o arquivo de evidência", texto)
        fora = [linha for linha in texto.splitlines() if not linha.startswith("criteria:")]
        self.assertEqual([l for l in fora if re.search(r"PASS|FAIL|BLOCKED|veredito", l)], [])
        self.assertNotIn("# QA round", texto)

    def test_montar_retry_programador_reduzido(self):
        feito = self.montar("Developer", "--variant", "retry", nota="commit ausente no relatório\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("developer-r01-retry.md")
        self.assertIn(request.TRABALHE_SO, texto)
        self.assertIn("commit ausente no relatório", texto)
        self.assertNotIn("Escreva o menor código", texto)
        self.assertNotIn("# Build round", texto)

    def test_retry_com_a_linha_do_rodada_build_na_nota(self):
        feito = self.montar("Developer", "--variant", "retry", nota="relatório ausente: round-01-build.md\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)

    def test_montar_seguimento_sem_nota_sai_1(self):
        feito = self.montar("Developer", "--variant", "retry")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("nota obrigatória no seguimento", feito.stdout)


    def preparar_planejador(self, tipo="Bug", contrato="contract-r1.md", extra=""):
        self.gravar_execucao(fase="contract", rodada="00", contrato=contrato, extra=extra)
        (self.run_dir / "ticket.md").write_text(f"- source: jira\n- collected: 2026-11-13T19:00:00Z\n- type: {tipo}\n"
                                                "# PROJ-1 Prazo\n## Description\nx\n")

    def test_montar_planejador_literais_e_opcionais_desligados(self):
        self.preparar_planejador()
        feito = self.montar("Planner")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"send: {(self.run_dir / 'requests' / 'planner-r1.md').resolve()}", feito.stdout)
        texto = self.pedido("planner-r1.md")
        for trecho in ("Registre cada requisito uma vez",
                       "realm", "# Contract",
                       f"directory: {self.run_dir}", f"output: {self.run_dir / 'contract-r1.md'}", self.head,
                       "Expectations descreve comportamento observável", "Fora de Expectations, não cite os IDs"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertNotIn(request.TRABALHE_SO, texto)
        self.assertNotIn("{{", texto)
        for desligado in ("ontology", "Ontology", "acervo", "busque lições"):
            self.assertNotIn(desligado, texto)


    def test_montar_planejador_revisao_cita_anterior(self):
        self.preparar_planejador(contrato="contract-r2.md")
        self.no_perfil("- knowledge_command: busca-licoes --limite 5")
        feito = self.montar("Planner", nota="O humano pediu prazo em dias úteis.\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("planner-r2.md")
        self.assertIn(str(self.run_dir / "contract-r1.md"), texto)
        self.assertIn("Mantenha do contrato anterior as linhas `- known risk:`", texto)
        self.assertNotIn("busca-licoes", texto)  # só a r1 consulta o acervo
        feito = self.montar("Planner", nota="Compare com contract-r3.md\n")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("contrato citado não é o vigente: contract-r3.md", feito.stdout)

    def test_montar_planejador_cita_revisao_mais_antiga(self):
        self.preparar_planejador(contrato="contract-r3.md")
        feito = self.montar("Planner", nota="Volte ao texto de contract-r1.md\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        feito = self.montar("Planner", nota="Compare com contract-r4.md\n")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("contrato citado não é o vigente: contract-r4.md", feito.stdout)

    def test_gravar_atomico_troca_por_os_replace(self):
        alvo = self.run_dir / "requests" / "x.md"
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
            arquivo = assemble.montar(self.run_dir, "Developer")
        self.assertIn(arquivo, [Path(c[0][0]) for c in gravar.call_args_list])

    def test_montar_sonda_literal_e_papel(self):
        feito = self.montar("Probe")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"send: {(self.run_dir / 'requests' / 'probe.md').resolve()}", feito.stdout)
        texto = self.pedido("probe.md")
        self.assertTrue(texto.startswith("role: Probe\n"))
        self.assertIn("Execute, sem alterar nem reescrever, `sh ", texto)
        self.assertRegex(texto, rf"sh '[^']+/scripts/probe\.sh' '[^']+' '[^']+' '{re.escape(str(self.run_dir))}/probe\.md' ")
        self.assertIn("xcrun simctl list devices", texto)
        self.assertIn(f"FIRE-DONE {self.run_dir}/probe.md", texto)

    def test_montar_sonda_antes_da_primeira_rodada(self):
        # A etapa 3 recruta a sonda com `round: 00`; a rodada só avança depois dela.
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- round: 01", "- round: 00"))
        feito = self.montar("Probe")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn("round: 00\n", self.pedido("probe.md"))

    def test_limite_rodadas_segue_as_decisoes_limite(self):
        import assemble
        cab = "## Decisions\n"
        self.assertEqual(assemble.limite_rodadas(cab), 5)
        um = cab + '- 2026-10-16T12:30:00Z limit contract-r1 [limit]: "aumentar para 10"\n'
        self.assertEqual(assemble.limite_rodadas(um), 10)
        sem_numero = cab + '- 2026-10-16T12:30:00Z limit contract-r1 [limit] (pilot): "Raise"\n'
        self.assertEqual(assemble.limite_rodadas(sem_numero), 10)
        dois = um + '- 2026-10-16T13:30:00Z limit contract-r1 [limit]: "limite de 12"\n'
        self.assertEqual(assemble.limite_rodadas(dois), 12)

    def test_montar_programador_recusa_rodada_00(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- round: 01", "- round: 00"))
        feito = self.montar("Developer")
        self.assertEqual(feito.returncode, 2)
        self.assertIn("rodada vigente ilegível em run.md: '00'", feito.stderr)

    def test_conferir_planejador_com_diretorio_errado(self):
        self.preparar_planejador()
        self.assertEqual(self.montar("Planner").returncode, 0)
        arquivo = self.run_dir / "requests" / "planner-r1.md"
        texto = arquivo.read_text().replace(f"directory: {self.run_dir}", f"directory: {self.worktree}")
        problemas = request.conferir(self.run_dir, texto, arquivo)
        self.assertTrue(any(p.startswith("directory:") for p in problemas), problemas)


    def test_montar_retry_planejador_reduzido(self):
        self.preparar_planejador(contrato="contract-r2.md")
        feito = self.montar("Planner", "--variant", "retry", nota="falta a linha - design trigger:\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("planner-r2-retry.md")
        self.assertIn(f"output: {self.run_dir / 'contract-r2.md'}", texto)
        self.assertIn("falta a linha - design trigger:", texto)
        self.assertNotIn(request.TRABALHE_SO, texto)

    def test_montar_variante_errada_para_o_papel_sai_2(self):
        self.preparar_qa()
        for papel, variante in (("QA", "retry"), ("Developer", "reask"), ("Probe", "retry")):
            with self.subTest(papel=papel, variante=variante):
                feito = self.montar(papel, "--variant", variante, nota="x\n")
                self.assertEqual(feito.returncode, 2)
                self.assertIn(f"variante {variante} não vale para {papel}", feito.stderr)

    def test_montar_consulta_ao_acervo_com_titulo_com_crase_e_cifrao_vai_entre_aspas_simples(self):
        self.preparar_planejador()
        (self.run_dir / "ticket.md").write_text("- source: jira\n- type: Bug\n# PROJ-1 Crash em `X` com $HOME\n")
        self.no_perfil("- knowledge_command: busca-licoes --limite 5", "- knowledge: docs/adr;docs/lições boas")
        self.assertEqual(self.montar("Planner").returncode, 0)
        texto = self.pedido("planner-r1.md")
        self.assertIn("`busca-licoes --limite 5 'PROJ-1 Crash em `X` com $HOME'`", texto)
        self.assertIn("-- docs/adr 'docs/lições boas'`", texto)

    def no_perfil(self, *linhas):
        projeto = self.run_dir / "project.md"
        projeto.write_text(projeto.read_text().replace("\n- ", "\n" + "\n".join(linhas) + "\n- ", 1))

    def test_montar_revisao_do_contrato_sem_nota_sai_1(self):
        self.preparar_planejador(contrato="contract-r2.md")
        feito = self.montar("Planner")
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
    """`request.py assemble` para Critic, Reviewer e Pilot (R3 do PROJ-202): o Orchestrator deixa de montá-los à mão."""
    gravar_run = PedidoTest.gravar_run
    gravar_execucao = MontarTest.gravar_execucao
    montar = MontarTest.montar
    pedido = MontarTest.pedido
    preparar_qa = MontarTest.preparar_qa
    evidencia_do_gate = MontarTest.evidencia_do_gate

    def setUp(self):
        MontarTest.setUp(self)
        (self.run_dir / "ticket.md").write_text("- source: jira\n# PROJ-1 Prazo\n")

    def gravar_contrato(self, n=3, lacunas=""):
        (self.run_dir / f"contract-r{n}.md").write_text(
            f"# Contract PROJ-1 r{n}\n## Intent\nPrazo.\n## Expectations\n- E1: mostra o prazo\n## Files\n- A.swift\n"
            f"## Decisions and gaps\n- design trigger: none\n{lacunas}- note: x\n")

    def preparar_piloto(self, fase="awaiting-contract", rodada="00", contrato="contract-r3.md", extra="",
                        notas="", decisoes=""):
        self.gravar_execucao(fase=fase, rodada=rodada, contrato=contrato, extra="- autodrive: yes\n" + extra,
                             notas=f"- {T2} planner: re-asked (mechanical)\n- {T0} planner: pedido de novo "
                                   f"(mechanical)\n{notas}\n## Decisions\n- {T1} adjustment final: \"Revise the contract\"\n"
                                   f"{decisoes}")
        (self.run_dir / "pilot.md").write_text(
            "# Pilot PROJ-1 x\n| ISO | stage | event | decision | detail | ref |\n|---|---|---|---|---|---|\n"
            f"| {T0} | contract | report | - | r1 | contract-r1.md |\n"
            f"| {T0} | review | report | APPROVE | - | review-01.md |\n"
            f"| {T2} | contract | report | - | r2 | contract-r2.md |\n"
            f"| {T2} | contract | report | READY | - | contract-r2-critique.md |\n"
            f"| {T3} | contract | report | - | r3 | contract-r3.md |\n"
            f"| {T3} | qa | gate | Raise to 10 | - | pilot-01.md |\n")
        for nome in ("pilot-01.md", "pilot-02.md"):
            (self.run_dir / nome).write_text("# Pilot\n")

    def test_montar_piloto_contrato_leva_lacunas_contadores_e_literais(self):
        self.preparar_piloto()
        self.gravar_contrato(lacunas="- resolved gap: D1, cor do check (reading: verde; reason: humano)\n"
                                     "- resolved gap: teto de altura (reading: 0,8; reason: base)\n"
                                     "- open gap: ícone do filtro sem fonte\n")
        for nome in ("contract-r3-critique.md", "contract-r3-critique-retry.md"):
            (self.run_dir / nome).write_text("# Critique contract-r3\n")
        feito = self.montar("Pilot", "--gate", "contract")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        self.assertIn(f"send: {(self.run_dir / 'requests' / 'pilot-03.md').resolve()}", feito.stdout)
        texto = self.pedido("pilot-03.md")
        politica = AUTODRIVE.split("## Política por gate\n\n", 1)[1].split("\n\n", 1)[0]
        linha = re.search(r"^\| `contract` \|[^\n]*", AUTODRIVE, re.M).group(0)
        teto = re.search(r"^- No máximo 3 revisões de contrato[^\n]*", AUTODRIVE, re.M).group(0)
        resposta = re.search(r"literalmente: \"(Você responde no lugar do humano[^\"]*)\"", AUTODRIVE).group(1)
        for trecho in ("role: Pilot\n", f"directory: {self.run_dir}\n", f"output: {self.run_dir / 'pilot-03.md'}\n",
                       "phase: awaiting-contract\n", str(self.run_dir / "run.md"), str(self.run_dir / "contract-r3.md"),
                       str(self.run_dir / "ticket.md"), str(self.run_dir / "contract-r3-critique-retry.md"),
                       "Approve; Adjust", "Fail", politica, linha, teto, resposta,
                       f"desde o último `adjustment final` ({T1})", "revisões de contrato: 2 (contract-r2, contract-r3)",
                       "gates `planner`: 1", "com o arquivo de cada uma):\nnone", "3 ao todo",
                       "- 10: resolved gap: D1, cor do check\n", "- 11: resolved gap: teto de altura\n",
                       "- 12: open gap: ícone do filtro sem fonte\n", "Modelo de `pilot-NN.md`", "## Findings\n"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        for fora in (str(self.run_dir / "contract-r3-critique.md"), "Close;", "No máximo 3 revisões de código",
                     "reading: verde", "{{"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)
        self.assertIn("pedido pilot-03: request.py 0", (self.run_dir / "run.md").read_text())

    def test_montar_piloto_review_tem_catalogo_fixo_e_tetos_de_codigo(self):
        self.preparar_piloto(fase="awaiting-decision", rodada="02",
                             extra="- next action: decidir achados de review-02\n")
        self.gravar_contrato()
        (self.run_dir / "review-02.md").write_text("# Review 02\n")
        with (self.run_dir / "pilot.md").open("a") as diario:
            diario.write(f"| {T3} | review | report | REQUEST-CHANGES | - | review-02.md |\n")
        feito = self.montar("Pilot", "--gate", "review-02")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("pilot-03.md")
        for trecho in ("Fix a selection (`answer:` com os ids, ex.: `fix F1 F2`); Approve without fixes; Fail",
                       str(self.run_dir / "review-02.md"), re.search(r"^\| `review-NN` \|[^\n]*", AUTODRIVE, re.M).group(0),
                       "- No máximo 3 revisões de código", "- No máximo uma rodada de correção só de `minor`",
                       "revisões de código: 1 (review-02)", "aumentos de limite: 1"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        catalogo = texto.split("Catálogo de opções", 1)[1].split("\n", 1)[0]
        self.assertNotIn("Corrigir todos os blocking", catalogo)
        self.assertNotIn("Close", catalogo)
        for fora in ("- No máximo 3 revisões de contrato", "ao todo"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)

    def test_montar_piloto_decisao_so_oferece_errata_com_pass_formal(self):
        self.preparar_piloto(fase="awaiting-decision", rodada="02")
        self.gravar_contrato()
        (self.run_dir / "round-02-build.md").write_text("# Build\n## Limitations\n-\n")
        (self.run_dir / "round-02-qa.md").write_text(
            "# QA\n- verdict: PASS\n## Observations\n- refuted premise: R2 diz fundo nil; mede alpha 0\n")
        feito = self.montar("Pilot", "--gate", "decision")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("pilot-03.md")
        for trecho in ("Guide (detalhe pela resposta livre); Revise the contract; Fail",
                       "round-02-qa.md: refuted premise: R2 diz fundo nil; mede alpha 0",
                       str(self.run_dir / "round-02-qa.md"), "- A regra da skill de duas tentativas"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertNotIn("Record erratum", texto.split("Linha do gate", 1)[0])
        self.assertNotIn(str(self.run_dir / "round-02-build.md"), texto)
        for notas, errata in ((f"- {T3} qa r02: rounds.py qa 0, formal PASS (E1-E20)\n", True),
                              (f"- {T2} qa r02: rounds.py qa 0, formal PASS\n- {T3} qa r02: rounds.py qa 1, FAIL\n", False),
                              (f"- {T3} qa r01: rounds.py qa 0, formal PASS\n", False)):
            with self.subTest(notas=notas):
                self.preparar_piloto(fase="awaiting-decision", rodada="02", notas=notas)
                self.assertEqual(self.montar("Pilot", "--gate", "decision").returncode, 0)
                (self.assertIn if errata else self.assertNotIn)(
                    "Revise the contract; Record erratum (só com formal `PASS` e sem gate canônico vermelho); Fail", self.pedido("pilot-03.md"))

    def test_montar_piloto_limite_soma_cinco_e_leva_as_duas_ultimas_rodadas(self):
        self.preparar_piloto(fase="awaiting-decision", rodada="05",
                             extra="- next action: limit of 5 rounds reached\n")
        self.gravar_contrato()
        for nome in ("round-03-qa.md", "round-04-qa.md", "round-05-qa.md", "round-05-qa-reask.md"):
            (self.run_dir / nome).write_text("# QA\n")
        feito = self.montar("Pilot", "--gate", "limit")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("pilot-03.md")
        self.assertIn("Raise to 10; Revise the contract; Fail", texto)
        self.assertIn("- Rodadas:", texto)
        for nome, dentro in (("round-05-qa-reask.md", True), ("round-04-qa.md", True), ("round-05-qa.md", False),
                             ("round-03-qa.md", False)):
            with self.subTest(nome=nome):
                (self.assertIn if dentro else self.assertNotIn)(str(self.run_dir / nome), texto)

    def test_montar_piloto_exige_gate_valido(self):
        self.preparar_piloto()
        self.gravar_contrato()
        for opcoes, codigo, mensagem in (((), 2, "--gate"), (("--gate", "final"), 2, "gate fora do Pilot"),
                                         (("--gate", "review-01"), 1, "review-01")):
            with self.subTest(opcoes=opcoes):
                feito = self.montar("Pilot", *opcoes)
                self.assertEqual(feito.returncode, codigo, feito.stdout + feito.stderr)
                self.assertIn(mensagem, feito.stdout + feito.stderr)
        self.preparar_qa()
        feito = self.montar("QA", "--gate", "contract")
        self.assertEqual(feito.returncode, 2)
        self.assertIn("--gate só vale para o Pilot", feito.stderr)

    def test_montar_piloto_retry_ao_mesmo_worker_usa_o_proximo_arquivo(self):
        self.preparar_piloto()
        self.gravar_contrato()
        feito = self.montar("Pilot", "--gate", "contract", "--variant", "retry", nota="## Gaps cobre 1 de 3\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("pilot-03.md")
        self.assertIn(f"output: {self.run_dir / 'pilot-03.md'}", texto)
        self.assertIn("## Gaps cobre 1 de 3", texto)
        self.assertNotIn("Política", texto)

    def test_montar_critico_leva_base_literal_e_modelo_do_skill(self):
        self.gravar_execucao(fase="critique", rodada="00", contrato="contract-r2.md")
        self.gravar_contrato(n=2)
        (self.run_dir / "design").mkdir()
        feito = self.montar("Critic")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("critic-r2.md")
        for trecho in ("role: Critic\n", "phase: critique\n", f"directory: {self.run_dir}\n",
                       f"output: {self.run_dir / 'contract-r2-critique.md'}\n", str(self.run_dir / "ticket.md"),
                       str(self.run_dir / "contract-r2.md"), str(self.run_dir / "design"),
                       f"git -C {self.worktree} show {self.head}:<caminho>` para qualquer arquivo, a começar por `AGENTS.md`",
                       "Você só lê: não edita, não faz commit e não executa build nem testes.",
                       "# Critique contract-r2\n", f"- run: {RUN_ID}\n", "| Id | Type | Severity | Where | Source |",
                       "`verdict` é `READY` ou `REVISE`", "O shell dos seus comandos é zsh"):
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertNotIn("{{", texto)
        feito = self.montar("Critic", "--variant", "retry", nota="falta ## Understanding\n")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        retry = self.pedido("critic-r2-retry.md")
        self.assertIn(f"output: {self.run_dir / 'contract-r2-critique-retry.md'}", retry)
        self.assertIn("falta ## Understanding", retry)

    def test_montar_piloto_recusa_contrato_com_caminho_sensivel(self):
        self.preparar_piloto()
        self.gravar_contrato()
        projeto = self.run_dir / "project.md"
        projeto.write_text(projeto.read_text().replace("- test_paths:", "- sensitive_paths: A.swift\n- test_paths:"))
        feito = self.montar("Pilot", "--gate", "contract")
        self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
        self.assertIn("contrato altera caminho sensível (A.swift): o gate contract é do humano", feito.stdout)
        self.assertFalse((self.run_dir / "requests" / "pilot-03.md").exists())
        # só o gate do contrato muda de dono
        self.preparar_piloto(fase="awaiting-decision", rodada="02")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n- verdict: FAIL\n")
        feito = self.montar("Pilot", "--gate", "decision")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)

    def preparar_revisor(self, nn="01", escopo="completa", decisoes="", autorizacao=True, notas=None):
        extra = (f"- last validated commit: {self.head}\n- next action: await Reviewer review-{nn} ({escopo})\n"
                 "- autodrive: yes\n")
        self.gravar_execucao(fase="review", rodada="02", contrato="contract-r3.md", extra=extra,
                             notas=f"{f'- {T3} gate r02: 0' if notas is None else notas}\n\n## Decisions\n{decisoes}")
        self.evidencia_do_gate("02")
        self.gravar_contrato()
        if not autorizacao:
            perfil = self.run_dir / "project.md"
            perfil.write_text(perfil.read_text().replace("- execution_authorization: contract\n", ""))

    def test_montar_revisor_recusa_log_do_gate_de_outro_commit(self):
        self.preparar_revisor()
        log = self.run_dir / "evidence" / "r02-gate-orchestrator.txt"
        for texto in (f"commit: {'a' * 40}\n$ make verify\n", None):
            with self.subTest(texto=texto):
                log.write_text(texto) if texto else log.unlink()
                feito = self.montar("Reviewer")
                self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
                self.assertIn("log do gate r02 não é do last validated commit: rode step.py gate", feito.stdout)

    def test_montar_revisor_completo_leva_lentes_literais_e_modelo(self):
        self.preparar_revisor()
        (self.run_dir / "design").mkdir()
        feito = self.montar("Reviewer")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("reviewer-01.md")
        literais = re.findall(r"literalmente: \"([^\"]+)\"", REVISAO.split("\n3. ", 1)[1].split("\n4. ", 1)[0])
        self.assertEqual(len(literais), 6)
        for trecho in ("role: Reviewer\n", f"directory: {self.worktree}\n", f"commit: {self.head}\n",
                       f"output: {self.run_dir / 'review-01.md'}\n", f"{self.head}..{self.head}",
                       str(self.run_dir / "contract-r3.md"), str(self.run_dir / "ticket.md"), str(self.run_dir / "design"),
                       str(self.run_dir / "evidence" / "r02-gate-orchestrator.txt"), "r02-gate-xcresult-1.json",
                       "aderência ao contrato", "o teste novo roda no `gate`", *literais,
                       "# Review 01\n", f"- run: {RUN_ID}\n", "- review: 01\n", f"- commit: {self.head}\n",
                       "| Id | Severity | Location | Finding | Suggestion |"):
            with self.subTest(trecho=trecho[:60]):
                self.assertIn(trecho, texto)
        for fora in ("- scope:", "Esta é uma revisão de correção", "correção rápida", "{{"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)
        self.preparar_revisor(autorizacao=False)
        self.assertEqual(self.montar("Reviewer").returncode, 0)
        self.assertNotIn(literais[-1], self.pedido("reviewer-01.md"))

    def test_montar_revisor_aponta_a_correcao_rapida_que_o_qa_nao_validou(self):
        self.preparar_revisor(notas=f"- {T2} quick fix r01: {'c' * 40}..{'d' * 40}\n"
                                    f"- {T3} gate r02: 0\n- {T3} quick fix r02: {'a' * 40}..{self.head}")
        self.assertEqual(self.montar("Reviewer").returncode, 0)
        texto = self.pedido("reviewer-01.md")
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
        feito = self.montar("Reviewer")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("reviewer-01.md")
        self.assertIn("já existiam e mudaram neste intervalo: `AppTests/Ação Tests.swift`, `AppTests/PrazoTests.swift`, "
                      "`AppTests/VelhoTests.swift` (apagado).", texto)
        for fora in ("NovoTests", "IntactoTests", "`A.swift`", "{{"):
            with self.subTest(fora=fora):
                self.assertNotIn(fora, texto)
        # Na revisão de correção, o intervalo parte do commit da revisão anterior
        (self.run_dir / "review-01.md").write_text(
            f"# Review 01\n- commit: {meio}\n- verdict: REQUEST-CHANGES\n\n| Id | Severity | Location | Finding | Suggestion |\n"
            "|---|---|---|---|---|\n| F1 | minor | A.swift:1 | erro | troca |\n")
        self.preparar_revisor(nn="02", escopo="fix review-01",
                              decisoes=f"- {T1} adjustment review-01 (pilot): \"fix F1\"\n")
        feito = self.montar("Reviewer")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        texto = self.pedido("reviewer-02.md")
        self.assertIn("mudaram neste intervalo: `AppTests/Ação Tests.swift`, `AppTests/NovoTests.swift`.", texto)
        self.assertNotIn("PrazoTests", texto)

    def test_montar_revisor_sem_teste_existente_alterado_omite_o_aviso(self):
        base = self.head
        self.head = self.commitar({"AppTests/NovoTests.swift": "a\n", "A.swift": "b\n"})
        self.preparar_revisor()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(f"- base: main @ {self.head}", f"- base: main @ {base}"))
        self.assertEqual(self.montar("Reviewer").returncode, 0)
        self.assertNotIn("já existiam e mudaram", self.pedido("reviewer-01.md"))

    def test_montar_revisor_com_intervalo_invalido_sai_1(self):
        self.preparar_revisor()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(f"- base: main @ {self.head}", f"- base: main @ {'a' * 40}"))
        feito = self.montar("Reviewer")
        self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
        self.assertIn(f"git diff falhou no intervalo {'a' * 40}..{self.head}", feito.stdout)

    def test_montar_revisor_sem_gate_verde_sai_1(self):
        for notas in ("", f"- {T3} gate r01: 0", f"- {T2} gate r02: 0\n- {T3} gate r02: 2"):
            with self.subTest(notas=notas):
                self.preparar_revisor(notas=notas)
                feito = self.montar("Reviewer")
                self.assertEqual(feito.returncode, 1)
                self.assertIn("gate r02 sem código 0: rode step.py gate", feito.stdout)

    def test_montar_piloto_decisao_com_gate_vermelho_leva_o_log_e_nao_oferece_errata(self):
        self.preparar_piloto(fase="awaiting-decision", rodada="02",
                             notas=f"- {T2} qa r02: rounds.py formal PASS\n- {T3} gate r02: 2\n")
        self.gravar_contrato()
        self.evidencia_do_gate("02")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n- verdict: PASS\n")
        self.insumos.mkdir(parents=True, exist_ok=True)
        (self.insumos / "gate-r02-fix-1.md").write_text("- commit: -\n")
        self.assertEqual(self.montar("Pilot", "--gate", "decision").returncode, 0)
        texto = self.pedido("pilot-03.md")
        self.assertIn(str(self.run_dir / "evidence" / "r02-gate-orchestrator.txt"), texto)
        self.assertIn(str(self.insumos / "gate-r02-fix-1.md"), texto)
        self.assertNotIn("Record erratum", texto.split("Linha do gate", 1)[0])

    def test_montar_revisor_de_correcao_leva_so_os_achados_selecionados(self):
        tabela = ("| Id | Severity | Location | Finding | Suggestion |\n|---|---|---|---|---|\n"
                  "| F1 | blocking | A.swift:1 | erro um | troca um |\n| F2 | minor | A.swift:2 | erro dois | troca dois |\n"
                  "| F3 | minor | A.swift:3 | erro três | troca três |\n")
        anterior, self.head = self.head, self.commitar({"A.swift": "b\n"})
        (self.run_dir / "review-01.md").write_text(f"# Review 01\n- commit: {anterior}\n- verdict: REQUEST-CHANGES\n\n{tabela}")
        correcao = re.search(r"literalmente: \"(Esta é uma revisão de correção[^\"]+)\"", REVISAO).group(1)
        for resposta, ficam, saem in (("fix F1 F3", ("F1", "F3"), ("F2",)),
                                      ("Corrigir todos os blocking", ("F1",), ("F2", "F3"))):
            with self.subTest(resposta=resposta):
                self.preparar_revisor(nn="02", escopo="fix review-01",
                                      decisoes=f"- {T1} adjustment review-01 (pilot): \"{resposta}\"\n")
                feito = self.montar("Reviewer")
                self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
                texto = self.pedido("reviewer-02.md")
                self.assertIn(f"{anterior}..{self.head}", texto)
                self.assertIn(correcao.replace("review-MM", "review-01"), texto)
                self.assertIn("- scope: fix review-01\n", texto)
                for f in ficam:
                    self.assertIn(f"| {f} |", texto)
                for f in saem:
                    self.assertNotIn(f"| {f} |", texto)

    def test_montar_revisor_sem_registro_da_revisao_sai_1(self):
        self.preparar_revisor()
        run = self.run_dir / "run.md"
        run.write_text(re.sub(r"- next action: [^\n]*\n", "", run.read_text()))
        feito = self.montar("Reviewer")
        self.assertEqual(feito.returncode, 1)
        self.assertIn("await Reviewer review-NN", feito.stdout)

    def test_conferir_recusa_saida_e_commit_errados_dos_leitores(self):
        self.preparar_revisor()
        self.assertEqual(self.montar("Reviewer").returncode, 0)
        arquivo = self.run_dir / "requests" / "reviewer-01.md"
        texto = arquivo.read_text().replace(f"commit: {self.head}\n", f"commit: {'b' * 40}\n", 1)
        self.assertTrue(any(p.startswith("commit:") for p in request.conferir(self.run_dir, texto, arquivo)))
        self.gravar_execucao(fase="critique", rodada="00", contrato="contract-r2.md")
        self.gravar_contrato(n=2)
        self.assertEqual(self.montar("Critic").returncode, 0)
        arquivo = self.run_dir / "requests" / "critic-r2.md"
        texto = arquivo.read_text().replace("contract-r2-critique.md", "contract-r1-critique.md")
        self.assertTrue(any(p.startswith("output:") for p in request.conferir(self.run_dir, texto, arquivo)))
        self.preparar_piloto()
        self.gravar_contrato()
        self.assertEqual(self.montar("Pilot", "--gate", "contract").returncode, 0)
        arquivo = self.run_dir / "requests" / "pilot-03.md"
        texto = arquivo.read_text().replace("pilot-03.md", "pilot-02.md")
        self.assertTrue(any(p.startswith("output:") for p in request.conferir(self.run_dir, texto, arquivo)))


    def commitar_na_base(self, arquivos: dict[str, str]) -> str:
        """Grava os arquivos na base (o repositório da execução), commita e registra o novo SHA em `run.md`."""
        ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        for nome, texto in arquivos.items():
            (self.worktree / nome).parent.mkdir(parents=True, exist_ok=True)
            (self.worktree / nome).write_text(texto)
        for args in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "ontology")):
            subprocess.run(["git", "-C", str(self.worktree), *args], check=True, capture_output=True, env=ambiente)
        self.head = subprocess.run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"], check=True, env=ambiente,
                                   capture_output=True, text=True).stdout.strip()
        return self.head

    def pedidos_do_indice(self) -> dict[str, str]:
        MontarTest.preparar_planejador(self)
        self.assertEqual(self.montar("Planner").returncode, 0)
        self.gravar_execucao(fase="critique", rodada="00", contrato="contract-r2.md")
        self.gravar_contrato(n=2)
        feito = self.montar("Critic")
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        return {"Planner": self.pedido("planner-r1.md"), "Critic": self.pedido("critic-r2.md")}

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
        MontarTest.gravar_contrato(self, ontologia="- creates: x1")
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
                self.assertEqual(self.montar("Planner").returncode, 0)
                self.assertIn(f"`## Files` cobre `{indice}` (mais", self.pedido("planner-r1.md"))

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
                feito = self.montar("Planner")
                self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
                self.assertIn(sha, feito.stdout)
                self.assertFalse((self.run_dir / "requests" / "planner-r1.md").exists())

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
        feito = self.montar("Planner")
        self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
        self.assertIn(ausente, feito.stdout)
        self.assertFalse((self.run_dir / "requests" / "planner-r1.md").exists())

    def test_indice_da_ontologia_nao_olha_o_checkout(self):
        base = self.commitar_na_base({"README.md": "x\n"})
        (self.worktree / "ontologia.json").write_text('{"indice": "docs/outro.jsonl"}\n')
        self.assertEqual(assemble.indice_da_ontologia(str(self.worktree), base), "_docs/ddd/state/ontology-index.jsonl")

if __name__ == "__main__":
    unittest.main()
