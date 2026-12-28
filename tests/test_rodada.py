"""Contabilidade da rodada do Fire (`scripts/rounds.py`): `antes`, `build` e `qa`."""
from __future__ import annotations

import contextlib
import io
import json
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
import request  # noqa: E402
import rounds  # noqa: E402

SCRIPT = SCRIPTS / "rounds.py"
RUN_ID = "20261113T190702Z"
OUTRO = "20261113T171210Z"
UDID = "2A2E3BC4-4C62-40CF-8DC8-30AAD232D4A7"
OUTRO_UDID = "FA0BBF10-5BB9-4032-85AA-A5CEB553F993"
RUNTIME = "com.apple.CoreSimulator.SimRuntime.iOS-27-2"
AMBIENTE = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
TESTES = "import XCTest\nfunc testUm() {}\nfunc testDois() {}\n"
GATE = f"make verify SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}'"
NAO_CONFERIDO = "não conferido: -"
LOG_GATE = "evidence/r01-gate-orquestrador.txt"
COMANDO_QA = "make test-file ARQ=ATests → 0; 3 testes"  # o que o QA roda; o gate é do Orquestrador
COMANDOS_QA = f"- {COMANDO_QA}\n- conferi {LOG_GATE} → 0\n"  # e o log do gate, que o relatório cita


class Base(unittest.TestCase):
    @contextlib.contextmanager
    def no_perfil(self, campo: str, valor: str):
        projeto = self.run_dir / "projeto.md"
        antes = projeto.read_text()
        projeto.write_text(antes.replace("\n- ", f"\n- {campo}: {valor}\n- ", 1))
        yield
        projeto.write_text(antes)

    def fila_cheia(self) -> str:
        """Fila de builds que desiste sem rodar o comando."""
        fila = self.run_dir.parent / "fila-cheia"
        fila.write_text("#!/bin/sh\necho 'fila-cheia: sem vaga no prazo; nada rodou' >&2\nexit 75\n")
        fila.chmod(0o755)
        return str(fila)

    ONTOLOGIA = False  # com True, a ontologia está disponível na base (sem a nota `indisponível na base`)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        raiz = Path(tmp.name).resolve()
        self.repo, self.raiz_wt = raiz / "repo", raiz / "wt"
        self.wt = self.raiz_wt / "proj-fire-PROJ-1"
        self.run_dir = raiz / "out" / "PROJ-1" / RUN_ID
        self.insumos = self.raiz_wt / f".fire-insumos-{RUN_ID}"
        for pasta in (self.repo, self.run_dir / "evidence", self.insumos):
            pasta.mkdir(parents=True)
        self.git(self.repo, "init", "-q", "-b", "main")
        self.escrever(self.repo, "Sources/A.swift", "let a = 1\n")
        self.escrever(self.repo, "DemoAppTests/ATests.swift", TESTES)
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-q", "-m", "base")
        self.base = self.git(self.repo, "rev-parse", "HEAD")
        self.git(self.repo, "worktree", "add", "-q", "-b", "feat/x", str(self.wt), self.base)
        self.gravar_run()
        self.gravar_contrato()
        (self.run_dir / "projeto.md").write_text(
            "- nome: proj\n- plataforma: ios-simulator\n- base_padrão: main\n"
            "- teste_alvo: make <alvo> SIM_DESTINATION='platform=iOS Simulator,name={SIMULADOR}'\n"
            "- gate_canônico: make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULADOR}'\n"
            "- testes_padrão: func test[A-Za-z0-9_]*\n- testes_caminhos: *Tests*\n"
            + ("- ontologia: sim\n" if self.ONTOLOGIA else ""))

    def git(self, repo, *args) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                               "-C", str(repo), *args], check=True, capture_output=True, text=True,
                              env=AMBIENTE).stdout.strip()

    def escrever(self, base: Path, caminho: str, texto: str):
        alvo = base / caminho
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(texto)

    def gravar_run(self, rodada: str = "01", fase: str = "build"):
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- execução: {RUN_ID}\n- repositório: {self.repo}\n- base: main @ {self.base}\n"
            f"- worktree: {self.wt}\n- contrato: contract-r1.md\n- fase: {fase}\n- rodada: {rodada}\n\n## Notas\n"
            f"- 2026-11-13T19:07:28Z raízes: FIRE_OUT={self.run_dir.parents[1]} FIRE_WORKTREE_ROOT={self.raiz_wt}\n"
            + ("" if self.ONTOLOGIA else "- 2026-11-13T19:07:30Z ontologia: indisponível na base\n"))

    def gravar_contrato(self, arquivos=("Sources/", "DemoAppTests/"), conhecimento="-", ontologia="-"):
        (self.run_dir / "contract-r1.md").write_text(
            "# Contrato PROJ-1 r1\n## Intent\nx\n## Expectations\n- E1: abre\n- E2: ordena\n## Fora de escopo\n-\n"
            f"## Ontologia\n{ontologia}\n## Conhecimento\n{conhecimento}\n## Arquivos\n"
            + "".join(f"- {a}\n" for a in arquivos) + "## Decisões e lacunas\n- gatilho de design: nenhum\n")

    def rodar(self, sub: str, *extra: str) -> tuple[int, list[str]]:
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(io.StringIO()):
            codigo = rounds.main([sub, str(self.run_dir), *extra])
        return codigo, saida.getvalue().splitlines()

    def commitar(self, arquivos: dict[str, str] | None = None) -> str:
        arquivos = arquivos if arquivos is not None else {
            "Sources/A.swift": "let a = 2\n", "DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"}
        for caminho, texto in arquivos.items():
            self.escrever(self.wt, caminho, texto)
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "commit", "-q", "-m", "programador")
        return self.git(self.wt, "rev-parse", "HEAD")


class AntesTest(Base):
    def test_grava_testes_e_checkout_e_nao_sobrescreve(self):
        codigo, linhas = self.rodar("before")
        self.assertEqual((codigo, linhas), (0, ["ok", NAO_CONFERIDO]))
        testes = (self.run_dir / "testes-antes-r01.txt").read_text()
        self.assertEqual(testes, "func testUm\nfunc testDois\n")
        self.assertEqual(
            (self.run_dir / "checkout-antes-r01.txt").read_text(),
            f"- worktree: {self.base}\n- checkout: {self.base}\n- base: {self.base}\n## status\n\n")
        antes = (self.run_dir / "checkout-antes-r01.txt").read_text()
        codigo, linhas = self.rodar("before")
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas[:2], [f"testes-antes-r01.txt: já existe em {self.run_dir}; não sobrescrito",
                                       f"checkout-antes-r01.txt: já existe em {self.run_dir}; não sobrescrito"])
        self.assertEqual((self.run_dir / "checkout-antes-r01.txt").read_text(), antes)

    def test_um_arquivo_existente_impede_gravar_o_outro(self):
        (self.run_dir / "checkout-antes-r01.txt").write_text("velho\n")
        codigo, linhas = self.rodar("before")
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas[0], f"checkout-antes-r01.txt: já existe em {self.run_dir}; não sobrescrito")
        self.assertFalse((self.run_dir / "testes-antes-r01.txt").exists())

    def test_status_do_checkout_principal_entra_no_arquivo(self):
        self.escrever(self.repo, "solto.txt", "x")
        self.assertEqual(self.rodar("before")[0], 0)
        self.assertEqual(rounds.ler_foto(self.run_dir / "checkout-antes-r01.txt")["status"], "?? solto.txt")

    def test_lista_de_testes_usa_regex_estendida(self):
        (self.run_dir / "projeto.md").write_text(
            (self.run_dir / "projeto.md").read_text().replace(
                "testes_padrão: func test[A-Za-z0-9_]*", "testes_padrão: func testU[a-z]+|func testD[a-z]+"))
        self.assertEqual(self.rodar("before")[0], 0)
        self.assertEqual((self.run_dir / "testes-antes-r01.txt").read_text(), "func testUm\nfunc testDois\n")

    def test_usa_a_rodada_vigente(self):
        self.gravar_run(rodada="03")
        self.assertEqual(self.rodar("before")[0], 0)
        self.assertTrue((self.run_dir / "testes-antes-r03.txt").is_file())

    def test_nao_toca_run_md_worktree_nem_checkout(self):
        run_md = (self.run_dir / "run.md").read_text()
        self.rodar("before")
        self.assertEqual((self.run_dir / "run.md").read_text(), run_md)
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_uso_errado_e_entradas_ilegiveis_saem_com_2(self):
        self.assertEqual(rounds.main([]), 2)
        self.assertEqual(rounds.main(["before"]), 2)
        self.assertEqual(rounds.main(["before", str(self.run_dir), "extra"]), 2)
        self.assertEqual(rounds.main(["before", str(self.run_dir), "--report", "x.md"]), 2)
        self.assertEqual(rounds.main(["depois", str(self.run_dir)]), 2)
        (self.run_dir / "projeto.md").unlink()
        self.assertEqual(self.rodar("before")[0], 2)
        (self.run_dir / "run.md").unlink()
        self.assertEqual(self.rodar("before")[0], 2)

    def test_run_md_sem_rodada_valida_sai_com_2(self):
        for rodada_ruim in ("00", "1", "x"):
            self.gravar_run(rodada=rodada_ruim)
            self.assertEqual(self.rodar("before")[0], 2, rodada_ruim)

    def test_cli(self):
        feito = subprocess.run([sys.executable, str(SCRIPT), "before", str(self.run_dir)], capture_output=True, text=True)
        self.assertEqual((feito.returncode, feito.stdout), (0, f"ok\n{NAO_CONFERIDO}\n"), feito.stderr)


class SensiveisTest(Base):
    def preparar(self, globs, arquivos, rodada="00"):
        projeto = self.run_dir / "projeto.md"
        projeto.write_text(re.sub(r"^- caminhos_sensíveis: .*\n", "", projeto.read_text(), flags=re.M).replace(
            "- testes_caminhos:", f"- caminhos_sensíveis: {globs}\n- testes_caminhos:", 1))
        self.gravar_run(rodada=rodada, fase="contrato")
        self.gravar_contrato(arquivos=arquivos)
        return self.rodar("sensitive")

    def test_lista_os_arquivos_do_contrato_que_casam(self):
        self.assertEqual(self.preparar(".gitlab-ci.yml;App/New Login/*", (
            "Sources/A.swift", "App/New Login/Services/B.swift", ".gitlab-ci.yml", "AppTests/New Login/C.swift")),
            (0, ["- .gitlab-ci.yml", "- App/New Login/Services/B.swift"]))

    def test_diretorio_declarado_vale_pelos_arquivos_da_base_e_por_ele_mesmo(self):
        self.assertEqual(self.preparar("Sources/A.swift", ("Sources/",)), (0, ["- Sources/A.swift"]))
        self.assertEqual(self.preparar("App/Login/*", ("App/Login/",)), (0, ["- App/Login/"]))
        self.assertEqual(self.preparar("Sources/Z.swift", ("Sources/",)), (0, ["-"]))

    def test_sem_lista_no_perfil_nao_ha_sensivel(self):
        self.assertEqual(self.preparar("-", ("Sources/A.swift",)), (0, ["-"]))
        self.gravar_contrato(arquivos=("Sources/A.swift",))
        projeto = self.run_dir / "projeto.md"
        projeto.write_text(projeto.read_text().replace("- caminhos_sensíveis: -\n", ""))
        self.assertEqual(self.rodar("sensitive"), (0, ["-"]))

    def test_base_ilegivel_sai_com_2(self):
        self.preparar("Sources/*", ("Sources/",))
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(self.base, "a" * 40))
        self.assertEqual(self.rodar("sensitive"), (2, []))


class BuildBase(Base):
    teste_vermelho: str | None = None  # SHA do commit só de teste que `entrega` grava antes do código

    def relatorio(self, commit: str, nome: str = "round-01-build.md", onde: Path | None = None,
                  vermelho: list[str] | None = None, **troca) -> Path:
        if vermelho is None:
            vermelho = [f"make test → 2; commit: {self.teste_vermelho}; testTres falhou"] if self.teste_vermelho else \
                ["vermelho: dispensado — sem teste viável"]
        campos = {"execução": RUN_ID, "rodada": "01", "contrato": "contract-r1.md", "commit": commit}
        campos.update(troca)
        cabecalho = "".join(f"- {k}: {v}\n" for k, v in campos.items() if v is not None)
        alvo = (onde or self.insumos) / nome
        alvo.write_text(
            f"# Build rodada 01\n{cabecalho}## Plano\nx\n## Vermelho\n" + "".join(f"- {l}\n" for l in vermelho) +
            "## Verificações\n"
            f"- make test SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}' → 0; 3 testes\n"
            "## Obstáculos\n-\n")
        return alvo

    def entrega(self, **troca) -> str:
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar()
        self.relatorio(troca.pop("commit", commit), **troca)
        return commit

    def tdd(self, codigo: dict[str, str]) -> str:
        """Commit só de teste (o vermelho, guardado em `teste_vermelho`) e depois o de `codigo`; devolve o de código."""
        caminho = self.wt / "DemoAppTests/ATests.swift"
        self.teste_vermelho = super().commitar({"DemoAppTests/ATests.swift": caminho.read_text() + "func testNovo() {}\n"})
        return super().commitar(codigo)

    def commitar(self, arquivos: dict[str, str] | None = None) -> str:
        """Sem `arquivos`, a entrega padrão: primeiro o commit só de teste (o vermelho), depois o de código."""
        if arquivos is not None:
            return super().commitar(arquivos)
        self.teste_vermelho = super().commitar({"DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"})
        return super().commitar({"Sources/A.swift": "let a = 2\n"})

    def problemas(self, linhas: list[str]) -> list[str]:
        self.assertEqual(linhas[-1][:14], "não conferido:")
        return linhas[:-1]


class BuildTest(BuildBase):
    def test_entrega_coerente_e_aceita_e_o_relatorio_vai_para_o_run_dir(self):
        self.entrega()
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, linhas), (0, ["ok", NAO_CONFERIDO]))
        self.assertTrue((self.run_dir / "round-01-build.md").is_file())
        self.assertFalse((self.insumos / "round-01-build.md").exists())

    def test_relatorio_ja_no_run_dir_e_aceito(self):
        commit = self.entrega()
        (self.insumos / "round-01-build.md").unlink()
        self.relatorio(commit, onde=self.run_dir)
        self.assertEqual(self.rodar("build"), (0, ["ok", NAO_CONFERIDO]))

    def test_relatorio_nos_dois_lugares_nao_e_movido(self):
        commit = self.entrega()
        self.relatorio(commit, onde=self.run_dir)
        codigo, linhas = self.rodar("build")
        self.assertEqual(codigo, 1)
        self.assertEqual(self.problemas(linhas),
                         [f"round-01-build.md: existe em {self.insumos} e na execução; não movido"])
        self.assertTrue((self.insumos / "round-01-build.md").exists())

    def test_retry_por_relatorio(self):
        commit = self.entrega()
        self.relatorio(commit, nome="round-01-build-retry.md")
        self.assertEqual(self.rodar("build", "--report", "round-01-build-retry.md"),
                         (0, ["ok", NAO_CONFERIDO]))
        self.assertTrue((self.run_dir / "round-01-build-retry.md").is_file())
        self.assertEqual(self.rodar("build", "--report", "round-02-build-retry.md")[0], 2)
        self.assertEqual(self.rodar("build", "--report", "../x.md")[0], 2)

    def test_relatorio_ausente(self):
        self.entrega()
        (self.insumos / "round-01-build.md").unlink()
        codigo, linhas = self.rodar("build")
        self.assertEqual(codigo, 1)
        self.assertEqual(self.problemas(linhas), ["relatório ausente: round-01-build.md"])

    def test_execucao_rodada_e_contrato_divergentes(self):
        for campo, valor in (("execução", OUTRO), ("rodada", "02"), ("contrato", "contract-r2.md")):
            with self.subTest(campo):
                self.setUp()
                self.entrega(**{campo: valor})
                esperado = {"execução": RUN_ID, "rodada": "01", "contrato": "contract-r1.md"}[campo]
                codigo, linhas = self.rodar("build")
                self.assertEqual(codigo, 1)
                self.assertEqual(self.problemas(linhas), [f"{campo}: {valor!r}, run.md tem {esperado!r}"])

    def test_commit_ausente_ou_malformado(self):
        self.entrega(commit=None)
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, self.problemas(linhas)), (1, ["commit: '' não é um SHA completo"]))

    def test_commit_que_nao_existe(self):
        self.entrega(commit="a" * 40)
        codigo, linhas = self.rodar("build")
        problemas = "\n".join(self.problemas(linhas))
        self.assertEqual(codigo, 1)
        self.assertIn(f"commit: {'a' * 40} não existe na worktree", problemas)

    def test_commit_diferente_do_head(self):
        self.assertEqual(self.rodar("before")[0], 0)
        velho = self.commitar()
        self.commitar({"Sources/B.swift": "let b = 1\n"})
        self.relatorio(velho)
        codigo, linhas = self.rodar("build")
        self.assertEqual(codigo, 1)
        self.assertEqual(len(self.problemas(linhas)), 1)
        self.assertTrue(self.problemas(linhas)[0].startswith(f"commit: {velho}, HEAD da worktree é "))

    def test_head_nao_e_novo(self):
        self.assertEqual(self.rodar("before")[0], 0)
        self.relatorio(self.base)
        codigo, linhas = self.rodar("build")
        self.assertEqual(codigo, 1)
        self.assertEqual(self.problemas(linhas), [f"HEAD da worktree {self.base} não é novo: é o de antes da rodada"])

    def test_worktree_suja(self):
        self.entrega()
        self.escrever(self.wt, "lixo.txt", "x")
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, self.problemas(linhas)),
                         (1, ["git status --porcelain da worktree não está vazio: ?? lixo.txt"]))

    def rodada_2_depois_da_correcao(self, pedido: bool) -> str:
        """Rodada 01 aceita, commit fora de `## Arquivos` e rodada 02 entregue; devolve o resultado do build dela."""
        self.entrega()
        self.assertEqual(self.rodar("build")[0], 0)
        if pedido:
            self.escrever(self.run_dir, "pedidos/programador-r01-gate-1.md", "x")
        self.commitar({"docs/README.md": "ontologia\n"})
        self.gravar_run(rodada="02")
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.tdd({"Sources/A.swift": "let a = 3\n"})
        self.relatorio(commit, "round-02-build.md", rodada="02")
        return self.rodar("build")

    def test_arquivo_da_correcao_rapida_nao_reprova_a_rodada_seguinte(self):
        codigo, linhas = self.rodada_2_depois_da_correcao(pedido=True)
        self.assertEqual((codigo, self.problemas(linhas)), (0, ["ok"]))

    def test_commit_fora_de_arquivos_sem_correcao_rapida_continua_reprovado(self):
        codigo, linhas = self.rodada_2_depois_da_correcao(pedido=False)
        self.assertEqual((codigo, self.problemas(linhas)),
                         (1, [f"diff {self.base[:12]}..HEAD fora de ## Arquivos: docs/README.md"]))

    def test_rodada_seguinte_a_correcao_rapida_ainda_confere_o_que_ela_mesma_toca(self):
        self.entrega()
        self.assertEqual(self.rodar("build")[0], 0)
        self.escrever(self.run_dir, "pedidos/programador-r01-gate-1.md", "x")
        self.commitar({"docs/README.md": "ontologia\n"})
        self.gravar_run(rodada="02")
        self.assertEqual(self.rodar("before")[0], 0)
        self.relatorio(self.tdd({"Package.swift": "x\n"}), "round-02-build.md", rodada="02")
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, self.problemas(linhas)),
                         (1, [f"diff {self.base[:12]}..HEAD fora de ## Arquivos: Package.swift"]))

    def test_diff_fora_de_arquivos(self):
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"Sources/A.swift": "let a = 2\n", "Package.swift": "x\n", "Sourcesx/B.swift": "y\n",
                                "DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"})
        self.relatorio(commit)
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, self.problemas(linhas)),
                         (1, [f"diff {self.base[:12]}..HEAD fora de ## Arquivos: Package.swift, Sourcesx/B.swift"]))

    def test_comentario_depois_do_caminho_em_arquivos_nao_reprova(self):
        self.gravar_contrato(arquivos=("`Sources/` (só o A.swift)", "DemoAppTests/ — testes novos"))
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"Sources/A.swift": "let a = 2\n", "Package.swift": "x\n",
                                "DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"})
        self.relatorio(commit)
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, self.problemas(linhas)),
                         (1, [f"diff {self.base[:12]}..HEAD fora de ## Arquivos: Package.swift"]))

    def test_conhecimento_declarado_precisa_estar_no_diff(self):
        self.gravar_contrato(arquivos=("Sources/", "DemoAppTests/", "docs/"),
                             conhecimento="- documento: docs/x.md\n- adr: docs/adr.md")
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"Sources/A.swift": "let a = 2\n", "docs/adr.md": "adr\n"})
        self.relatorio(commit)
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, self.problemas(linhas)),
                         (1, ["## Conhecimento declara e o diff não traz: docs/x.md"]))

    def test_checkout_principal_alterado(self):
        for rotulo, mexe in (("HEAD do checkout principal", lambda: self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "y")),
                             ("main local", lambda: self.git(self.repo, "update-ref", "refs/heads/main", self.wt_head())),
                             ("git status --porcelain do checkout principal", lambda: self.escrever(self.repo, "novo.txt", "x"))):
            with self.subTest(rotulo):
                self.setUp()
                self.entrega()
                mexe()
                codigo, linhas = self.rodar("build")
                problemas = self.problemas(linhas)
                self.assertEqual(codigo, 1)
                self.assertTrue(any(p.startswith(f"checkout principal alterado: {rotulo} era ") for p in problemas),
                                problemas)

    def wt_head(self) -> str:
        return self.git(self.wt, "rev-parse", "HEAD")

    def test_teste_apagado_fica_para_o_orquestrador_com_os_nomes_e_as_contagens(self):
        """Decidir se o contrato muda o comportamento do teste é julgamento: a queda não é problema duro."""
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"DemoAppTests/ATests.swift": "import XCTest\nfunc testUm() {}\n"})
        self.relatorio(commit)
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, linhas[0]), (0, "ok"))
        self.assertEqual(linhas[-1], (
            "não conferido: testes da lista de antes sem correspondente depois (2 antes, 1 agora; renomear vale, "
            "remover só se o contrato muda o comportamento dele): func testDois"))

    def test_teste_renomeado_fica_para_o_orquestrador(self):
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"DemoAppTests/ATests.swift": "import XCTest\nfunc testUm() {}\nfunc testDoisB() {}\n"})
        self.relatorio(commit)
        codigo, linhas = self.rodar("build")
        self.assertEqual(codigo, 0)
        self.assertEqual(linhas[0], "ok")
        self.assertTrue(linhas[-1].startswith("não conferido: testes da lista de antes sem correspondente"))
        self.assertTrue(linhas[-1].endswith("func testDois"))

    def escrever_verificacoes(self, commit: str, *linhas: str):
        (self.insumos / "round-01-build.md").write_text(
            f"# Build rodada 01\n- execução: {RUN_ID}\n- rodada: 01\n- contrato: contract-r1.md\n- commit: {commit}\n"
            f"## Vermelho\n- make test → 2; commit: {self.teste_vermelho}; testTres falhou\n"
            "## Verificações\n" + "".join(f"- {l}\n" for l in linhas))

    def test_verificacao_do_perfil_sem_o_destino_da_execucao(self):
        commit = self.entrega()
        self.escrever_verificacoes(
            commit, "make test SIM_DESTINATION='platform=iOS Simulator,name=fire-x' → 0; 3 testes",
            f"cd {self.wt} && make verify → 0; 3 testes")
        codigo, linhas = self.rodar("build")
        self.assertEqual(codigo, 1)
        destino = f"({RUN_ID} ou UDID registrado em ambiente.md)"
        self.assertEqual(self.problemas(linhas), [
            f"Verificações: \"make test SIM_DESTINATION='platform=iOS Simulator,name=fire-x'\" sem o destino desta execução {destino}",
            f"Verificações: 'cd {self.wt} && make verify' sem o destino desta execução {destino}"])

    def test_gate_nao_rodado_em_prosa_nao_reprova_e_vai_para_o_orquestrador(self):
        """`make verify não rodado: …` abria retry por falta de destino."""
        commit = self.entrega()
        self.escrever_verificacoes(
            commit, f"make test SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}' → 0; 3 testes",
            "make verify não rodado: make test é o mesmo alvo (verify: test); o gate fica com o Orquestrador.")
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, linhas[0]), (0, "ok"))
        self.assertTrue(linhas[-1].startswith("não conferido: comandos de `## Verificações` sem conferência de destino"))
        self.assertIn("`make verify não rodado:", linhas[-1])

    def test_make_de_outro_alvo_nao_e_comando_do_perfil_e_vai_para_o_orquestrador(self):
        """Caso real PROJ-309 r04: `make docs-sync` aceito no fluxo real não pode abrir retry."""
        commit = self.entrega()
        self.escrever_verificacoes(
            commit, "make docs-sync → 0; diff de _docs/INDEX.md com 1 inserção",
            "make -s docs-sync → 0",
            f"make verify SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}' → 0; 1872 testes",
            "xcodebuild test -destination 'name=outro' → 0",
            "git status --porcelain → vazio")
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, linhas[0]), (0, "ok"))
        self.assertEqual(linhas[-1], (
            "não conferido: comandos de `## Verificações` sem conferência de destino (veja se usam recurso de outra "
            "execução): `make docs-sync`, `make -s docs-sync`, `xcodebuild test -destination 'name=outro'`, "
            "`git status --porcelain`"))

    def test_valor_de_campo_de_recurso_do_ambiente_vale_como_destino(self):
        commit = self.entrega()
        (self.run_dir / "ambiente.md").write_text(
            f"# Ambiente PROJ-1 {RUN_ID}\n- execução: {RUN_ID}\n- worktree: {self.wt}\n"
            f"- deriveddata: WorkspacePath=/x/y.xcodeproj\n- simulador: {UDID} sim-fixo {RUNTIME}\n- teardown: pendente\n")
        self.escrever_verificacoes(
            commit, f"make test SIM_DESTINATION='platform=iOS Simulator,id={UDID}' → 0; 3 testes",
            f"make test SIM_DESTINATION='platform=iOS Simulator,id={OUTRO_UDID}' → 0; 3 testes",
            f"make test SIM_DESTINATION='platform=iOS Simulator,OS={RUNTIME},name=sim-fixo' → 0; 3 testes",
            "make test SIM_DESTINATION='platform=iOS Simulator,name=x' PROJECT=/x/y.xcodeproj → 0; 3 testes")
        codigo, linhas = self.rodar("build")
        self.assertEqual(codigo, 1)
        problemas = self.problemas(linhas)
        self.assertEqual(len(problemas), 3)
        for trecho in (OUTRO_UDID, "name=sim-fixo", "PROJECT=/x/y.xcodeproj"):
            self.assertEqual(sum(trecho in p for p in problemas), 1, trecho)
        self.assertFalse(any(f"id={UDID}" in p for p in problemas))

    def test_sem_placeholder_na_plataforma_nao_confere_destino(self):
        self.entrega()
        (self.run_dir / "projeto.md").write_text(
            (self.run_dir / "projeto.md").read_text().replace("- plataforma: ios-simulator\n", "- plataforma: jvm-gradle\n"))
        (self.insumos / "round-01-build.md").write_text(
            (self.insumos / "round-01-build.md").read_text().replace(f"name=fire-{RUN_ID}", "name=x"))
        self.assertEqual(self.rodar("build"), (0, ["ok", NAO_CONFERIDO]))

    def test_sem_arquivos_de_antes(self):
        commit = self.commitar()
        self.relatorio(commit)
        codigo, linhas = self.rodar("build")
        self.assertEqual(codigo, 1)
        self.assertEqual(self.problemas(linhas), [
            "checkout-antes-r01.txt: ausente; rode `rounds.py before` antes do pedido",
            "testes-antes-r01.txt: ausente; rode `rounds.py before` antes do pedido"])

    def test_nunca_grava_run_md_nem_altera_checkout(self):
        self.entrega()
        run_md = (self.run_dir / "run.md").read_text()
        self.rodar("build")
        self.assertEqual((self.run_dir / "run.md").read_text(), run_md)
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")


class VermelhoTest(BuildBase):
    """`## Vermelho`: a rodada que altera código precisa do commit só de teste antes do código."""

    TESTE = {"DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"}
    CODIGO = {"Sources/A.swift": "let a = 2\n"}

    def entregar(self, *commits: dict[str, str], vermelho: list[str] | None) -> list[str]:
        self.assertEqual(self.rodar("before")[0], 0)
        shas = [Base.commitar(self, c) for c in commits]
        self.relatorio(shas[-1], vermelho=vermelho)
        return shas

    def build(self) -> tuple[int, list[str]]:
        codigo, linhas = self.rodar("build")
        return codigo, linhas[:-1] if linhas[-1:] and linhas[-1].startswith("não conferido:") else linhas

    def test_teste_antes_do_codigo_com_saida_diferente_de_zero(self):
        teste, _ = self.entregar(self.TESTE, self.CODIGO, vermelho=[])
        self.relatorio(self.git(self.wt, "rev-parse", "HEAD"), vermelho=[f"make test → 65; commit: {teste}; testTres"])
        self.assertEqual(self.build(), (0, ["ok"]))

    def test_secao_ausente_reprova_com_codigo_na_rodada(self):
        self.entregar(self.TESTE, self.CODIGO, vermelho=[])
        codigo, linhas = self.build()
        self.assertEqual(codigo, 1)
        self.assertTrue(linhas[0].startswith("## Vermelho ausente ou vazio"))

    def test_saida_zero_nao_e_vermelho(self):
        teste, _ = self.entregar(self.TESTE, self.CODIGO, vermelho=[])
        self.relatorio(self.git(self.wt, "rev-parse", "HEAD"), vermelho=[f"make test → 0; commit: {teste}; testTres"])
        self.assertEqual(self.build()[1], ["Vermelho: 'make test' saiu com 0; vermelho é código de saída diferente de 0"])

    def test_commit_misto_reprova(self):
        self.assertEqual(self.rodar("before")[0], 0)
        misto = Base.commitar(self, {**self.TESTE, **self.CODIGO})
        self.relatorio(misto, vermelho=[f"make test → 65; commit: {misto}; testTres"])
        codigo, linhas = self.build()
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas, [f"Vermelho: commit {misto[:12]} toca código fora de testes_caminhos: Sources/A.swift"])

    def test_commit_de_codigo_antes_do_teste_reprova(self):
        self.assertEqual(self.rodar("before")[0], 0)
        Base.commitar(self, self.CODIGO)
        teste = Base.commitar(self, self.TESTE)
        self.relatorio(teste, vermelho=[f"make test → 65; commit: {teste}; testTres"])
        codigo, linhas = self.build()
        self.assertEqual(codigo, 1)
        self.assertTrue(linhas[0].startswith(f"Vermelho: commit {teste[:12]} vem depois do primeiro commit de código"))

    def test_commit_fora_da_rodada_reprova(self):
        self.assertEqual(self.rodar("before")[0], 0)
        Base.commitar(self, self.TESTE)
        commit = Base.commitar(self, self.CODIGO)
        outro = "0" * 39 + "1"
        self.relatorio(commit, vermelho=[f"make test → 65; commit: {outro}; testTres"])
        self.assertEqual(self.build()[1], [f"Vermelho: commit {outro[:12]} não está em {self.base[:12]}..HEAD"])

    def test_linha_fora_do_modelo_reprova(self):
        self.entregar(self.TESTE, self.CODIGO, vermelho=["falhou antes, passou depois"])
        codigo, linhas = self.build()
        self.assertEqual(codigo, 1)
        self.assertTrue(linhas[0].startswith("Vermelho: linha fora do modelo"))

    def test_dispensa_com_motivo_vai_para_o_orquestrador(self):
        self.entregar(self.CODIGO, vermelho=["vermelho: dispensado — refactor sem mudança de comportamento"])
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, linhas[0]), (0, "ok"))
        self.assertIn("vermelho dispensado pelo Programador: refactor sem mudança de comportamento", linhas[-1])

    def test_rodada_so_de_teste_nao_exige_a_secao(self):
        self.entregar(self.TESTE, vermelho=[])
        self.assertEqual(self.build(), (0, ["ok"]))

    def test_rodada_seguinte_conta_a_partir_do_head_de_antes_dela(self):
        self.entregar(self.TESTE, self.CODIGO, vermelho=[])
        teste1 = self.git(self.wt, "rev-list", "--reverse", f"{self.base}..HEAD").split()[0]
        self.relatorio(self.git(self.wt, "rev-parse", "HEAD"), vermelho=[f"make test → 65; commit: {teste1}; testTres"])
        self.assertEqual(self.build()[0], 0)
        self.gravar_run(rodada="02")
        self.assertEqual(self.rodar("before")[0], 0)
        Base.commitar(self, {"Sources/A.swift": "let a = 3\n"})
        self.relatorio(self.git(self.wt, "rev-parse", "HEAD"), "round-02-build.md", rodada="02",
                       vermelho=[f"make test → 65; commit: {teste1}; testTres"])
        codigo, linhas = self.build()
        self.assertEqual(codigo, 1)
        self.assertIn("não está em", linhas[0])


class VermelhoVerificarTest(BuildBase):
    """`vermelho: verificar`: o build roda o comando de `## Vermelho` com a worktree no commit só de teste."""

    MAKEFILE = ("test:\n\tgrep -q 'let a = 2' ../Sources/A.swift\n"
                "verde:\n\ttrue\n"
                "devagar:\n\tsleep 5\n")
    DESTINO = f"SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}'"

    def setUp(self):
        super().setUp()
        with (self.run_dir / "projeto.md").open("a") as projeto:
            projeto.write("- vermelho: verificar\n")

    def entregar(self, comando: str) -> tuple[str, str]:
        self.assertEqual(self.rodar("before")[0], 0)
        teste = Base.commitar(self, {"DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n",
                                     "DemoAppTests/Makefile": self.MAKEFILE})
        codigo = Base.commitar(self, {"Sources/A.swift": "let a = 2\n"})
        self.relatorio(codigo, vermelho=[f"{comando} → 2; commit: {teste}; testTres"])
        return teste, codigo

    def build(self) -> tuple[int, list[str]]:
        codigo, linhas = self.rodar("build")
        return codigo, linhas[:-1] if linhas[-1:] and linhas[-1].startswith("não conferido:") else linhas

    def assert_worktree_de_volta(self, commit: str):
        self.assertEqual(self.git(self.wt, "rev-parse", "HEAD"), commit)
        self.assertEqual(self.git(self.wt, "symbolic-ref", "--short", "HEAD"), "feat/x")
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")

    def test_teste_que_falha_sem_o_codigo_e_aceito_e_grava_evidencia(self):
        teste, codigo = self.entregar(f"make -C DemoAppTests test {self.DESTINO}")
        self.assertEqual(self.build(), (0, ["ok"]))
        self.assert_worktree_de_volta(codigo)
        evidencia = (self.run_dir / "round-01-build-vermelho.txt").read_text()
        self.assertIn(f"- commit: {teste}", evidencia)
        self.assertIn("- código: 2", evidencia)

    def test_teste_que_passa_sem_o_codigo_reprova(self):
        teste, codigo = self.entregar(f"make -C DemoAppTests verde {self.DESTINO}")
        resultado, linhas = self.build()
        self.assertEqual(resultado, 1)
        self.assertEqual(len(linhas), 1)
        self.assertTrue(linhas[0].startswith("Vermelho: ") and f"sai com 0 no commit {teste[:12]}" in linhas[0])
        self.assert_worktree_de_volta(codigo)

    def test_comando_que_nao_e_o_teste_alvo_reprova_sem_rodar(self):
        _, codigo = self.entregar("false")
        resultado, linhas = self.build()
        self.assertEqual(resultado, 1)
        self.assertTrue(linhas[0].startswith("Vermelho: 'false' não é o teste_alvo do perfil"))
        self.assertFalse((self.run_dir / "round-01-build-vermelho.txt").exists())
        self.assert_worktree_de_volta(codigo)

    def test_comando_sem_o_destino_da_execucao_reprova(self):
        self.entregar("make -C DemoAppTests test SIM_DESTINATION='platform=iOS Simulator,name=fire-outro'")
        resultado, linhas = self.build()
        self.assertEqual(resultado, 1)
        self.assertIn("sem o destino desta execução", linhas[0])

    def test_timeout_vai_para_o_orquestrador(self):
        _, codigo = self.entregar(f"make -C DemoAppTests devagar {self.DESTINO}")
        antigo, rounds.VERMELHO_TIMEOUT = rounds.VERMELHO_TIMEOUT, 1
        self.addCleanup(setattr, rounds, "VERMELHO_TIMEOUT", antigo)
        resultado, linhas = self.rodar("build")
        self.assertEqual((resultado, linhas[0]), (0, "ok"))
        self.assertIn("vermelho não verificado:", linhas[-1])
        self.assert_worktree_de_volta(codigo)

    def test_sem_vaga_na_fila_vai_para_o_orquestrador(self):
        _, codigo = self.entregar(f"make -C DemoAppTests test {self.DESTINO}")
        with self.no_perfil("envoltorio", self.fila_cheia()):
            resultado, linhas = self.rodar("build")
        self.assertEqual((resultado, linhas[0]), (0, "ok"))
        self.assertIn("vermelho não verificado: sem vaga no envoltório", linhas[-1])
        self.assert_worktree_de_volta(codigo)

    def test_comando_com_palavras_do_teste_alvo_na_ordem(self):
        ex = rounds.Execucao(self.run_dir)
        self.assertTrue(rounds.comando_do_teste_alvo(ex, f"cd {self.wt} && make test-x {self.DESTINO}"))
        self.assertFalse(rounds.comando_do_teste_alvo(ex, f"{self.DESTINO} make test-x"))
        self.assertFalse(rounds.comando_do_teste_alvo(ex, "make test-x"))


class BuildComOntologiaTest(BuildBase):
    ONTOLOGIA = True

    def test_ontology_diff_fica_para_o_orquestrador_com_o_esperado(self):
        self.gravar_contrato(ontologia="- cria: R1\n- muda: R2, R3\n- termos: Foo")
        self.entrega()
        codigo, linhas = self.rodar("build")
        self.assertEqual((codigo, linhas[0]), (0, "ok"))
        self.assertEqual(linhas[-1], (
            f"não conferido: `make -s ontology-diff BASE={self.base}` na worktree, saída 0 e created=cria, "
            "changed=muda, retired=aposenta, terms_changed=termos (cria=R1 muda=R2,R3 aposenta=- termos=term_Foo), "
            "e `fingerprints_in_base: false` dispensa"))

    def test_disponibilidade_vem_da_nota_e_nao_do_makefile_da_worktree(self):
        """Sem Makefile na worktree, a ausência da nota `indisponível na base` ainda pede o `ontology-diff`."""
        self.assertFalse((self.wt / "Makefile").exists())
        self.entrega()
        self.assertTrue(self.rodar("build")[1][-1].startswith("não conferido: `make -s ontology-diff BASE="))

    def test_nota_indisponivel_na_base_desliga_o_item_mesmo_com_o_alvo_no_makefile(self):
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-13T19:08:00Z ontologia: indisponível na base\n")
        self.gravar_contrato(arquivos=("Sources/", "DemoAppTests/", "Makefile"), ontologia="- indisponível na base")
        self.assertEqual(self.rodar("before")[0], 0)
        self.teste_vermelho = self.commitar({"DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"})
        commit = self.commitar({"Sources/A.swift": "let a = 2\n", "Makefile": "ontology-diff:\n\t@true\n"})
        self.relatorio(commit)
        self.assertEqual(self.rodar("build"), (0, ["ok", NAO_CONFERIDO]))


class ComandoDoGateTest(Base):
    def gate(self, comando: str, *, plataforma: bool = False):
        projeto = self.run_dir / "projeto.md"
        linhas = [linha for linha in projeto.read_text().splitlines()
                  if not linha.startswith("- gate_canônico:") and (plataforma or not linha.startswith("- plataforma:"))]
        projeto.write_text("\n".join([*linhas, f"- gate_canônico: {comando}"]) + "\n")

    def casa(self) -> str:
        ex = rounds.Execucao(self.run_dir, "gate_canônico")
        comando = rounds.comando_do_gate(ex)
        self.assertIsNotNone(rounds.gate_esperado(ex).fullmatch(rounds.normalizar(comando)), comando)
        return comando

    def test_com_plataforma_troca_o_placeholder(self):
        self.assertEqual(self.casa(), GATE)

    def test_worktree_com_espaco_e_citada(self):
        run = self.run_dir / "run.md"
        run.write_text(re.sub(r"(?m)^- worktree: .*$", "- worktree: /tmp/a b", run.read_text()))
        self.gate("make -C {WORKTREE} verify")
        self.assertEqual(self.casa(), "make -C '/tmp/a b' verify")
        import assemble
        ex = rounds.Execucao(self.run_dir, "gate_canônico", "teste_alvo")
        with mock.patch.dict(ex.perfil, {"teste_alvo": "make -C {WORKTREE} test"}):
            self.assertEqual(assemble.comando_efetivo(ex, "teste_alvo"), "make -C '/tmp/a b' test")

    def test_worktree_citada_conforme_as_aspas_do_perfil(self):
        run = self.run_dir / "run.md"
        texto = run.read_text()
        casos = [("make -C {WORKTREE} verify", "/tmp/a'b", 2),
                 ('make -C "{WORKTREE}" verify', "/tmp/a b", 2),
                 ('make -C "{WORKTREE}" verify', '/tmp/a"b $x', 2),
                 ("sh '{WORKTREE}/x.sh'", "/tmp/a'b", 1)]
        for gate, worktree, indice in casos:
            with self.subTest(gate=gate, worktree=worktree):
                run.write_text(re.sub(r"(?m)^- worktree: .*$", lambda _: f"- worktree: {worktree}", texto))
                self.gate(gate)
                comando = self.casa()
                esperado = worktree + ("/x.sh" if gate.startswith("sh") else "")
                # o próprio sh é o oráculo: o shlex não tira a barra de `\$` dentro de aspas duplas
                palavra = subprocess.run(["sh", "-c", f'set -- {comando}; printf %s "${indice + 1}"'],
                                         capture_output=True, text=True, check=True).stdout
                self.assertEqual(palavra, esperado, comando)

    def test_sem_plataforma_nao_troca_o_hifen(self):
        self.gate("printf -- 'Executed 3 tests\\n'")
        self.assertEqual(self.casa(), "printf -- 'Executed 3 tests\\n'")

    def test_nota_gate_canonico_efetivo_vence_o_perfil(self):
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-13T19:08:00Z gate_canônico efetivo: printf -- x\n")
        self.assertEqual(self.casa(), "printf -- x")

    def test_worktree_vira_o_caminho_da_worktree_com_e_sem_plataforma(self):
        with self.subTest(plataforma=True):
            self.gate("make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULADOR}' WT={WORKTREE}",
                      plataforma=True)
            self.assertEqual(self.casa(), f"{GATE} WT={self.wt}")
        with self.subTest(plataforma=False):
            self.gate("ls {WORKTREE}")
            self.assertEqual(self.casa(), f"ls {self.wt}")

    def test_base_sha_vira_o_sha_da_base_de_run_md(self):
        # em base de épico, o gate do demo-ios compara convenções com a base da execução, não com origin/main
        self.gate("make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULADOR}' DDD_BASE_REF={BASE_SHA}",
                  plataforma=True)
        self.assertEqual(self.casa(), f"{GATE} DDD_BASE_REF={self.base}")

    def test_placeholder_que_sobra_levanta_uso(self):
        self.gate("make verify DESTINO={OUTRO}")
        with self.assertRaisesRegex(request.Uso, r"\{OUTRO\}"):
            rounds.comando_do_gate(rounds.Execucao(self.run_dir, "gate_canônico"))


class QaBase(Base):
    def setUp(self):
        super().setUp()
        self.commit = self.commitar()
        self.gravar_run(fase="qa")
        for nome in ("e1", "e2"):
            (self.run_dir / "evidence" / f"r01-{nome}.txt").write_text("ok\n")

    def relatorio(self, nome: str = "round-01-qa.md", veredito: str = "PASS", tabela: str | None = None,
                  comandos: str | None = None, sintoma: str = "", extra: str = "", **troca) -> Path:
        campos = {"execução": RUN_ID, "rodada": "01", "contrato": "contract-r1.md", "commit": self.commit,
                  "veredito": veredito}
        campos.update(troca)
        cabecalho = "".join(f"- {k}: {v}\n" for k, v in campos.items() if v is not None)
        tabela = tabela if tabela is not None else ("| E1 | PASS | evidence/r01-e1.txt |\n"
                                                    "| E2 | PASS | evidence/r01-e2.txt |\n")
        comandos = comandos if comandos is not None else COMANDOS_QA
        alvo = self.run_dir / nome
        alvo.write_text(f"# QA rodada 01\n{cabecalho}\n| Exp | Resultado | Evidência |\n|---|---|---|\n{tabela}\n"
                        f"## Comandos\n{comandos}## Sintoma\n{sintoma}## Observações\n- -\n{extra}")
        return alvo

    def resultado(self, *extra: str) -> tuple[int, list[str], list[str]]:
        codigo, linhas = self.rodar("qa", *extra)
        self.assertEqual(linhas[-1][:14], "não conferido:")
        return codigo, linhas[:-1], linhas[-1:]


class QaTest(QaBase):
    def test_pass_formal(self):
        self.relatorio()
        codigo, linhas, pendente = self.resultado()
        self.assertEqual((codigo, linhas, pendente), (0, ["ok", "resultado: PASS formal"], [NAO_CONFERIDO]))

    def test_pass_nao_depende_do_gate(self):
        """O gate canônico é da revisão: o `PASS` vale sem nota, sem evidência e sem citação do log."""
        self.relatorio(comandos=f"- {COMANDO_QA}\n")
        self.assertNotIn("gate r01", (self.run_dir / "run.md").read_text())
        self.assertEqual(self.resultado()[:2], (0, ["ok", "resultado: PASS formal"]))

    def test_pass_com_crases_e_negrito_nas_celulas_e_no_comando(self):
        self.relatorio(veredito="`PASS`", tabela="| `E1` | **PASS** | `evidence/r01-e1.txt` |\n| E2 | PASS | evidence/r01-e2.txt |\n",
                       comandos=f"- `{COMANDO_QA.split(' → ')[0]}` → 0; 42 testes\n- `cat {LOG_GATE}` → 0\n")
        self.assertEqual(self.resultado()[:2], (0, ["ok", "resultado: PASS formal"]))

    def defeito(self, *problemas: str, **kw):
        codigo, linhas, pendente = self.resultado()
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas, [*problemas, "resultado: defeito formal"])
        self.assertEqual(pendente, [NAO_CONFERIDO])

    def test_relatorio_ausente(self):
        self.defeito(f"relatório ausente: {self.run_dir / 'round-01-qa.md'}")

    def test_veredito_fora_de_maiusculas(self):
        self.relatorio(veredito="pass")
        self.defeito("veredito: 'pass', esperado PASS, FAIL ou BLOCKED em maiúsculas")

    def test_execucao_rodada_contrato_divergentes(self):
        for campo, valor, esperado in (("execução", OUTRO, RUN_ID), ("rodada", "02", "01"),
                                       ("contrato", "contract-r2.md", "contract-r1.md")):
            with self.subTest(campo):
                self.relatorio(**{campo: valor})
                self.defeito(f"{campo}: {valor!r}, run.md tem {esperado!r}")

    def test_commit_diferente_do_head(self):
        self.relatorio(commit=self.base)
        self.defeito(f"commit: {self.base!r}, HEAD da worktree é {self.commit}")

    def test_worktree_suja_depois_do_qa(self):
        self.relatorio()
        self.escrever(self.wt, "lixo.txt", "x")
        self.defeito("git status --porcelain da worktree não está vazio: ?? lixo.txt")

    def test_expectativa_sem_linha_ou_nao_pass(self):
        self.relatorio(tabela="| E1 | PASS | evidence/r01-e1.txt |\n")
        self.defeito("E2: sem linha na tabela do relatório")
        self.relatorio(tabela="| E1 | PASS | evidence/r01-e1.txt |\n| E2 | FAIL | evidence/r01-e2.txt |\n")
        self.defeito("E2: resultado 'FAIL', esperado 'PASS'")

    def test_evidencia_de_outra_rodada_ou_inexistente(self):
        self.relatorio(tabela="| E1 | PASS | evidence/r02-e1.txt |\n| E2 | PASS | evidence/r01-e2.txt |\n")
        self.defeito("E1: evidência 'evidence/r02-e1.txt', esperado evidence/r01-<arquivo>")
        self.relatorio(tabela="| E1 | PASS | evidence/r01-e1.txt |\n| E2 | PASS | evidence/r01-faltou.txt |\n")
        self.defeito(f"E2: evidência ausente: {self.run_dir / 'evidence/r01-faltou.txt'}")
        self.relatorio(tabela="| E1 | PASS | evidence/r01-../../x |\n| E2 | PASS | evidence/r01-e2.txt |\n")
        self.defeito("E1: evidência 'evidence/r01-../../x', esperado evidence/r01-<arquivo>")

    def test_celula_de_evidencia_com_varios_arquivos(self):
        """Caso real PROJ-310 r03: `evidence/r03-e4.txt, evidence/r03-e4-mutations.txt` numa célula só."""
        (self.run_dir / "evidence" / "r01-e1-mutations.txt").write_text("ok\n")
        (self.run_dir / "evidence" / "r01-verify.log").write_text("ok\n")
        self.relatorio(tabela="| E1 | PASS | evidence/r01-e1.txt, evidence/r01-e1-mutations.txt |\n"
                              "| E2 | PASS | `evidence/r01-e2.txt` evidence/r01-verify.log |\n")
        self.assertEqual(self.resultado()[:2], (0, ["ok", "resultado: PASS formal"]))
        self.relatorio(tabela="| E1 | PASS | evidence/r01-e1.txt, evidence/r01-faltou.log |\n"
                              "| E2 | PASS | evidence/r01-e2.txt, evidence/r02-outra.txt |\n")
        self.defeito(f"E1: evidência ausente: {self.run_dir / 'evidence/r01-faltou.log'}",
                     "E2: evidência 'evidence/r02-outra.txt', esperado evidence/r01-<arquivo>")

    def test_zero_testes(self):
        self.relatorio(comandos=f"{COMANDOS_QA}- make test-x → 0; 0 testes executados\n")
        self.defeito("menção a zero testes: '- make test-x → 0; 0 testes executados'")
        self.relatorio(comandos=f"{COMANDOS_QA}- {COMANDO_QA}, 0 testes falharam\n- make y → 0; 10 testes\n")
        self.assertEqual(self.resultado()[:2], (0, ["ok", "resultado: PASS formal"]))

    def test_zero_testes_do_swift_testing_com_contagem_positiva(self):
        """O `swift test` imprime o "0 tests" do runner Swift Testing quando o pacote só tem XCTest; o
        QA comenta a linha e o reask custava ~US$ 0,25 por execução. Com contagem positiva no relatório, não é defeito."""
        for linha in ('- A linha "Test run with 0 tests" do Swift Testing é só o runner; os testes são XCTest.\n',
                      "- swift-testing: 0 testes (sem suítes)\n"):
            with self.subTest(linha=linha):
                self.relatorio(extra=linha)
                self.assertEqual(self.resultado()[:2], (0, ["ok", "resultado: PASS formal"]))

    def test_zero_testes_do_swift_testing_sem_contagem_positiva(self):
        """Pacote só com Swift Testing que rodou zero testes: nenhuma contagem positiva, segue defeito."""
        self.relatorio(comandos=f"- make test-file ARQ=ATests → 0\n- conferi {LOG_GATE} → 0\n",
                       extra="- Swift Testing: 0 testes\n")
        self.defeito("menção a zero testes: '- Swift Testing: 0 testes'")

    def test_zero_testes_do_swift_testing_com_contagem_so_fora_de_comandos(self):
        """A contagem que isenta é a de comando executado (`## Comandos`); "o contrato pede 2 testes" não conta."""
        self.relatorio(comandos=f"- make test-file ARQ=ATests → 0\n- conferi {LOG_GATE} → 0\n",
                       extra="- SwiftTesting: 0 testes\n- o contrato pede 2 testes novos\n")
        self.defeito("menção a zero testes: '- SwiftTesting: 0 testes'")
        self.relatorio(comandos=f"- make test-file ARQ=ATests → 0; 1 teste\n- conferi {LOG_GATE} → 0\n",
                       extra="- SwiftTesting: 0 testes\n")
        self.assertEqual(self.resultado()[:2], (0, ["ok", "resultado: PASS formal"]))

    def test_fail_e_blocked_nao_pedem_reask(self):
        self.relatorio(veredito="FAIL", tabela="| E1 | FAIL | evidence/r01-e1.txt |\n| E2 | PASS | evidence/r01-e2.txt |\n",
                       sintoma="- E1: testSalvaOffline: não salva sem rede\n- baseline: make verify: erro de link\n")
        codigo, linhas, pendente = self.resultado()
        self.assertEqual((codigo, linhas), (1, ["resultado: FAIL", "impressão digital: E1: testSalvaOffline",
                                                 "impressão digital: baseline: make verify"]))
        self.assertEqual(pendente, [NAO_CONFERIDO])
        self.relatorio(veredito="BLOCKED", sintoma="- E1: x: y\n")
        codigo, linhas, pendente = self.resultado()
        self.assertEqual((codigo, linhas, pendente), (1, ["resultado: BLOCKED"], [NAO_CONFERIDO]))

    def test_fail_sem_sintoma(self):
        self.relatorio(veredito="FAIL")
        self.assertEqual(self.resultado()[:2], (1, ["resultado: FAIL", "impressão digital: -"]))

    def test_fail_repete_impressao_digital_de_rodada_anterior(self):
        self.relatorio(veredito="FAIL", sintoma="- E1: testA: sintoma velho\n- E2: testB: outro\n")
        self.gravar_run(rodada="02", fase="qa")
        (self.run_dir / "round-01-qa-reask.md").write_text(
            "# QA\n- execução: x\n- veredito: FAIL\n## Sintoma\n- E1: testA: reask\n")
        self.relatorio(nome="round-02-qa.md", veredito="FAIL", rodada="02",
                       sintoma="- E1: testA: sintoma novo\n- E2: testC: diferente\n")
        codigo, linhas, pendente = self.resultado()
        self.assertEqual((codigo, linhas), (1, ["resultado: FAIL",
                                                "impressão digital: E1: testA; já apareceu em FAIL da rodada 01",
                                                "impressão digital: E2: testC"]))
        self.assertEqual(pendente, ["não conferido: equivalência do sintoma com o de FAIL de rodada anterior"])

    def test_rodada_anterior_pass_nao_conta(self):
        (self.run_dir / "round-01-qa.md").write_text("# QA\n- veredito: PASS\n## Sintoma\n- E1: testA: x\n")
        self.gravar_run(rodada="02", fase="qa")
        self.relatorio(nome="round-02-qa.md", veredito="FAIL", rodada="02", sintoma="- E1: testA: y\n")
        self.assertEqual(self.resultado()[:2], (1, ["resultado: FAIL", "impressão digital: E1: testA"]))

    def test_reask(self):
        self.relatorio(nome="round-01-qa-reask.md")
        self.assertEqual(self.resultado("--report", "round-01-qa-reask.md")[:2],
                         (0, ["ok", "resultado: PASS formal"]))
        self.assertEqual(self.rodar("qa", "--report", "round-01-qa-outro.md")[0], 2)

    def test_perfil_sem_gate_ou_contrato_ausente_saem_com_2(self):
        self.relatorio()
        (self.run_dir / "contract-r1.md").unlink()
        self.assertEqual(self.rodar("qa")[0], 2)

    def test_nunca_grava_run_md_nem_altera_worktree(self):
        self.relatorio()
        run_md = (self.run_dir / "run.md").read_text()
        self.resultado()
        self.assertEqual((self.run_dir / "run.md").read_text(), run_md)
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")


class EnvioTest(Base):
    """`rounds.py submit`: o handoff só aparece com o gate em 0 e uma revisão, os dois no `HEAD` validado."""

    def setUp(self):
        super().setUp()
        self.commit = self.validado = self.commitar()
        self.gate()
        self.review()

    def gate(self, codigo: str = "0", nota: str | None = "gate r01", log: str | None = "ok\n",
             commit: str | None = "HEAD", comando: str | None = GATE):
        """O gate do Orquestrador (`modos/revisao.md`): a nota de `## Notas` e a evidência da rodada, que começa
        por `commit: <SHA>` e `$ <comando>`; `log=""` grava o arquivo vazio e `log=None` não o grava."""
        arquivo = self.run_dir / "evidence" / "r01-gate-orquestrador.txt"
        arquivo.unlink(missing_ok=True)
        self.gravar_run(fase="revisao")  # recomeça `## Notas`, sem a nota do gate anterior
        arquivo_run = self.run_dir / "run.md"
        arquivo_run.write_text(arquivo_run.read_text().replace(
            "\n## Notas", f"- último commit validado: {self.validado}\n\n## Notas", 1))
        if log:
            cabecalho = (f"commit: {self.commit if commit == 'HEAD' else commit}\n" if commit else "")
            arquivo.write_text(cabecalho + (f"$ {comando}\n" if comando else "") + log)
        elif log is not None:
            arquivo.write_text("")
        if nota is not None:
            with (self.run_dir / "run.md").open("a") as run:
                run.write(f"- 2026-11-13T19:40:00Z {nota}: {codigo}\n")

    def review(self, nome: str = "review-01.md", commit: str | None = None):
        (self.run_dir / nome).write_text(f"# Revisão\n- commit: {commit or self.commit}\n- veredito: APROVA\n")

    def defeito(self, *problemas: str):
        codigo, linhas = self.rodar("submit")
        self.assertEqual((codigo, linhas), (1, list(problemas)))

    def test_gate_e_revisao_no_head_liberam(self):
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))

    def test_sem_revisao(self):
        (self.run_dir / "review-01.md").unlink()
        self.defeito("nenhum review-NN.md: o envio exige revisão")

    def test_revisao_de_outro_commit(self):
        self.review(commit=self.base)
        self.defeito(f"review-01.md é do commit {self.base!r}, HEAD da worktree é {self.commit}")

    def test_vale_a_ultima_revisao_e_o_retry_vence(self):
        self.review(commit=self.base)
        self.review("review-01-retry.md")
        self.assertEqual(self.rodar("submit")[0], 0)
        self.review("review-02.md", commit=self.base)
        self.defeito(f"review-02.md é do commit {self.base!r}, HEAD da worktree é {self.commit}")

    def test_commit_novo_depois_da_revisao_recusa(self):
        velho, novo = self.commit, self.commitar({"Sources/A.swift": "let a = 9\n"})
        self.defeito(f"gate do Orquestrador com commit {velho!r}, HEAD da worktree é {novo}",
                     f"último commit validado {velho!r}, HEAD da worktree é {novo}",
                     f"review-01.md é do commit {velho!r}, HEAD da worktree é {novo}")

    def test_worktree_suja(self):
        self.escrever(self.wt, "lixo.txt", "x")
        self.defeito("git status --porcelain da worktree não está vazio: ?? lixo.txt")

    def test_gate_do_orquestrador_ausente(self):
        arquivo = self.run_dir / "evidence" / "r01-gate-orquestrador.txt"
        self.gate(nota=None)
        self.defeito("gate do Orquestrador sem a nota `gate r01: <código>` em ## Notas")
        self.gate(log=None)
        self.defeito(f"gate do Orquestrador sem {arquivo} (ausente ou vazio)")
        self.gate(log="")
        self.defeito(f"gate do Orquestrador sem {arquivo} (ausente ou vazio)")
        self.gate(nota=None, log=None)
        self.defeito("gate do Orquestrador sem a nota `gate r01: <código>` em ## Notas",
                     f"gate do Orquestrador sem {arquivo} (ausente ou vazio)")

    def test_gate_do_orquestrador_diferente_de_zero_nao_vale(self):
        self.gate(codigo="2")  # a última nota da rodada vale
        self.defeito("gate do Orquestrador → código 2, esperado 0")
        self.gate(codigo="0")
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))

    def test_nota_do_gate_de_execucao_antiga_e_de_outra_rodada(self):
        self.gate(nota="gate reexecutado r01")  # a nota da reexecução antiga não vale como a do gate
        self.defeito("gate do Orquestrador sem a nota `gate r01: <código>` em ## Notas")
        self.gate(nota="gate r02")  # a nota de outra rodada não vale
        self.defeito("gate do Orquestrador sem a nota `gate r01: <código>` em ## Notas")
        self.gate(nota="gate_canônico efetivo", codigo=GATE)  # outra nota, não é a do gate
        self.defeito("gate do Orquestrador sem a nota `gate r01: <código>` em ## Notas")

    def test_contagem_de_testes_do_log_do_gate_fica_com_o_revisor(self):
        """O log real mistura contadores (xcsift, Swift Testing, bundle vazio): o script não o varre."""
        self.gate(log="✔ Test run with 0 tests passed after 0.001 seconds.\npassed_tests: 1891\n")
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))

    def test_gate_de_outro_head(self):
        """A evidência traz o SHA do HEAD avaliado: gate de outro commit não vale."""
        self.gate(commit=self.base)
        self.defeito(f"gate do Orquestrador com commit {self.base!r}, HEAD da worktree é {self.commit}")
        self.gate(commit=None)
        self.defeito("gate do Orquestrador sem a linha `commit: <SHA>` na evidência")

    def test_gate_com_comando_ou_destino_de_outra_execucao(self):
        """Do gate removido do QA: o comando da evidência é o `gate_canônico` da execução, com o destino dela."""
        self.gate(comando="make verify-lite")
        self.defeito("gate do Orquestrador com comando 'make verify-lite', esperado o gate_canônico da execução")
        self.gate(comando=None)
        self.defeito("gate do Orquestrador sem a linha `$ <comando>` na evidência")
        self.gate(comando=GATE.replace(RUN_ID, OUTRO))
        self.defeito(f"gate do Orquestrador com destino 'fire-{OUTRO}', que não é desta execução "
                     f"({RUN_ID} ou UDID registrado em ambiente.md)")
        self.gate(comando=GATE.replace(f"name=fire-{RUN_ID}", f"id={UDID}"))
        self.defeito("gate do Orquestrador com comando "
                     f"{GATE.replace(f'name=fire-{RUN_ID}', f'id={UDID}')!r}, esperado o gate_canônico da execução")

    def test_destino_do_gate_pode_ser_valor_de_campo_de_recurso(self):
        """O destino que o `ambiente.md` registra para a execução (aqui o UDID) vale como o RUN_ID."""
        (self.run_dir / "ambiente.md").write_text(f"- worktree: {self.wt}\n- simulador: {UDID}\n- teardown: x\n")
        self.gate(comando=GATE.replace(f"fire-{RUN_ID}", UDID))
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))
        self.gate(comando=GATE.replace(f"fire-{RUN_ID}", OUTRO_UDID))
        self.defeito(f"gate do Orquestrador com destino {OUTRO_UDID!r}, que não é desta execução "
                     f"({RUN_ID} ou UDID registrado em ambiente.md)")

    def test_gate_efetivo_da_nota_substitui_o_do_perfil(self):
        self.gate(comando="make verify-lite")
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-13T19:41:00Z gate_canônico efetivo: make verify-lite\n")
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))


class QaReduzidoTest(QaBase):
    """QA reduzido (etapa 5): a rodada 02 só muda teste sobre o commit com `PASS` da rodada 01."""

    def setUp(self):
        super().setUp()
        self.relatorio()  # PASS da r01 no commit validado
        self.anterior = self.commit
        self.novo = self.commitar({"DemoAppTests/ATests.swift": TESTES + "func testQuatro() {}\n"})
        (self.run_dir / "evidence" / "r02-e1.txt").write_text("ok\n")
        (self.run_dir / "evidence" / "r02-discrimina.txt").write_text("sem o fundo falha; com o fundo passa\n")
        self.preparar()

    def preparar(self, nota: str | None = None, contrato: str = "contract-r1.md"):
        """Run na r02 com o gate do Orquestrador (r02) e a nota do QA reduzido."""
        notas = nota if nota is not None else f"- 2026-11-14T10:00:00Z qa reduzido r02: {self.anterior}..{self.novo}\n"
        self.gravar_run(rodada="02", fase="qa")
        texto = (self.run_dir / "run.md").read_text().replace("contract-r1.md", contrato)
        (self.run_dir / "run.md").write_text(texto + notas + "- 2026-11-14T10:05:00Z gate r02: 0\n")
        (self.run_dir / "evidence" / "r02-gate-orquestrador.txt").write_text(f"commit: {self.novo}\n$ {GATE}\nok\n")

    def reduzido(self, tabela: str | None = None, **troca):
        tabela = tabela if tabela is not None else ("| E1 | PASS | evidence/r02-e1.txt |\n"
                                                    "| E2 | PASS | herdada r01 |\n")
        self.relatorio("round-02-qa.md", tabela=tabela, comandos=COMANDOS_QA.replace("r01", "r02"),
                       **{"rodada": "02", "commit": self.novo, **troca})

    def defeito(self, *esperados: str):
        codigo, linhas = self.rodar("qa")
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas[-2], "resultado: defeito formal")
        for esperado in esperados:
            self.assertIn(esperado, linhas)

    def test_pass_formal_com_expectativa_herdada(self):
        self.reduzido()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "resultado: PASS formal", NAO_CONFERIDO]))

    def test_herdada_sem_a_nota(self):
        self.preparar(nota="")
        self.reduzido()
        self.defeito("qa reduzido: sem a nota `qa reduzido r02: <SHA anterior>..<SHA>` em ## Notas")

    def test_diff_que_toca_producao(self):
        self.novo = self.commitar({"Sources/A.swift": "let a = 3\n"})
        self.preparar()
        self.reduzido()
        self.defeito("qa reduzido: o diff toca fora de testes_caminhos: Sources/A.swift")

    def test_sem_contraprova(self):
        (self.run_dir / "evidence" / "r02-discrimina.txt").unlink()
        self.reduzido()
        codigo, linhas = self.rodar("qa")
        self.assertEqual(codigo, 1)
        self.assertTrue(any(l.startswith("qa reduzido: contraprova ausente ou vazia") for l in linhas))

    def test_sem_expectativa_com_evidencia_propria(self):
        self.reduzido(tabela="| E1 | PASS | herdada r01 |\n| E2 | PASS | herdada r01 |\n")
        self.defeito("qa reduzido: nenhuma expectativa com evidência da própria rodada")

    def test_herdada_de_rodada_sem_pass_herdado(self):
        self.reduzido(tabela="| E1 | PASS | evidence/r02-e1.txt |\n| E2 | PASS | herdada r03 |\n")
        self.defeito("E2: herdada de r03, mas o PASS herdado é o da r01")

    def test_herdada_de_expectativa_sem_pass_na_rodada_de_origem(self):
        self.commit = self.anterior
        self.relatorio(tabela="| E1 | PASS | evidence/r01-e1.txt |\n")
        self.reduzido()
        self.defeito("E2: sem PASS na r01")

    def test_nota_que_nao_termina_no_head(self):
        self.preparar(nota=f"- 2026-11-14T10:00:00Z qa reduzido r02: {self.anterior}..{self.anterior}\n")
        self.reduzido()
        codigo, linhas = self.rodar("qa")
        self.assertEqual(codigo, 1)
        self.assertTrue(any(l.startswith(f"qa reduzido: a nota termina em {self.anterior}") for l in linhas))

    def test_partida_sem_relatorio_pass(self):
        self.preparar(nota=f"- 2026-11-14T10:00:00Z qa reduzido r02: {self.base}..{self.novo}\n")
        self.reduzido()
        self.defeito(f"qa reduzido: nenhum relatório PASS de rodada anterior com commit {self.base}")

    def test_contrato_mudou_desde_o_pass_herdado(self):
        (self.run_dir / "contract-r2.md").write_text((self.run_dir / "contract-r1.md").read_text())
        self.preparar(contrato="contract-r2.md")
        self.reduzido(contrato="contract-r2.md")
        self.defeito("qa reduzido: o contrato mudou desde o PASS herdado")

    def test_sem_herdada_a_rodada_segue_o_qa_completo(self):
        (self.run_dir / "evidence" / "r02-e2.txt").write_text("ok\n")
        self.reduzido(tabela="| E1 | PASS | evidence/r02-e1.txt |\n| E2 | PASS | evidence/r02-e2.txt |\n")
        self.assertEqual(self.rodar("qa"), (0, ["ok", "resultado: PASS formal", NAO_CONFERIDO]))


class QaProporcionalTest(QaBase):
    """QA proporcional (etapa 5, passo 7): a rodada 02 corrige achado menor de review-01 sobre o `PASS` da r01."""

    AJUSTE = '- 2026-12-08T10:00:00Z ajuste review-01: "corrigir F1"\n'
    HERANCA = "- E2: o diff só toca Sources/A.swift, fora do fluxo de E2\n"

    def setUp(self):
        super().setUp()
        self.relatorio()  # PASS da r01 no commit validado
        self.anterior = self.commit
        self.novo = self.commitar({"Sources/A.swift": "let a = 3\n"})
        (self.run_dir / "evidence" / "r02-e1.txt").write_text("ok\n")
        self.review("| F1 | menor | Sources/A.swift:1 | x | y |\n")
        self.preparar()

    def review(self, linhas: str):
        (self.run_dir / "review-01.md").write_text(
            f"# Revisão 01\n- execução: {RUN_ID}\n- revisão: 01\n- commit: {self.anterior}\n- veredito: PEDE-MUDANÇAS\n\n"
            f"| Id | Severidade | Local | Achado | Sugestão |\n|---|---|---|---|---|\n{linhas}")

    def preparar(self, nota: str | None = None, decisao: str | None = None, rodada: str = "02",
                 contrato: str = "contract-r1.md"):
        notas = nota if nota is not None else (
            f"- 2026-12-08T10:01:00Z qa proporcional r{rodada}: {self.anterior}..{self.novo} (review-01)\n")
        self.gravar_run(rodada=rodada, fase="qa")
        texto = (self.run_dir / "run.md").read_text().replace("contract-r1.md", contrato)
        (self.run_dir / "run.md").write_text(texto + notas + f"- 2026-12-08T10:05:00Z gate r{rodada}: 0\n\n"
                                             "## Decisões\n" + (self.AJUSTE if decisao is None else decisao))
        (self.run_dir / "evidence" / f"r{rodada}-gate-orquestrador.txt").write_text(
            f"commit: {self.novo}\n$ {GATE}\nok\n")

    def proporcional(self, tabela: str | None = None, heranca: str | None = None, rodada: str = "02", **troca):
        tabela = tabela if tabela is not None else (f"| E1 | PASS | evidence/r{rodada}-e1.txt |\n"
                                                    "| E2 | PASS | herdada r01 |\n")
        self.relatorio(f"round-{rodada}-qa.md", tabela=tabela, comandos=COMANDOS_QA.replace("r01", f"r{rodada}"),
                       extra="\n## Herança\n" + (self.HERANCA if heranca is None else heranca),
                       **{"rodada": rodada, "commit": self.novo, **troca})

    def defeito(self, *esperados: str):
        codigo, linhas = self.rodar("qa")
        self.assertEqual(codigo, 1, linhas)
        self.assertEqual(linhas[-2], "resultado: defeito formal")
        for esperado in esperados:
            self.assertIn(esperado, linhas)

    def test_pass_formal_com_correcao_de_producao(self):
        self.proporcional()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "resultado: PASS formal", NAO_CONFERIDO]))

    def test_herdada_sem_linha_em_heranca(self):
        self.proporcional(heranca="")
        self.defeito("qa proporcional: E2 herdada sem motivo em ## Herança")

    def test_heranca_sem_motivo(self):
        self.proporcional(heranca="- E2:\n")
        self.defeito("qa proporcional: E2 herdada sem motivo em ## Herança")

    def test_achado_bloqueante_selecionado(self):
        self.review("| F1 | bloqueante | Sources/A.swift:1 | x | y |\n")
        self.proporcional()
        self.defeito("qa proporcional: a seleção de review-01 inclui bloqueante")

    def test_bloqueante_no_singular_nao_seleciona(self):
        self.preparar(decisao='- 2026-12-08T10:00:00Z ajuste review-01: "corrigir F1 (não é bloqueante)"\n')
        self.proporcional()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "resultado: PASS formal", NAO_CONFERIDO]))

    def test_heranca_com_id_entre_crases(self):
        self.proporcional(heranca="- `E2`: o diff só toca Sources/A.swift\n")
        self.assertEqual(self.rodar("qa"), (0, ["ok", "resultado: PASS formal", NAO_CONFERIDO]))

    def test_selecao_por_texto_com_bloqueantes(self):
        self.review("| F1 | menor | Sources/A.swift:1 | x | y |\n| F2 | bloqueante | Sources/A.swift:1 | x | y |\n")
        self.preparar(decisao='- 2026-12-08T10:00:00Z ajuste review-01: "Corrigir todos os bloqueantes"\n')
        self.proporcional()
        self.defeito("qa proporcional: a seleção de review-01 inclui bloqueante")

    def test_vale_a_ultima_decisao_de_ajuste(self):
        self.review("| F1 | menor | Sources/A.swift:1 | x | y |\n| F2 | bloqueante | Sources/A.swift:1 | x | y |\n")
        self.preparar(decisao='- 2026-12-08T09:00:00Z ajuste review-01: "corrigir F2"\n' + self.AJUSTE)
        self.proporcional()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "resultado: PASS formal", NAO_CONFERIDO]))

    def test_sem_decisao_de_ajuste(self):
        self.preparar(decisao="")
        self.proporcional()
        self.defeito("qa proporcional: sem a decisão `ajuste review-01` em ## Decisões")

    def test_review_inexistente(self):
        (self.run_dir / "review-01.md").unlink()
        self.proporcional()
        self.defeito("qa proporcional: review-01.md ausente")

    def test_review_retry_vale_mais_que_o_nome_base(self):
        (self.run_dir / "review-01-retry.md").write_text(
            (self.run_dir / "review-01.md").read_text().replace("| F1 | menor |", "| F1 | bloqueante |"))
        self.proporcional()
        self.defeito("qa proporcional: a seleção de review-01 inclui bloqueante")

    def test_so_o_retry_existe(self):
        (self.run_dir / "review-01.md").rename(self.run_dir / "review-01-retry.md")
        self.proporcional()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "resultado: PASS formal", NAO_CONFERIDO]))

    def test_selecao_sem_ids(self):
        self.review("| F1 | bloqueante | Sources/A.swift:1 | x | y |\n")
        self.preparar(decisao='- 2026-12-08T10:00:00Z ajuste review-01 (piloto): "Corrigir uma seleção"\n')
        self.proporcional()
        self.defeito("qa proporcional: a seleção de review-01 não chega a achado")

    def test_ajuste_posterior_de_outra_origem(self):
        self.preparar(decisao=self.AJUSTE + '- 2026-12-08T11:00:00Z ajuste final (piloto): "corrigir o texto"\n')
        self.proporcional()
        self.defeito("qa proporcional: a última decisão de ajuste é `ajuste final`, não `ajuste review-01`")

    def test_fail_depois_do_pass_herdado(self):
        self.relatorio("round-02-qa.md", veredito="FAIL", rodada="02", commit=self.novo)
        self.preparar(rodada="03")
        self.proporcional(rodada="03")
        self.defeito("qa proporcional: FAIL na r02 depois do PASS herdado da r01")

    def test_diff_com_teste_exige_contraprova(self):
        self.novo = self.commitar({"DemoAppTests/ATests.swift": TESTES + "func testQuatro() {}\n"})
        self.preparar()
        self.proporcional()
        codigo, linhas = self.rodar("qa")
        self.assertEqual(codigo, 1)
        self.assertTrue(any(l.startswith("qa proporcional: contraprova ausente ou vazia") for l in linhas), linhas)

    def test_contrato_mudou(self):
        (self.run_dir / "contract-r2.md").write_text((self.run_dir / "contract-r1.md").read_text())
        self.preparar(contrato="contract-r2.md")
        self.proporcional(contrato="contract-r2.md")
        self.defeito("qa proporcional: o contrato mudou desde o PASS herdado")

    def test_sem_nota_da_rodada(self):
        self.preparar(nota=f"- 2026-12-08T10:01:00Z qa proporcional r03: {self.anterior}..{self.novo} (review-01)\n")
        self.proporcional()
        self.defeito("qa reduzido: sem a nota `qa reduzido r02: <SHA anterior>..<SHA>` em ## Notas")


class ObstaculosTest(Base):
    def relatorio(self, nome: str, *linhas: str):
        corpo = "".join(f"- {l}\n" for l in linhas) or "-\n"
        (self.run_dir / nome).write_text(f"# Rodada\n- execução: {RUN_ID}\n## Obstáculos\n{corpo}## Observações\n- -\n")

    def obstaculos(self, papel: str) -> tuple[int, list[str]]:
        return self.rodar("obstacles", papel)

    def test_rodada_01_imprime_so_traco(self):
        self.relatorio("round-01-build.md", "make x → erro; contorno: y; fonte: z")
        self.assertEqual(self.obstaculos("Programador"), (0, ["-"]))
        self.assertEqual(self.obstaculos("QA"), (0, ["-"]))

    def test_rodada_03_traz_rodadas_anteriores_sem_duplicata_a_mais_recente_primeiro(self):
        self.gravar_run(rodada="03")
        self.relatorio("round-01-qa.md", "velho → a", "repetido → b", "nenhum", "-")
        self.relatorio("round-02-qa.md", "novo → c", "repetido → b")
        self.relatorio("round-03-qa.md", "vigente → d")
        self.assertEqual(self.obstaculos("QA"), (0, ["- novo → c", "- repetido → b", "- velho → a"]))

    def test_relatorio_de_retry_vence(self):
        self.gravar_run(rodada="02")
        self.relatorio("round-01-qa.md", "original → a")
        self.relatorio("round-01-qa-reask.md", "refeito → b")
        self.assertEqual(self.obstaculos("QA"), (0, ["- refeito → b"]))

    def test_teto_de_dez_linhas(self):
        self.gravar_run(rodada="02")
        self.relatorio("round-01-qa.md", *[f"passo {i} → erro" for i in range(15)])
        codigo, linhas = self.obstaculos("QA")
        self.assertEqual((codigo, len(linhas)), (0, 10))
        self.assertEqual(linhas[0], "- passo 0 → erro")

    def test_programador_descarta_id_de_expectations_e_run_dir_e_conta(self):
        self.gravar_run(rodada="02")
        self.relatorio("round-01-build.md", "teste da E2 falha → x", f"abre {self.run_dir}/a → y", "make z → w")
        self.assertEqual(self.obstaculos("Programador"), (0, ["- make z → w", "descartados: 2"]))

    def test_qa_mantem_linha_com_id_de_expectations(self):
        self.gravar_run(rodada="02")
        self.relatorio("round-01-qa.md", "E1 não roda → x")
        self.assertEqual(self.obstaculos("QA"), (0, ["- E1 não roda → x"]))

    def test_papeis_nao_se_misturam(self):
        self.gravar_run(rodada="02")
        self.relatorio("round-01-build.md", "do build → a")
        self.relatorio("round-01-qa.md", "do qa → b")
        self.assertEqual(self.obstaculos("Programador"), (0, ["- do build → a"]))
        self.assertEqual(self.obstaculos("QA"), (0, ["- do qa → b"]))

    def test_linha_com_nenhum_no_inicio_e_ignorada(self):
        self.gravar_run(rodada="02")
        self.relatorio("round-01-qa.md", "Nenhum.", "NENHUM obstáculo", "nenhum; tudo certo", "real → erro",
                       "Nenhum simulador livre → simctl falhou")
        self.assertEqual(self.obstaculos("QA"),
                         (0, ["- real → erro", "- Nenhum simulador livre → simctl falhou"]))

    def test_qa_descarta_e_conta_linha_que_o_pedido_recusaria(self):
        self.gravar_run(rodada="02")
        self.relatorio("round-01-qa.md", "cita contract-r2.md → x", "placeholder {DEVICE} → y", "real → erro")
        self.assertEqual(self.obstaculos("QA"), (0, ["- real → erro", "descartados: 2"]))

    def test_relatorio_anterior_fora_de_utf8_sai_com_2(self):
        self.gravar_run(rodada="02")
        (self.run_dir / "round-01-qa.md").write_bytes(b"## Obst\xc3\xa1culos\n- \xff\n")
        self.assertEqual(self.obstaculos("QA")[0], 2)

    def test_uso_errado_e_run_md_ilegivel_saem_com_2(self):
        self.assertEqual(self.rodar("obstacles", "Orquestrador")[0], 2)
        self.assertEqual(self.rodar("obstacles")[0], 2)
        (self.run_dir / "run.md").unlink()
        self.assertEqual(self.obstaculos("QA")[0], 2)


class QaAparenciaTest(QaBase):
    """Aceite visual informativo: com a coluna `classe` no contrato, o `qa` calcula as medidas da rodada e compara
    com o veredito do QA, sem mudar o resultado."""

    TABELA = ("## Context\n| modo | elemento | propriedade | classe | valor | fonte |\n| --- | --- | --- | --- | --- | --- |\n"
              "| todos | A | altura | fixo | 50 | t |\n\n- variantes: -\n")

    def medidas(self, altura: float = 50, commit: str | None = None):
        dados = {"formato": "fire-medidas/1", "commit": commit or self.commit, "plataforma": "ios", "variante": {},
                 "tela": {"largura": 400, "altura": 800}, "area_segura": {"topo": 50, "base": 30},
                 "elementos": {"A": {"frame": [16, 400, 368, altura], "papel": "controle"}}}
        (self.run_dir / "evidence" / "r01-medidas-padrao.json").write_text(json.dumps(dados))

    def com_tabela(self):
        contrato = self.run_dir / "contract-r1.md"
        contrato.write_text(contrato.read_text().replace("## Expectations", self.TABELA + "## Expectations"))

    def test_sem_coluna_classe_nao_imprime(self):
        self.relatorio()
        self.assertEqual(self.resultado()[:2], (0, ["ok", "resultado: PASS formal"]))
        self.assertFalse((self.run_dir / "round-01-qa-aparencia.txt").exists())

    def test_aprovado(self):
        self.com_tabela()
        self.medidas()
        self.relatorio()
        self.assertEqual(self.resultado()[:2], (0, ["ok", "resultado: PASS formal",
                                                    "aparência: validador aprovado; QA PASS (informativo)"]))

    def test_divergencia_nao_reprova(self):
        self.com_tabela()
        self.medidas(altura=60)
        self.relatorio()
        codigo, linhas, _ = self.resultado()
        self.assertEqual(codigo, 0)
        self.assertEqual(linhas[:2], ["ok", "resultado: PASS formal"])
        self.assertIn("medido 60.0, esperado 50.0", linhas[2])
        self.assertEqual(linhas[3:], ["aparência: validador reprovado; QA PASS (informativo)",
                                      "aparência: divergência: PASS do QA com linha reprovada ou sem medida"])
        registro = (self.run_dir / "round-01-qa-aparencia.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(registro, linhas[2:])

    def test_commit_de_outra_rodada_e_sem_arquivo(self):
        self.com_tabela()
        self.medidas(commit="f" * 40)
        self.relatorio(veredito="FAIL", sintoma="- E1: x: y\n")
        linhas = self.resultado()[1]
        self.assertTrue(any("commit 'ffff" in l for l in linhas), linhas)
        self.assertEqual(linhas[-1], "aparência: validador reprovado; QA FAIL (informativo)")
        (self.run_dir / "evidence" / "r01-medidas-padrao.json").unlink()
        self.assertIn("aparência: nenhum arquivo de medidas", self.resultado()[1])


class Revisao(Base):
    """`rounds.py review`: todo `Local` do `review-NN.md` cita `caminho:linha` existente no commit validado."""

    def preparar(self, locais: list[str]) -> str:
        commit = self.commitar()
        run = (self.run_dir / "run.md").read_text()
        (self.run_dir / "run.md").write_text(
            run.replace("- fase: build", "- fase: revisao").replace(
                "\n## Notas", f"- último commit validado: {commit}\n- próxima ação: aguardar Revisor review-01 (completa)\n\n## Notas", 1))
        linhas = "".join(f"| F{i} | menor | {loc} | x | y |\n" for i, loc in enumerate(locais, 1))
        (self.run_dir / "review-01.md").write_text(
            "# Revisão 01\n- veredito: PEDE-MUDANÇAS\n\n| Id | Severidade | Local | Achado | Sugestão |\n|---|---|---|---|---|\n"
            + linhas)
        return commit

    def test_citacao_existente_passa(self):
        self.preparar(["Sources/A.swift:1", "`DemoAppTests/ATests.swift:2-3`", "Sources/A.swift:1; Sources/A.swift:1"])
        codigo, saida = self.rodar("review")
        self.assertEqual((codigo, saida[0]), (0, "ok"), saida)

    def test_local_sem_linha_arquivo_ausente_e_linha_fora_reprovam(self):
        self.preparar(["Sources/A.swift", "Sources/Nao.swift:1", "Sources/A.swift:99"])
        codigo, saida = self.rodar("review")
        self.assertEqual(codigo, 1)
        self.assertTrue(any(l.startswith("F1: Local sem caminho:linha") for l in saida), saida)
        self.assertTrue(any(l.startswith("F2: Sources/Nao.swift não existe") for l in saida), saida)
        self.assertTrue(any(l.startswith("F3: Sources/A.swift:99 fora do arquivo") for l in saida), saida)

    def test_retry_le_o_relatorio_retry_e_recusa_outro_nome(self):
        self.preparar(["Sources/A.swift"])
        (self.run_dir / "review-01-retry.md").write_text(
            "| Id | Severidade | Local | Achado | Sugestão |\n|---|---|---|---|---|\n| F1 | menor | Sources/A.swift:1 | x | y |\n")
        self.assertEqual(self.rodar("review", "--report", "review-01-retry.md")[0], 0)
        self.assertEqual(self.rodar("review", "--report", "review-02.md")[0], 2)

    def test_sem_proxima_acao_de_revisor_sai_2(self):
        self.commitar()
        self.assertEqual(self.rodar("review")[0], 2)


if __name__ == "__main__":
    unittest.main()
