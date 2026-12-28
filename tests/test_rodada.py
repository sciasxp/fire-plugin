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
NAO_CONFERIDO = "not checked: -"
LOG_GATE = "evidence/r01-gate-orchestrator.txt"
COMANDO_QA = "make test-file ARQ=ATests → 0; 3 testes"  # o que o QA roda; o gate é do Orchestrator
COMANDOS_QA = f"- {COMANDO_QA}\n- conferi {LOG_GATE} → 0\n"  # e o log do gate, que o relatório cita


class Base(unittest.TestCase):
    @contextlib.contextmanager
    def no_perfil(self, field: str, value: str):
        project_name = self.run_dir / "project.md"
        before = project_name.read_text()
        project_name.write_text(before.replace("\n- ", f"\n- {field}: {value}\n- ", 1))
        yield
        project_name.write_text(before)

    def fila_cheia(self) -> str:
        """Fila de builds que desiste sem rodar o comando."""
        fila = self.run_dir.parent / "fila-cheia"
        fila.write_text("#!/bin/sh\necho 'fila-cheia: sem vaga no prazo; nada rodou' >&2\nexit 75\n")
        fila.chmod(0o755)
        return str(fila)

    ONTOLOGY = False  # com True, a ontologia está disponível na base (sem a nota `unavailable at base`)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.repo, self.raiz_wt = root / "repo", root / "wt"
        self.wt = self.raiz_wt / "proj-fire-PROJ-1"
        self.run_dir = root / "out" / "PROJ-1" / RUN_ID
        self.inputs_dir = self.raiz_wt / f".fire-inputs-{RUN_ID}"
        for folder in (self.repo, self.run_dir / "evidence", self.inputs_dir):
            folder.mkdir(parents=True)
        self.git(self.repo, "init", "-q", "-b", "main")
        self.escrever(self.repo, "Sources/A.swift", "let a = 1\n")
        self.escrever(self.repo, "DemoAppTests/ATests.swift", TESTES)
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-q", "-m", "base")
        self.base = self.git(self.repo, "rev-parse", "HEAD")
        self.git(self.repo, "worktree", "add", "-q", "-b", "feat/x", str(self.wt), self.base)
        self.gravar_run()
        self.gravar_contrato()
        (self.run_dir / "project.md").write_text(
            "- name: proj\n- platform: ios-simulator\n- base: main\n"
            "- test: make <alvo> SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}'\n"
            "- gate: make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}'\n"
            "- test_pattern: func test[A-Za-z0-9_]*\n- test_paths: *Tests*\n"
            + ("- ontology: yes\n" if self.ONTOLOGY else ""))

    def git(self, repo, *args) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                               "-C", str(repo), *args], check=True, capture_output=True, text=True,
                              env=AMBIENTE).stdout.strip()

    def escrever(self, base: Path, path: str, text: str):
        target = base / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def gravar_run(self, round_nn: str = "01", fase: str = "build"):
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- run: {RUN_ID}\n- repository: {self.repo}\n- base: main @ {self.base}\n"
            f"- worktree: {self.wt}\n- contract: contract-r1.md\n- phase: {fase}\n- round: {round_nn}\n\n## Notes\n"
            f"- 2026-11-13T19:07:28Z roots: FIRE_OUT={self.run_dir.parents[1]} FIRE_WORKTREE_ROOT={self.raiz_wt}\n"
            + ("" if self.ONTOLOGY else "- 2026-11-13T19:07:30Z ontology: unavailable at base\n"))

    def gravar_contrato(self, files=("Sources/", "DemoAppTests/"), knowledge="-", ontologia="-"):
        (self.run_dir / "contract-r1.md").write_text(
            "# Contract PROJ-1 r1\n## Intent\nx\n## Expectations\n- E1: abre\n- E2: ordena\n## Out of scope\n-\n"
            f"## Ontology\n{ontologia}\n## Knowledge\n{knowledge}\n## Files\n"
            + "".join(f"- {a}\n" for a in files) + "## Decisions and gaps\n- design trigger: none\n")

    def rodar(self, sub: str, *extra: str) -> tuple[int, list[str]]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            code = rounds.main([sub, str(self.run_dir), *extra])
        return code, output.getvalue().splitlines()

    def commitar(self, files: dict[str, str] | None = None) -> str:
        files = files if files is not None else {
            "Sources/A.swift": "let a = 2\n", "DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"}
        for path, text in files.items():
            self.escrever(self.wt, path, text)
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "commit", "-q", "-m", "developer")
        return self.git(self.wt, "rev-parse", "HEAD")


class AntesTest(Base):
    def test_grava_testes_e_checkout_e_nao_sobrescreve(self):
        code, lines = self.rodar("before")
        self.assertEqual((code, lines), (0, ["ok", NAO_CONFERIDO]))
        tests = (self.run_dir / "tests-before-r01.txt").read_text()
        self.assertEqual(tests, "func testUm\nfunc testDois\n")
        self.assertEqual(
            (self.run_dir / "checkout-before-r01.txt").read_text(),
            f"- worktree: {self.base}\n- checkout: {self.base}\n- base: {self.base}\n## status\n\n")
        before = (self.run_dir / "checkout-before-r01.txt").read_text()
        code, lines = self.rodar("before")
        self.assertEqual(code, 1)
        self.assertEqual(lines[:2], [f"tests-before-r01.txt: already exists in {self.run_dir}; not overwritten",
                                       f"checkout-before-r01.txt: already exists in {self.run_dir}; not overwritten"])
        self.assertEqual((self.run_dir / "checkout-before-r01.txt").read_text(), before)

    def test_um_arquivo_existente_impede_gravar_o_outro(self):
        (self.run_dir / "checkout-before-r01.txt").write_text("velho\n")
        code, lines = self.rodar("before")
        self.assertEqual(code, 1)
        self.assertEqual(lines[0], f"checkout-before-r01.txt: already exists in {self.run_dir}; not overwritten")
        self.assertFalse((self.run_dir / "tests-before-r01.txt").exists())

    def test_status_do_checkout_principal_entra_no_arquivo(self):
        self.escrever(self.repo, "solto.txt", "x")
        self.assertEqual(self.rodar("before")[0], 0)
        self.assertEqual(rounds.read_snapshot(self.run_dir / "checkout-before-r01.txt")["status"], "?? solto.txt")

    def test_lista_de_testes_usa_regex_estendida(self):
        (self.run_dir / "project.md").write_text(
            (self.run_dir / "project.md").read_text().replace(
                "test_pattern: func test[A-Za-z0-9_]*", "test_pattern: func testU[a-z]+|func testD[a-z]+"))
        self.assertEqual(self.rodar("before")[0], 0)
        self.assertEqual((self.run_dir / "tests-before-r01.txt").read_text(), "func testUm\nfunc testDois\n")

    def test_usa_a_rodada_vigente(self):
        self.gravar_run(round_nn="03")
        self.assertEqual(self.rodar("before")[0], 0)
        self.assertTrue((self.run_dir / "tests-before-r03.txt").is_file())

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
        (self.run_dir / "project.md").unlink()
        self.assertEqual(self.rodar("before")[0], 2)
        (self.run_dir / "run.md").unlink()
        self.assertEqual(self.rodar("before")[0], 2)

    def test_run_md_sem_rodada_valida_sai_com_2(self):
        for rodada_ruim in ("00", "1", "x"):
            self.gravar_run(round_nn=rodada_ruim)
            self.assertEqual(self.rodar("before")[0], 2, rodada_ruim)

    def test_cli(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "before", str(self.run_dir)], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout), (0, f"ok\n{NAO_CONFERIDO}\n"), result.stderr)


class SensiveisTest(Base):
    def prepare(self, globs, files, round_nn="00"):
        project_name = self.run_dir / "project.md"
        project_name.write_text(re.sub(r"^- sensitive_paths: .*\n", "", project_name.read_text(), flags=re.M).replace(
            "- test_paths:", f"- sensitive_paths: {globs}\n- test_paths:", 1))
        self.gravar_run(round_nn=round_nn, fase="contract")
        self.gravar_contrato(files=files)
        return self.rodar("sensitive")

    def test_lista_os_arquivos_do_contrato_que_casam(self):
        self.assertEqual(self.prepare(".gitlab-ci.yml;App/New Login/*", (
            "Sources/A.swift", "App/New Login/Services/B.swift", ".gitlab-ci.yml", "AppTests/New Login/C.swift")),
            (0, ["- .gitlab-ci.yml", "- App/New Login/Services/B.swift"]))

    def test_diretorio_declarado_vale_pelos_arquivos_da_base_e_por_ele_mesmo(self):
        self.assertEqual(self.prepare("Sources/A.swift", ("Sources/",)), (0, ["- Sources/A.swift"]))
        self.assertEqual(self.prepare("App/Login/*", ("App/Login/",)), (0, ["- App/Login/"]))
        self.assertEqual(self.prepare("Sources/Z.swift", ("Sources/",)), (0, ["-"]))

    def test_sem_lista_no_perfil_nao_ha_sensivel(self):
        self.assertEqual(self.prepare("-", ("Sources/A.swift",)), (0, ["-"]))
        self.gravar_contrato(files=("Sources/A.swift",))
        project_name = self.run_dir / "project.md"
        project_name.write_text(project_name.read_text().replace("- sensitive_paths: -\n", ""))
        self.assertEqual(self.rodar("sensitive"), (0, ["-"]))

    def test_base_ilegivel_sai_com_2(self):
        self.prepare("Sources/*", ("Sources/",))
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(self.base, "a" * 40))
        self.assertEqual(self.rodar("sensitive"), (2, []))


class BuildBase(Base):
    teste_vermelho: str | None = None  # SHA do commit só de teste que `delivery` grava antes do código

    def report(self, commit: str, name: str = "round-01-build.md", where: Path | None = None,
                  red: list[str] | None = None, **troca) -> Path:
        if red is None:
            red = [f"make test → 2; commit: {self.teste_vermelho}; testTres falhou"] if self.teste_vermelho else \
                ["red: waived — sem teste viável"]
        fields = {"run": RUN_ID, "round": "01", "contract": "contract-r1.md", "commit": commit}
        fields.update(troca)
        header = "".join(f"- {k}: {v}\n" for k, v in fields.items() if v is not None)
        target = (where or self.inputs_dir) / name
        target.write_text(
            f"# Build round 01\n{header}## Plan\nx\n## Red\n" + "".join(f"- {l}\n" for l in red) +
            "## Checks\n"
            f"- make test SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}' → 0; 3 testes\n"
            "## Obstacles\n-\n")
        return target

    def entrega(self, **troca) -> str:
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar()
        self.report(troca.pop("commit", commit), **troca)
        return commit

    def tdd(self, code: dict[str, str]) -> str:
        """Commit só de teste (o vermelho, guardado em `teste_vermelho`) e depois o de `codigo`; devolve o de código."""
        path = self.wt / "DemoAppTests/ATests.swift"
        self.teste_vermelho = super().commitar({"DemoAppTests/ATests.swift": path.read_text() + "func testNovo() {}\n"})
        return super().commitar(code)

    def commitar(self, files: dict[str, str] | None = None) -> str:
        """Sem `arquivos`, a entrega padrão: primeiro o commit só de teste (o vermelho), depois o de código."""
        if files is not None:
            return super().commitar(files)
        self.teste_vermelho = super().commitar({"DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"})
        return super().commitar({"Sources/A.swift": "let a = 2\n"})

    def problems(self, lines: list[str]) -> list[str]:
        self.assertEqual(lines[-1][:12], "not checked:")
        return lines[:-1]


class BuildTest(BuildBase):
    def test_entrega_coerente_e_aceita_e_o_relatorio_vai_para_o_run_dir(self):
        self.entrega()
        code, lines = self.rodar("build")
        self.assertEqual((code, lines), (0, ["ok", NAO_CONFERIDO]))
        self.assertTrue((self.run_dir / "round-01-build.md").is_file())
        self.assertFalse((self.inputs_dir / "round-01-build.md").exists())

    def test_relatorio_ja_no_run_dir_e_aceito(self):
        commit = self.entrega()
        (self.inputs_dir / "round-01-build.md").unlink()
        self.report(commit, where=self.run_dir)
        self.assertEqual(self.rodar("build"), (0, ["ok", NAO_CONFERIDO]))

    def test_relatorio_nos_dois_lugares_nao_e_movido(self):
        commit = self.entrega()
        self.report(commit, where=self.run_dir)
        code, lines = self.rodar("build")
        self.assertEqual(code, 1)
        self.assertEqual(self.problems(lines),
                         [f"round-01-build.md: exists in {self.inputs_dir} and in the run; not moved"])
        self.assertTrue((self.inputs_dir / "round-01-build.md").exists())

    def test_retry_por_relatorio(self):
        commit = self.entrega()
        self.report(commit, name="round-01-build-retry.md")
        self.assertEqual(self.rodar("build", "--report", "round-01-build-retry.md"),
                         (0, ["ok", NAO_CONFERIDO]))
        self.assertTrue((self.run_dir / "round-01-build-retry.md").is_file())
        self.assertEqual(self.rodar("build", "--report", "round-02-build-retry.md")[0], 2)
        self.assertEqual(self.rodar("build", "--report", "../x.md")[0], 2)

    def test_relatorio_ausente(self):
        self.entrega()
        (self.inputs_dir / "round-01-build.md").unlink()
        code, lines = self.rodar("build")
        self.assertEqual(code, 1)
        self.assertEqual(self.problems(lines), ["missing report: round-01-build.md"])

    def test_execucao_rodada_e_contrato_divergentes(self):
        for field, value in (("run", OUTRO), ("round", "02"), ("contract", "contract-r2.md")):
            with self.subTest(field):
                self.setUp()
                self.entrega(**{field: value})
                expected = {"run": RUN_ID, "round": "01", "contract": "contract-r1.md"}[field]
                code, lines = self.rodar("build")
                self.assertEqual(code, 1)
                self.assertEqual(self.problems(lines), [f"{field}: {value!r}, run.md has {expected!r}"])

    def test_commit_ausente_ou_malformado(self):
        self.entrega(commit=None)
        code, lines = self.rodar("build")
        self.assertEqual((code, self.problems(lines)), (1, ["commit: '' is not a full SHA"]))

    def test_commit_que_nao_existe(self):
        self.entrega(commit="a" * 40)
        code, lines = self.rodar("build")
        problems = "\n".join(self.problems(lines))
        self.assertEqual(code, 1)
        self.assertIn(f"commit: {'a' * 40} does not exist in the worktree", problems)

    def test_commit_diferente_do_head(self):
        self.assertEqual(self.rodar("before")[0], 0)
        velho = self.commitar()
        self.commitar({"Sources/B.swift": "let b = 1\n"})
        self.report(velho)
        code, lines = self.rodar("build")
        self.assertEqual(code, 1)
        self.assertEqual(len(self.problems(lines)), 1)
        self.assertTrue(self.problems(lines)[0].startswith(f"commit: {velho}, worktree HEAD is "))

    def test_head_nao_e_novo(self):
        self.assertEqual(self.rodar("before")[0], 0)
        self.report(self.base)
        code, lines = self.rodar("build")
        self.assertEqual(code, 1)
        self.assertEqual(self.problems(lines), [f"worktree HEAD {self.base} is not new: it is the one from before the round"])

    def test_worktree_suja(self):
        self.entrega()
        self.escrever(self.wt, "lixo.txt", "x")
        code, lines = self.rodar("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, ["git status --porcelain of the worktree is not empty: ?? lixo.txt"]))

    def rodada_2_depois_da_correcao(self, request_doc: bool) -> str:
        """Rodada 01 aceita, commit fora de `## Files` e rodada 02 entregue; devolve o resultado do build dela."""
        self.entrega()
        self.assertEqual(self.rodar("build")[0], 0)
        if request_doc:
            self.escrever(self.run_dir, "requests/developer-r01-gate-1.md", "x")
        self.commitar({"docs/README.md": "ontologia\n"})
        self.gravar_run(round_nn="02")
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.tdd({"Sources/A.swift": "let a = 3\n"})
        self.report(commit, "round-02-build.md", round="02")
        return self.rodar("build")

    def test_arquivo_da_correcao_rapida_nao_reprova_a_rodada_seguinte(self):
        code, lines = self.rodada_2_depois_da_correcao(request_doc=True)
        self.assertEqual((code, self.problems(lines)), (0, ["ok"]))

    def test_commit_fora_de_arquivos_sem_correcao_rapida_continua_reprovado(self):
        code, lines = self.rodada_2_depois_da_correcao(request_doc=False)
        self.assertEqual((code, self.problems(lines)),
                         (1, [f"diff {self.base[:12]}..HEAD outside ## Files: docs/README.md"]))

    def test_rodada_seguinte_a_correcao_rapida_ainda_confere_o_que_ela_mesma_toca(self):
        self.entrega()
        self.assertEqual(self.rodar("build")[0], 0)
        self.escrever(self.run_dir, "requests/developer-r01-gate-1.md", "x")
        self.commitar({"docs/README.md": "ontologia\n"})
        self.gravar_run(round_nn="02")
        self.assertEqual(self.rodar("before")[0], 0)
        self.report(self.tdd({"Package.swift": "x\n"}), "round-02-build.md", round="02")
        code, lines = self.rodar("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, [f"diff {self.base[:12]}..HEAD outside ## Files: Package.swift"]))

    def test_diff_fora_de_arquivos(self):
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"Sources/A.swift": "let a = 2\n", "Package.swift": "x\n", "Sourcesx/B.swift": "y\n",
                                "DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"})
        self.report(commit)
        code, lines = self.rodar("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, [f"diff {self.base[:12]}..HEAD outside ## Files: Package.swift, Sourcesx/B.swift"]))

    def test_comentario_depois_do_caminho_em_arquivos_nao_reprova(self):
        self.gravar_contrato(files=("`Sources/` (só o A.swift)", "DemoAppTests/ — testes novos"))
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"Sources/A.swift": "let a = 2\n", "Package.swift": "x\n",
                                "DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"})
        self.report(commit)
        code, lines = self.rodar("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, [f"diff {self.base[:12]}..HEAD outside ## Files: Package.swift"]))

    def test_conhecimento_declarado_precisa_estar_no_diff(self):
        self.gravar_contrato(files=("Sources/", "DemoAppTests/", "docs/"),
                             knowledge="- document: docs/x.md\n- adr: docs/adr.md")
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"Sources/A.swift": "let a = 2\n", "docs/adr.md": "adr\n"})
        self.report(commit)
        code, lines = self.rodar("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, ["## Knowledge declares and the diff does not bring: docs/x.md"]))

    def test_checkout_principal_alterado(self):
        for label, mexe in (("main checkout HEAD", lambda: self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "y")),
                             ("local main", lambda: self.git(self.repo, "update-ref", "refs/heads/main", self.wt_head())),
                             ("main checkout git status --porcelain", lambda: self.escrever(self.repo, "novo.txt", "x"))):
            with self.subTest(label):
                self.setUp()
                self.entrega()
                mexe()
                code, lines = self.rodar("build")
                problems = self.problems(lines)
                self.assertEqual(code, 1)
                self.assertTrue(any(p.startswith(f"main checkout changed: {label} was ") for p in problems),
                                problems)

    def wt_head(self) -> str:
        return self.git(self.wt, "rev-parse", "HEAD")

    def test_teste_apagado_fica_para_o_orquestrador_com_os_nomes_e_as_contagens(self):
        """Decidir se o contrato muda o comportamento do teste é julgamento: a queda não é problema duro."""
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"DemoAppTests/ATests.swift": "import XCTest\nfunc testUm() {}\n"})
        self.report(commit)
        code, lines = self.rodar("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertEqual(lines[-1], (
            "not checked: tests of the before list with no counterpart after (2 before, 1 now; renaming is fine, "
            "removing only if the contract changes the test's behavior): func testDois"))

    def test_teste_renomeado_fica_para_o_orquestrador(self):
        self.assertEqual(self.rodar("before")[0], 0)
        commit = self.commitar({"DemoAppTests/ATests.swift": "import XCTest\nfunc testUm() {}\nfunc testDoisB() {}\n"})
        self.report(commit)
        code, lines = self.rodar("build")
        self.assertEqual(code, 0)
        self.assertEqual(lines[0], "ok")
        self.assertTrue(lines[-1].startswith("not checked: tests of the before list with no counterpart"))
        self.assertTrue(lines[-1].endswith("func testDois"))

    def escrever_verificacoes(self, commit: str, *lines: str):
        (self.inputs_dir / "round-01-build.md").write_text(
            f"# Build round 01\n- run: {RUN_ID}\n- round: 01\n- contract: contract-r1.md\n- commit: {commit}\n"
            f"## Red\n- make test → 2; commit: {self.teste_vermelho}; testTres falhou\n"
            "## Checks\n" + "".join(f"- {l}\n" for l in lines))

    def test_verificacao_do_perfil_sem_o_destino_da_execucao(self):
        commit = self.entrega()
        self.escrever_verificacoes(
            commit, "make test SIM_DESTINATION='platform=iOS Simulator,name=fire-x' → 0; 3 testes",
            f"cd {self.wt} && make verify → 0; 3 testes")
        code, lines = self.rodar("build")
        self.assertEqual(code, 1)
        destination = f"({RUN_ID} or the UDID recorded in environment.md)"
        self.assertEqual(self.problems(lines), [
            f"Checks: \"make test SIM_DESTINATION='platform=iOS Simulator,name=fire-x'\" without this run's destination {destination}",
            f"Checks: 'cd {self.wt} && make verify' without this run's destination {destination}"])

    def test_gate_nao_rodado_em_prosa_nao_reprova_e_vai_para_o_orquestrador(self):
        """`make verify não rodado: …` abria retry por falta de destino."""
        commit = self.entrega()
        self.escrever_verificacoes(
            commit, f"make test SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}' → 0; 3 testes",
            "make verify não rodado: make test é o mesmo alvo (verify: test); o gate fica com o Orchestrator.")
        code, lines = self.rodar("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertTrue(lines[-1].startswith("not checked: `## Checks` commands without a destination check"))
        self.assertIn("`make verify não rodado:", lines[-1])

    def test_make_de_outro_alvo_nao_e_comando_do_perfil_e_vai_para_o_orquestrador(self):
        """Caso real PROJ-309 r04: `make docs-sync` aceito no fluxo real não pode abrir retry."""
        commit = self.entrega()
        self.escrever_verificacoes(
            commit, "make docs-sync → 0; diff de _docs/INDEX.md com 1 inserção",
            "make -s docs-sync → 0",
            f"make verify SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}' → 0; 1872 testes",
            "xcodebuild test -destination 'name=outro' → 0",
            "git status --porcelain → vazio")
        code, lines = self.rodar("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertEqual(lines[-1], (
            "not checked: `## Checks` commands without a destination check (see whether they use a resource of another "
            "run): `make docs-sync`, `make -s docs-sync`, `xcodebuild test -destination 'name=outro'`, "
            "`git status --porcelain`"))

    def test_valor_de_campo_de_recurso_do_ambiente_vale_como_destino(self):
        commit = self.entrega()
        (self.run_dir / "environment.md").write_text(
            f"# Environment PROJ-1 {RUN_ID}\n- run: {RUN_ID}\n- worktree: {self.wt}\n"
            f"- deriveddata: WorkspacePath=/x/y.xcodeproj\n- simulator: {UDID} sim-fixo {RUNTIME}\n- teardown: pending\n")
        self.escrever_verificacoes(
            commit, f"make test SIM_DESTINATION='platform=iOS Simulator,id={UDID}' → 0; 3 testes",
            f"make test SIM_DESTINATION='platform=iOS Simulator,id={OUTRO_UDID}' → 0; 3 testes",
            f"make test SIM_DESTINATION='platform=iOS Simulator,OS={RUNTIME},name=sim-fixo' → 0; 3 testes",
            "make test SIM_DESTINATION='platform=iOS Simulator,name=x' PROJECT=/x/y.xcodeproj → 0; 3 testes")
        code, lines = self.rodar("build")
        self.assertEqual(code, 1)
        problems = self.problems(lines)
        self.assertEqual(len(problems), 3)
        for excerpt in (OUTRO_UDID, "name=sim-fixo", "PROJECT=/x/y.xcodeproj"):
            self.assertEqual(sum(excerpt in p for p in problems), 1, excerpt)
        self.assertFalse(any(f"id={UDID}" in p for p in problems))

    def test_sem_placeholder_na_plataforma_nao_confere_destino(self):
        self.entrega()
        (self.run_dir / "project.md").write_text(
            (self.run_dir / "project.md").read_text().replace("- platform: ios-simulator\n", "- platform: jvm-gradle\n"))
        (self.inputs_dir / "round-01-build.md").write_text(
            (self.inputs_dir / "round-01-build.md").read_text().replace(f"name=fire-{RUN_ID}", "name=x"))
        self.assertEqual(self.rodar("build"), (0, ["ok", NAO_CONFERIDO]))

    def test_sem_arquivos_de_antes(self):
        commit = self.commitar()
        self.report(commit)
        code, lines = self.rodar("build")
        self.assertEqual(code, 1)
        self.assertEqual(self.problems(lines), [
            "checkout-before-r01.txt: missing; run `rounds.py before` before the request",
            "tests-before-r01.txt: missing; run `rounds.py before` before the request"])

    def test_nunca_grava_run_md_nem_altera_checkout(self):
        self.entrega()
        run_md = (self.run_dir / "run.md").read_text()
        self.rodar("build")
        self.assertEqual((self.run_dir / "run.md").read_text(), run_md)
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")


class VermelhoTest(BuildBase):
    """`## Red`: a rodada que altera código precisa do commit só de teste antes do código."""

    TESTE = {"DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"}
    CODIGO = {"Sources/A.swift": "let a = 2\n"}

    def entregar(self, *commits: dict[str, str], red: list[str] | None) -> list[str]:
        self.assertEqual(self.rodar("before")[0], 0)
        shas = [Base.commitar(self, c) for c in commits]
        self.report(shas[-1], red=red)
        return shas

    def build(self) -> tuple[int, list[str]]:
        code, lines = self.rodar("build")
        return code, lines[:-1] if lines[-1:] and lines[-1].startswith("not checked:") else lines

    def test_teste_antes_do_codigo_com_saida_diferente_de_zero(self):
        teste, _ = self.entregar(self.TESTE, self.CODIGO, red=[])
        self.report(self.git(self.wt, "rev-parse", "HEAD"), red=[f"make test → 65; commit: {teste}; testTres"])
        self.assertEqual(self.build(), (0, ["ok"]))

    def test_secao_ausente_reprova_com_codigo_na_rodada(self):
        self.entregar(self.TESTE, self.CODIGO, red=[])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("## Red missing or empty"))

    def test_saida_zero_nao_e_vermelho(self):
        teste, _ = self.entregar(self.TESTE, self.CODIGO, red=[])
        self.report(self.git(self.wt, "rev-parse", "HEAD"), red=[f"make test → 0; commit: {teste}; testTres"])
        self.assertEqual(self.build()[1], ["Red: 'make test' exited with 0; red is an exit code other than 0"])

    def test_commit_misto_reprova(self):
        self.assertEqual(self.rodar("before")[0], 0)
        misto = Base.commitar(self, {**self.TESTE, **self.CODIGO})
        self.report(misto, red=[f"make test → 65; commit: {misto}; testTres"])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertEqual(lines, [f"Red: commit {misto[:12]} touches code outside test_paths: Sources/A.swift"])

    def test_commit_de_codigo_antes_do_teste_reprova(self):
        self.assertEqual(self.rodar("before")[0], 0)
        Base.commitar(self, self.CODIGO)
        teste = Base.commitar(self, self.TESTE)
        self.report(teste, red=[f"make test → 65; commit: {teste}; testTres"])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith(f"Red: commit {teste[:12]} comes after the first code commit"))

    def test_commit_fora_da_rodada_reprova(self):
        self.assertEqual(self.rodar("before")[0], 0)
        Base.commitar(self, self.TESTE)
        commit = Base.commitar(self, self.CODIGO)
        other = "0" * 39 + "1"
        self.report(commit, red=[f"make test → 65; commit: {other}; testTres"])
        self.assertEqual(self.build()[1], [f"Red: commit {other[:12]} is not in {self.base[:12]}..HEAD"])

    def test_linha_fora_do_modelo_reprova(self):
        self.entregar(self.TESTE, self.CODIGO, red=["falhou antes, passou depois"])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("Red: line outside the template"))

    def test_dispensa_com_motivo_vai_para_o_orquestrador(self):
        self.entregar(self.CODIGO, red=["red: waived — refactor sem mudança de comportamento"])
        code, lines = self.rodar("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertIn("red waived by the Developer: refactor sem mudança de comportamento", lines[-1])

    def test_rodada_so_de_teste_nao_exige_a_secao(self):
        self.entregar(self.TESTE, red=[])
        self.assertEqual(self.build(), (0, ["ok"]))

    def test_rodada_seguinte_conta_a_partir_do_head_de_antes_dela(self):
        self.entregar(self.TESTE, self.CODIGO, red=[])
        teste1 = self.git(self.wt, "rev-list", "--reverse", f"{self.base}..HEAD").split()[0]
        self.report(self.git(self.wt, "rev-parse", "HEAD"), red=[f"make test → 65; commit: {teste1}; testTres"])
        self.assertEqual(self.build()[0], 0)
        self.gravar_run(round_nn="02")
        self.assertEqual(self.rodar("before")[0], 0)
        Base.commitar(self, {"Sources/A.swift": "let a = 3\n"})
        self.report(self.git(self.wt, "rev-parse", "HEAD"), "round-02-build.md", round="02",
                       red=[f"make test → 65; commit: {teste1}; testTres"])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertIn("is not in", lines[0])


class VermelhoVerificarTest(BuildBase):
    """`red: verify`: o build roda o comando de `## Red` com a worktree no commit só de teste."""

    MAKEFILE = ("test:\n\tgrep -q 'let a = 2' ../Sources/A.swift\n"
                "verde:\n\ttrue\n"
                "devagar:\n\tsleep 5\n")
    DESTINO = f"SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}'"

    def setUp(self):
        super().setUp()
        with (self.run_dir / "project.md").open("a") as project_name:
            project_name.write("- red: verify\n")

    def entregar(self, command: str) -> tuple[str, str]:
        self.assertEqual(self.rodar("before")[0], 0)
        teste = Base.commitar(self, {"DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n",
                                     "DemoAppTests/Makefile": self.MAKEFILE})
        code = Base.commitar(self, {"Sources/A.swift": "let a = 2\n"})
        self.report(code, red=[f"{command} → 2; commit: {teste}; testTres"])
        return teste, code

    def build(self) -> tuple[int, list[str]]:
        code, lines = self.rodar("build")
        return code, lines[:-1] if lines[-1:] and lines[-1].startswith("not checked:") else lines

    def assert_worktree_de_volta(self, commit: str):
        self.assertEqual(self.git(self.wt, "rev-parse", "HEAD"), commit)
        self.assertEqual(self.git(self.wt, "symbolic-ref", "--short", "HEAD"), "feat/x")
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")

    def test_teste_que_falha_sem_o_codigo_e_aceito_e_grava_evidencia(self):
        teste, code = self.entregar(f"make -C DemoAppTests test {self.DESTINO}")
        self.assertEqual(self.build(), (0, ["ok"]))
        self.assert_worktree_de_volta(code)
        evidence = (self.run_dir / "round-01-build-red.txt").read_text()
        self.assertIn(f"- commit: {teste}", evidence)
        self.assertIn("- code: 2", evidence)

    def test_teste_que_passa_sem_o_codigo_reprova(self):
        teste, code = self.entregar(f"make -C DemoAppTests verde {self.DESTINO}")
        outcome, lines = self.build()
        self.assertEqual(outcome, 1)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("Red: ") and f"exits with 0 at commit {teste[:12]}" in lines[0])
        self.assert_worktree_de_volta(code)

    def test_comando_que_nao_e_o_teste_alvo_reprova_sem_rodar(self):
        _, code = self.entregar("false")
        outcome, lines = self.build()
        self.assertEqual(outcome, 1)
        self.assertTrue(lines[0].startswith("Red: 'false' is not the profile's test"))
        self.assertFalse((self.run_dir / "round-01-build-red.txt").exists())
        self.assert_worktree_de_volta(code)

    def test_comando_sem_o_destino_da_execucao_reprova(self):
        self.entregar("make -C DemoAppTests test SIM_DESTINATION='platform=iOS Simulator,name=fire-outro'")
        outcome, lines = self.build()
        self.assertEqual(outcome, 1)
        self.assertIn("without this run's destination", lines[0])

    def test_timeout_vai_para_o_orquestrador(self):
        _, code = self.entregar(f"make -C DemoAppTests devagar {self.DESTINO}")
        antigo, rounds.RED_TIMEOUT = rounds.RED_TIMEOUT, 1
        self.addCleanup(setattr, rounds, "RED_TIMEOUT", antigo)
        outcome, lines = self.rodar("build")
        self.assertEqual((outcome, lines[0]), (0, "ok"))
        self.assertIn("red not verified:", lines[-1])
        self.assert_worktree_de_volta(code)

    def test_sem_vaga_na_fila_vai_para_o_orquestrador(self):
        _, code = self.entregar(f"make -C DemoAppTests test {self.DESTINO}")
        with self.no_perfil("command_wrapper", self.fila_cheia()):
            outcome, lines = self.rodar("build")
        self.assertEqual((outcome, lines[0]), (0, "ok"))
        self.assertIn("red not verified: no slot in the wrapper", lines[-1])
        self.assert_worktree_de_volta(code)

    def test_comando_com_palavras_do_teste_alvo_na_ordem(self):
        ex = rounds.Run(self.run_dir)
        self.assertTrue(rounds.target_test_command(ex, f"cd {self.wt} && make test-x {self.DESTINO}"))
        self.assertFalse(rounds.target_test_command(ex, f"{self.DESTINO} make test-x"))
        self.assertFalse(rounds.target_test_command(ex, "make test-x"))


class BuildComOntologiaTest(BuildBase):
    ONTOLOGY = True

    def test_ontology_diff_fica_para_o_orquestrador_com_o_esperado(self):
        self.gravar_contrato(ontologia="- creates: R1\n- changes: R2, R3\n- terms: Foo")
        self.entrega()
        code, lines = self.rodar("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertEqual(lines[-1], (
            f"not checked: `make -s ontology-diff BASE={self.base}` in the worktree, exit 0 and created=creates, "
            "changed=changes, retired=retires, terms_changed=terms (creates=R1 changes=R2,R3 retires=- terms=term_Foo), "
            "and `fingerprints_in_base: false` waives it"))

    def test_disponibilidade_vem_da_nota_e_nao_do_makefile_da_worktree(self):
        """Sem Makefile na worktree, a ausência da nota `unavailable at base` ainda pede o `ontology-diff`."""
        self.assertFalse((self.wt / "Makefile").exists())
        self.entrega()
        self.assertTrue(self.rodar("build")[1][-1].startswith("not checked: `make -s ontology-diff BASE="))

    def test_nota_indisponivel_na_base_desliga_o_item_mesmo_com_o_alvo_no_makefile(self):
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-13T19:08:00Z ontology: unavailable at base\n")
        self.gravar_contrato(files=("Sources/", "DemoAppTests/", "Makefile"), ontologia="- unavailable at base")
        self.assertEqual(self.rodar("before")[0], 0)
        self.teste_vermelho = self.commitar({"DemoAppTests/ATests.swift": TESTES + "func testTres() {}\n"})
        commit = self.commitar({"Sources/A.swift": "let a = 2\n", "Makefile": "ontology-diff:\n\t@true\n"})
        self.report(commit)
        self.assertEqual(self.rodar("build"), (0, ["ok", NAO_CONFERIDO]))


class ComandoDoGateTest(Base):
    def gate(self, command: str, *, platform: bool = False):
        project_name = self.run_dir / "project.md"
        lines = [line for line in project_name.read_text().splitlines()
                  if not line.startswith("- gate:") and (platform or not line.startswith("- platform:"))]
        project_name.write_text("\n".join([*lines, f"- gate: {command}"]) + "\n")

    def casa(self) -> str:
        ex = rounds.Run(self.run_dir, "gate")
        command = rounds.gate_command(ex)
        self.assertIsNotNone(rounds.expected_gate(ex).fullmatch(rounds.normalize(command)), command)
        return command

    def test_com_plataforma_troca_o_placeholder(self):
        self.assertEqual(self.casa(), GATE)

    def test_worktree_com_espaco_e_citada(self):
        run = self.run_dir / "run.md"
        run.write_text(re.sub(r"(?m)^- worktree: .*$", "- worktree: /tmp/a b", run.read_text()))
        self.gate("make -C {WORKTREE} verify")
        self.assertEqual(self.casa(), "make -C '/tmp/a b' verify")
        import assemble
        ex = rounds.Run(self.run_dir, "gate", "test")
        with mock.patch.dict(ex.profile, {"test": "make -C {WORKTREE} test"}):
            self.assertEqual(assemble.effective_command(ex, "test"), "make -C '/tmp/a b' test")

    def test_worktree_citada_conforme_as_aspas_do_perfil(self):
        run = self.run_dir / "run.md"
        text = run.read_text()
        casos = [("make -C {WORKTREE} verify", "/tmp/a'b", 2),
                 ('make -C "{WORKTREE}" verify', "/tmp/a b", 2),
                 ('make -C "{WORKTREE}" verify', '/tmp/a"b $x', 2),
                 ("sh '{WORKTREE}/x.sh'", "/tmp/a'b", 1)]
        for gate, worktree, index in casos:
            with self.subTest(gate=gate, worktree=worktree):
                run.write_text(re.sub(r"(?m)^- worktree: .*$", lambda _: f"- worktree: {worktree}", text))
                self.gate(gate)
                command = self.casa()
                expected = worktree + ("/x.sh" if gate.startswith("sh") else "")
                # o próprio sh é o oráculo: o shlex não tira a barra de `\$` dentro de aspas duplas
                word = subprocess.run(["sh", "-c", f'set -- {command}; printf %s "${index + 1}"'],
                                         capture_output=True, text=True, check=True).stdout
                self.assertEqual(word, expected, command)

    def test_sem_plataforma_nao_troca_o_hifen(self):
        self.gate("printf -- 'Executed 3 tests\\n'")
        self.assertEqual(self.casa(), "printf -- 'Executed 3 tests\\n'")

    def test_nota_gate_canonico_efetivo_vence_o_perfil(self):
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-13T19:08:00Z effective gate: printf -- x\n")
        self.assertEqual(self.casa(), "printf -- x")

    def test_worktree_vira_o_caminho_da_worktree_com_e_sem_plataforma(self):
        with self.subTest(platform=True):
            self.gate("make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}' WT={WORKTREE}",
                      platform=True)
            self.assertEqual(self.casa(), f"{GATE} WT={self.wt}")
        with self.subTest(platform=False):
            self.gate("ls {WORKTREE}")
            self.assertEqual(self.casa(), f"ls {self.wt}")

    def test_base_sha_vira_o_sha_da_base_de_run_md(self):
        # em base de épico, o gate do demo-ios compara convenções com a base da execução, não com origin/main
        self.gate("make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}' DDD_BASE_REF={BASE_SHA}",
                  platform=True)
        self.assertEqual(self.casa(), f"{GATE} DDD_BASE_REF={self.base}")

    def test_placeholder_que_sobra_levanta_uso(self):
        self.gate("make verify DESTINO={OUTRO}")
        with self.assertRaisesRegex(request.Usage, r"\{OUTRO\}"):
            rounds.gate_command(rounds.Run(self.run_dir, "gate"))


class QaBase(Base):
    def setUp(self):
        super().setUp()
        self.commit = self.commitar()
        self.gravar_run(fase="qa")
        for name in ("e1", "e2"):
            (self.run_dir / "evidence" / f"r01-{name}.txt").write_text("ok\n")

    def report(self, name: str = "round-01-qa.md", verdict: str = "PASS", table: str | None = None,
                  commands: str | None = None, sintoma: str = "", extra: str = "", **troca) -> Path:
        fields = {"run": RUN_ID, "round": "01", "contract": "contract-r1.md", "commit": self.commit,
                  "verdict": verdict}
        fields.update(troca)
        header = "".join(f"- {k}: {v}\n" for k, v in fields.items() if v is not None)
        table = table if table is not None else ("| E1 | PASS | evidence/r01-e1.txt |\n"
                                                    "| E2 | PASS | evidence/r01-e2.txt |\n")
        commands = commands if commands is not None else COMANDOS_QA
        target = self.run_dir / name
        target.write_text(f"# QA round 01\n{header}\n| Exp | Result | Evidence |\n|---|---|---|\n{table}\n"
                        f"## Commands\n{commands}## Symptom\n{sintoma}## Observations\n- -\n{extra}")
        return target

    def outcome(self, *extra: str) -> tuple[int, list[str], list[str]]:
        code, lines = self.rodar("qa", *extra)
        self.assertEqual(lines[-1][:12], "not checked:")
        return code, lines[:-1], lines[-1:]


class QaTest(QaBase):
    def test_pass_formal(self):
        self.report()
        code, lines, pending = self.outcome()
        self.assertEqual((code, lines, pending), (0, ["ok", "result: formal PASS"], [NAO_CONFERIDO]))

    def test_pass_nao_depende_do_gate(self):
        """O gate canônico é da revisão: o `PASS` vale sem nota, sem evidência e sem citação do log."""
        self.report(commands=f"- {COMANDO_QA}\n")
        self.assertNotIn("gate r01", (self.run_dir / "run.md").read_text())
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def test_pass_com_crases_e_negrito_nas_celulas_e_no_comando(self):
        self.report(verdict="`PASS`", table="| `E1` | **PASS** | `evidence/r01-e1.txt` |\n| E2 | PASS | evidence/r01-e2.txt |\n",
                       commands=f"- `{COMANDO_QA.split(' → ')[0]}` → 0; 42 testes\n- `cat {LOG_GATE}` → 0\n")
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def defeito(self, *problems: str, **kw):
        code, lines, pending = self.outcome()
        self.assertEqual(code, 1)
        self.assertEqual(lines, [*problems, "result: formal defect"])
        self.assertEqual(pending, [NAO_CONFERIDO])

    def test_relatorio_ausente(self):
        self.defeito(f"missing report: {self.run_dir / 'round-01-qa.md'}")

    def test_veredito_fora_de_maiusculas(self):
        self.report(verdict="pass")
        self.defeito("verdict: 'pass', expected PASS, FAIL or BLOCKED in capitals")

    def test_execucao_rodada_contrato_divergentes(self):
        for field, value, expected in (("run", OUTRO, RUN_ID), ("round", "02", "01"),
                                       ("contract", "contract-r2.md", "contract-r1.md")):
            with self.subTest(field):
                self.report(**{field: value})
                self.defeito(f"{field}: {value!r}, run.md has {expected!r}")

    def test_commit_diferente_do_head(self):
        self.report(commit=self.base)
        self.defeito(f"commit: {self.base!r}, worktree HEAD is {self.commit}")

    def test_worktree_suja_depois_do_qa(self):
        self.report()
        self.escrever(self.wt, "lixo.txt", "x")
        self.defeito("git status --porcelain of the worktree is not empty: ?? lixo.txt")

    def test_expectativa_sem_linha_ou_nao_pass(self):
        self.report(table="| E1 | PASS | evidence/r01-e1.txt |\n")
        self.defeito("E2: no row in the report table")
        self.report(table="| E1 | PASS | evidence/r01-e1.txt |\n| E2 | FAIL | evidence/r01-e2.txt |\n")
        self.defeito("E2: result 'FAIL', expected 'PASS'")

    def test_evidencia_de_outra_rodada_ou_inexistente(self):
        self.report(table="| E1 | PASS | evidence/r02-e1.txt |\n| E2 | PASS | evidence/r01-e2.txt |\n")
        self.defeito("E1: evidence 'evidence/r02-e1.txt', expected evidence/r01-<file>")
        self.report(table="| E1 | PASS | evidence/r01-e1.txt |\n| E2 | PASS | evidence/r01-faltou.txt |\n")
        self.defeito(f"E2: missing evidence: {self.run_dir / 'evidence/r01-faltou.txt'}")
        self.report(table="| E1 | PASS | evidence/r01-../../x |\n| E2 | PASS | evidence/r01-e2.txt |\n")
        self.defeito("E1: evidence 'evidence/r01-../../x', expected evidence/r01-<file>")

    def test_celula_de_evidencia_com_varios_arquivos(self):
        """Caso real PROJ-310 r03: `evidence/r03-e4.txt, evidence/r03-e4-mutations.txt` numa célula só."""
        (self.run_dir / "evidence" / "r01-e1-mutations.txt").write_text("ok\n")
        (self.run_dir / "evidence" / "r01-verify.log").write_text("ok\n")
        self.report(table="| E1 | PASS | evidence/r01-e1.txt, evidence/r01-e1-mutations.txt |\n"
                              "| E2 | PASS | `evidence/r01-e2.txt` evidence/r01-verify.log |\n")
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))
        self.report(table="| E1 | PASS | evidence/r01-e1.txt, evidence/r01-faltou.log |\n"
                              "| E2 | PASS | evidence/r01-e2.txt, evidence/r02-outra.txt |\n")
        self.defeito(f"E1: missing evidence: {self.run_dir / 'evidence/r01-faltou.log'}",
                     "E2: evidence 'evidence/r02-outra.txt', expected evidence/r01-<file>")

    def test_zero_testes(self):
        self.report(commands=f"{COMANDOS_QA}- make test-x → 0; 0 testes executados\n")
        self.defeito("mention of zero tests: '- make test-x → 0; 0 testes executados'")
        self.report(commands=f"{COMANDOS_QA}- {COMANDO_QA}, 0 testes falharam\n- make y → 0; 10 testes\n")
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def test_zero_testes_do_swift_testing_com_contagem_positiva(self):
        """O `swift test` imprime o "0 tests" do runner Swift Testing quando o pacote só tem XCTest; o
        QA comenta a linha e o reask custava ~US$ 0,25 por execução. Com contagem positiva no relatório, não é defeito."""
        for line in ('- A linha "Test run with 0 tests" do Swift Testing é só o runner; os testes são XCTest.\n',
                      "- swift-testing: 0 testes (sem suítes)\n"):
            with self.subTest(line=line):
                self.report(extra=line)
                self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def test_zero_testes_do_swift_testing_sem_contagem_positiva(self):
        """Pacote só com Swift Testing que rodou zero testes: nenhuma contagem positiva, segue defeito."""
        self.report(commands=f"- make test-file ARQ=ATests → 0\n- conferi {LOG_GATE} → 0\n",
                       extra="- Swift Testing: 0 testes\n")
        self.defeito("mention of zero tests: '- Swift Testing: 0 testes'")

    def test_zero_testes_do_swift_testing_com_contagem_so_fora_de_comandos(self):
        """A contagem que isenta é a de comando executado (`## Commands`); "o contrato pede 2 testes" não conta."""
        self.report(commands=f"- make test-file ARQ=ATests → 0\n- conferi {LOG_GATE} → 0\n",
                       extra="- SwiftTesting: 0 testes\n- o contrato pede 2 testes novos\n")
        self.defeito("mention of zero tests: '- SwiftTesting: 0 testes'")
        self.report(commands=f"- make test-file ARQ=ATests → 0; 1 teste\n- conferi {LOG_GATE} → 0\n",
                       extra="- SwiftTesting: 0 testes\n")
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def test_fail_e_blocked_nao_pedem_reask(self):
        self.report(verdict="FAIL", table="| E1 | FAIL | evidence/r01-e1.txt |\n| E2 | PASS | evidence/r01-e2.txt |\n",
                       sintoma="- E1: testSalvaOffline: não salva sem rede\n- baseline: make verify: erro de link\n")
        code, lines, pending = self.outcome()
        self.assertEqual((code, lines), (1, ["result: FAIL", "fingerprint: E1: testSalvaOffline",
                                                 "fingerprint: baseline: make verify"]))
        self.assertEqual(pending, [NAO_CONFERIDO])
        self.report(verdict="BLOCKED", sintoma="- E1: x: y\n")
        code, lines, pending = self.outcome()
        self.assertEqual((code, lines, pending), (1, ["result: BLOCKED"], [NAO_CONFERIDO]))

    def test_fail_sem_sintoma(self):
        self.report(verdict="FAIL")
        self.assertEqual(self.outcome()[:2], (1, ["result: FAIL", "fingerprint: -"]))

    def test_fail_repete_impressao_digital_de_rodada_anterior(self):
        self.report(verdict="FAIL", sintoma="- E1: testA: sintoma velho\n- E2: testB: outro\n")
        self.gravar_run(round_nn="02", fase="qa")
        (self.run_dir / "round-01-qa-reask.md").write_text(
            "# QA\n- run: x\n- verdict: FAIL\n## Symptom\n- E1: testA: reask\n")
        self.report(name="round-02-qa.md", verdict="FAIL", round="02",
                       sintoma="- E1: testA: sintoma novo\n- E2: testC: diferente\n")
        code, lines, pending = self.outcome()
        self.assertEqual((code, lines), (1, ["result: FAIL",
                                                "fingerprint: E1: testA; already appeared in the FAIL of round 01",
                                                "fingerprint: E2: testC"]))
        self.assertEqual(pending, ["not checked: equivalence of the symptom with the FAIL of a previous round"])

    def test_rodada_anterior_pass_nao_conta(self):
        (self.run_dir / "round-01-qa.md").write_text("# QA\n- verdict: PASS\n## Symptom\n- E1: testA: x\n")
        self.gravar_run(round_nn="02", fase="qa")
        self.report(name="round-02-qa.md", verdict="FAIL", round="02", sintoma="- E1: testA: y\n")
        self.assertEqual(self.outcome()[:2], (1, ["result: FAIL", "fingerprint: E1: testA"]))

    def test_reask(self):
        self.report(name="round-01-qa-reask.md")
        self.assertEqual(self.outcome("--report", "round-01-qa-reask.md")[:2],
                         (0, ["ok", "result: formal PASS"]))
        self.assertEqual(self.rodar("qa", "--report", "round-01-qa-outro.md")[0], 2)

    def test_perfil_sem_gate_ou_contrato_ausente_saem_com_2(self):
        self.report()
        (self.run_dir / "contract-r1.md").unlink()
        self.assertEqual(self.rodar("qa")[0], 2)

    def test_nunca_grava_run_md_nem_altera_worktree(self):
        self.report()
        run_md = (self.run_dir / "run.md").read_text()
        self.outcome()
        self.assertEqual((self.run_dir / "run.md").read_text(), run_md)
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")


class EnvioTest(Base):
    """`rounds.py submit`: o handoff só aparece com o gate em 0 e uma revisão, os dois no `HEAD` validado."""

    def setUp(self):
        super().setUp()
        self.commit = self.validated = self.commitar()
        self.gate()
        self.review()

    def gate(self, code: str = "0", note: str | None = "gate r01", log: str | None = "ok\n",
             commit: str | None = "HEAD", command: str | None = GATE):
        """O gate do Orchestrator (`modos/revisao.md`): a nota de `## Notes` e a evidência da rodada, que começa
        por `commit: <SHA>` e `$ <comando>`; `log=""` grava o arquivo vazio e `log=None` não o grava."""
        file = self.run_dir / "evidence" / "r01-gate-orchestrator.txt"
        file.unlink(missing_ok=True)
        self.gravar_run(fase="review")  # recomeça `## Notes`, sem a nota do gate anterior
        arquivo_run = self.run_dir / "run.md"
        arquivo_run.write_text(arquivo_run.read_text().replace(
            "\n## Notes", f"- last validated commit: {self.validated}\n\n## Notes", 1))
        if log:
            header = (f"commit: {self.commit if commit == 'HEAD' else commit}\n" if commit else "")
            file.write_text(header + (f"$ {command}\n" if command else "") + log)
        elif log is not None:
            file.write_text("")
        if note is not None:
            with (self.run_dir / "run.md").open("a") as run:
                run.write(f"- 2026-11-13T19:40:00Z {note}: {code}\n")

    def review(self, name: str = "review-01.md", commit: str | None = None):
        (self.run_dir / name).write_text(f"# Review\n- commit: {commit or self.commit}\n- verdict: APPROVE\n")

    def defeito(self, *problems: str):
        code, lines = self.rodar("submit")
        self.assertEqual((code, lines), (1, list(problems)))

    def test_gate_e_revisao_no_head_liberam(self):
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))

    def test_sem_revisao(self):
        (self.run_dir / "review-01.md").unlink()
        self.defeito("no review-NN.md: submission requires a review")

    def test_revisao_de_outro_commit(self):
        self.review(commit=self.base)
        self.defeito(f"review-01.md is from commit {self.base!r}, worktree HEAD is {self.commit}")

    def test_vale_a_ultima_revisao_e_o_retry_vence(self):
        self.review(commit=self.base)
        self.review("review-01-retry.md")
        self.assertEqual(self.rodar("submit")[0], 0)
        self.review("review-02.md", commit=self.base)
        self.defeito(f"review-02.md is from commit {self.base!r}, worktree HEAD is {self.commit}")

    def test_commit_novo_depois_da_revisao_recusa(self):
        velho, new = self.commit, self.commitar({"Sources/A.swift": "let a = 9\n"})
        self.defeito(f"Orchestrator gate with commit {velho!r}, worktree HEAD is {new}",
                     f"last validated commit {velho!r}, worktree HEAD is {new}",
                     f"review-01.md is from commit {velho!r}, worktree HEAD is {new}")

    def test_worktree_suja(self):
        self.escrever(self.wt, "lixo.txt", "x")
        self.defeito("git status --porcelain of the worktree is not empty: ?? lixo.txt")

    def test_gate_do_orquestrador_ausente(self):
        file = self.run_dir / "evidence" / "r01-gate-orchestrator.txt"
        self.gate(note=None)
        self.defeito("Orchestrator gate without the note `gate r01: <code>` in ## Notes")
        self.gate(log=None)
        self.defeito(f"Orchestrator gate without {file} (missing or empty)")
        self.gate(log="")
        self.defeito(f"Orchestrator gate without {file} (missing or empty)")
        self.gate(note=None, log=None)
        self.defeito("Orchestrator gate without the note `gate r01: <code>` in ## Notes",
                     f"Orchestrator gate without {file} (missing or empty)")

    def test_gate_do_orquestrador_diferente_de_zero_nao_vale(self):
        self.gate(code="2")  # a última nota da rodada vale
        self.defeito("Orchestrator gate → code 2, expected 0")
        self.gate(code="0")
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))

    def test_nota_do_gate_de_execucao_antiga_e_de_outra_rodada(self):
        self.gate(note="gate reexecutado r01")  # a nota da reexecução antiga não vale como a do gate
        self.defeito("Orchestrator gate without the note `gate r01: <code>` in ## Notes")
        self.gate(note="gate r02")  # a nota de outra rodada não vale
        self.defeito("Orchestrator gate without the note `gate r01: <code>` in ## Notes")
        self.gate(note="effective gate", code=GATE)  # outra nota, não é a do gate
        self.defeito("Orchestrator gate without the note `gate r01: <code>` in ## Notes")

    def test_contagem_de_testes_do_log_do_gate_fica_com_o_revisor(self):
        """O log real mistura contadores (xcsift, Swift Testing, bundle vazio): o script não o varre."""
        self.gate(log="✔ Test run with 0 tests passed after 0.001 seconds.\npassed_tests: 1891\n")
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))

    def test_gate_de_outro_head(self):
        """A evidência traz o SHA do HEAD avaliado: gate de outro commit não vale."""
        self.gate(commit=self.base)
        self.defeito(f"Orchestrator gate with commit {self.base!r}, worktree HEAD is {self.commit}")
        self.gate(commit=None)
        self.defeito("Orchestrator gate without the line `commit: <SHA>` in the evidence")

    def test_gate_com_comando_ou_destino_de_outra_execucao(self):
        """Do gate removido do QA: o comando da evidência é o `gate` da execução, com o destino dela."""
        self.gate(command="make verify-lite")
        self.defeito("Orchestrator gate with command 'make verify-lite', expected the run's gate")
        self.gate(command=None)
        self.defeito("Orchestrator gate without the line `$ <command>` in the evidence")
        self.gate(command=GATE.replace(RUN_ID, OUTRO))
        self.defeito(f"Orchestrator gate with destination 'fire-{OUTRO}', which is not from this run "
                     f"({RUN_ID} or the UDID recorded in environment.md)")
        self.gate(command=GATE.replace(f"name=fire-{RUN_ID}", f"id={UDID}"))
        self.defeito("Orchestrator gate with command "
                     f"{GATE.replace(f'name=fire-{RUN_ID}', f'id={UDID}')!r}, expected the run's gate")

    def test_destino_do_gate_pode_ser_valor_de_campo_de_recurso(self):
        """O destino que o `environment.md` registra para a execução (aqui o UDID) vale como o RUN_ID."""
        (self.run_dir / "environment.md").write_text(f"- worktree: {self.wt}\n- simulator: {UDID}\n- teardown: x\n")
        self.gate(command=GATE.replace(f"fire-{RUN_ID}", UDID))
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))
        self.gate(command=GATE.replace(f"fire-{RUN_ID}", OUTRO_UDID))
        self.defeito(f"Orchestrator gate with destination {OUTRO_UDID!r}, which is not from this run "
                     f"({RUN_ID} or the UDID recorded in environment.md)")

    def test_gate_efetivo_da_nota_substitui_o_do_perfil(self):
        self.gate(command="make verify-lite")
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-13T19:41:00Z effective gate: make verify-lite\n")
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))


class QaReduzidoTest(QaBase):
    """QA reduzido (etapa 5): a rodada 02 só muda teste sobre o commit com `PASS` da rodada 01."""

    def setUp(self):
        super().setUp()
        self.report()  # PASS da r01 no commit validado
        self.previous = self.commit
        self.new = self.commitar({"DemoAppTests/ATests.swift": TESTES + "func testQuatro() {}\n"})
        (self.run_dir / "evidence" / "r02-e1.txt").write_text("ok\n")
        (self.run_dir / "evidence" / "r02-discriminates.txt").write_text("sem o fundo falha; com o fundo passa\n")
        self.prepare()

    def prepare(self, note: str | None = None, contract: str = "contract-r1.md"):
        """Run na r02 com o gate do Orchestrator (r02) e a nota do QA reduzido."""
        notes = note if note is not None else f"- 2026-11-14T10:00:00Z reduced qa r02: {self.previous}..{self.new}\n"
        self.gravar_run(round_nn="02", fase="qa")
        text = (self.run_dir / "run.md").read_text().replace("contract-r1.md", contract)
        (self.run_dir / "run.md").write_text(text + notes + "- 2026-11-14T10:05:00Z gate r02: 0\n")
        (self.run_dir / "evidence" / "r02-gate-orchestrator.txt").write_text(f"commit: {self.new}\n$ {GATE}\nok\n")

    def reduced(self, table: str | None = None, **troca):
        table = table if table is not None else ("| E1 | PASS | evidence/r02-e1.txt |\n"
                                                    "| E2 | PASS | inherited r01 |\n")
        self.report("round-02-qa.md", table=table, commands=COMANDOS_QA.replace("r01", "r02"),
                       **{"round": "02", "commit": self.new, **troca})

    def defeito(self, *esperados: str):
        code, lines = self.rodar("qa")
        self.assertEqual(code, 1)
        self.assertEqual(lines[-2], "result: formal defect")
        for expected in esperados:
            self.assertIn(expected, lines)

    def test_pass_formal_com_expectativa_herdada(self):
        self.reduced()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "result: formal PASS", NAO_CONFERIDO]))

    def test_herdada_sem_a_nota(self):
        self.prepare(note="")
        self.reduced()
        self.defeito("reduced qa: without the note `reduced qa r02: <previous SHA>..<SHA>` in ## Notes")

    def test_diff_que_toca_producao(self):
        self.new = self.commitar({"Sources/A.swift": "let a = 3\n"})
        self.prepare()
        self.reduced()
        self.defeito("reduced qa: the diff touches files outside test_paths: Sources/A.swift")

    def test_sem_contraprova(self):
        (self.run_dir / "evidence" / "r02-discriminates.txt").unlink()
        self.reduced()
        code, lines = self.rodar("qa")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("reduced qa: missing or empty counterproof") for l in lines))

    def test_sem_expectativa_com_evidencia_propria(self):
        self.reduced(table="| E1 | PASS | inherited r01 |\n| E2 | PASS | inherited r01 |\n")
        self.defeito("reduced qa: no expectation with evidence from the round itself")

    def test_herdada_de_rodada_sem_pass_herdado(self):
        self.reduced(table="| E1 | PASS | evidence/r02-e1.txt |\n| E2 | PASS | inherited r03 |\n")
        self.defeito("E2: inherited from r03, but the inherited PASS is r01's")

    def test_herdada_de_expectativa_sem_pass_na_rodada_de_origem(self):
        self.commit = self.previous
        self.report(table="| E1 | PASS | evidence/r01-e1.txt |\n")
        self.reduced()
        self.defeito("E2: no PASS in r01")

    def test_nota_que_nao_termina_no_head(self):
        self.prepare(note=f"- 2026-11-14T10:00:00Z reduced qa r02: {self.previous}..{self.previous}\n")
        self.reduced()
        code, lines = self.rodar("qa")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith(f"reduced qa: the note ends at {self.previous}") for l in lines))

    def test_partida_sem_relatorio_pass(self):
        self.prepare(note=f"- 2026-11-14T10:00:00Z reduced qa r02: {self.base}..{self.new}\n")
        self.reduced()
        self.defeito(f"reduced qa: no PASS report of a previous round with commit {self.base}")

    def test_contrato_mudou_desde_o_pass_herdado(self):
        (self.run_dir / "contract-r2.md").write_text((self.run_dir / "contract-r1.md").read_text())
        self.prepare(contract="contract-r2.md")
        self.reduced(contract="contract-r2.md")
        self.defeito("reduced qa: the contract changed since the inherited PASS")

    def test_sem_herdada_a_rodada_segue_o_qa_completo(self):
        (self.run_dir / "evidence" / "r02-e2.txt").write_text("ok\n")
        self.reduced(table="| E1 | PASS | evidence/r02-e1.txt |\n| E2 | PASS | evidence/r02-e2.txt |\n")
        self.assertEqual(self.rodar("qa"), (0, ["ok", "result: formal PASS", NAO_CONFERIDO]))


class QaProporcionalTest(QaBase):
    """QA proporcional (etapa 5, passo 7): a rodada 02 corrige achado menor de review-01 sobre o `PASS` da r01."""

    AJUSTE = '- 2026-12-08T10:00:00Z adjustment review-01: "fix F1"\n'
    HERANCA = "- E2: o diff só toca Sources/A.swift, fora do fluxo de E2\n"

    def setUp(self):
        super().setUp()
        self.report()  # PASS da r01 no commit validado
        self.previous = self.commit
        self.new = self.commitar({"Sources/A.swift": "let a = 3\n"})
        (self.run_dir / "evidence" / "r02-e1.txt").write_text("ok\n")
        self.review("| F1 | minor | Sources/A.swift:1 | x | y |\n")
        self.prepare()

    def review(self, lines: str):
        (self.run_dir / "review-01.md").write_text(
            f"# Review 01\n- run: {RUN_ID}\n- review: 01\n- commit: {self.previous}\n- verdict: REQUEST-CHANGES\n\n"
            f"| Id | Severity | Location | Finding | Suggestion |\n|---|---|---|---|---|\n{lines}")

    def prepare(self, note: str | None = None, decision: str | None = None, round_nn: str = "02",
                 contract: str = "contract-r1.md"):
        notes = note if note is not None else (
            f"- 2026-12-08T10:01:00Z proportional qa r{round_nn}: {self.previous}..{self.new} (review-01)\n")
        self.gravar_run(round_nn=round_nn, fase="qa")
        text = (self.run_dir / "run.md").read_text().replace("contract-r1.md", contract)
        (self.run_dir / "run.md").write_text(text + notes + f"- 2026-12-08T10:05:00Z gate r{round_nn}: 0\n\n"
                                             "## Decisions\n" + (self.AJUSTE if decision is None else decision))
        (self.run_dir / "evidence" / f"r{round_nn}-gate-orchestrator.txt").write_text(
            f"commit: {self.new}\n$ {GATE}\nok\n")

    def proporcional(self, table: str | None = None, heranca: str | None = None, round_nn: str = "02", **troca):
        table = table if table is not None else (f"| E1 | PASS | evidence/r{round_nn}-e1.txt |\n"
                                                    "| E2 | PASS | inherited r01 |\n")
        self.report(f"round-{round_nn}-qa.md", table=table, commands=COMANDOS_QA.replace("r01", f"r{round_nn}"),
                       extra="\n## Inheritance\n" + (self.HERANCA if heranca is None else heranca),
                       **{"round": round_nn, "commit": self.new, **troca})

    def defeito(self, *esperados: str):
        code, lines = self.rodar("qa")
        self.assertEqual(code, 1, lines)
        self.assertEqual(lines[-2], "result: formal defect")
        for expected in esperados:
            self.assertIn(expected, lines)

    def test_pass_formal_com_correcao_de_producao(self):
        self.proporcional()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "result: formal PASS", NAO_CONFERIDO]))

    def test_herdada_sem_linha_em_heranca(self):
        self.proporcional(heranca="")
        self.defeito("proportional qa: E2 inherited without a reason in ## Inheritance")

    def test_heranca_sem_motivo(self):
        self.proporcional(heranca="- E2:\n")
        self.defeito("proportional qa: E2 inherited without a reason in ## Inheritance")

    def test_achado_bloqueante_selecionado(self):
        self.review("| F1 | blocking | Sources/A.swift:1 | x | y |\n")
        self.proporcional()
        self.defeito("proportional qa: the selection of review-01 includes blocking")

    def test_bloqueante_no_singular_nao_seleciona(self):
        self.prepare(decision='- 2026-12-08T10:00:00Z adjustment review-01: "fix F1 (não é blocking)"\n')
        self.proporcional()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "result: formal PASS", NAO_CONFERIDO]))

    def test_heranca_com_id_entre_crases(self):
        self.proporcional(heranca="- `E2`: o diff só toca Sources/A.swift\n")
        self.assertEqual(self.rodar("qa"), (0, ["ok", "result: formal PASS", NAO_CONFERIDO]))

    def test_selecao_por_texto_com_bloqueantes(self):
        self.review("| F1 | minor | Sources/A.swift:1 | x | y |\n| F2 | blocking | Sources/A.swift:1 | x | y |\n")
        self.prepare(decision='- 2026-12-08T10:00:00Z adjustment review-01: "Fix todos os blocking"\n')
        self.proporcional()
        self.defeito("proportional qa: the selection of review-01 includes blocking")

    def test_vale_a_ultima_decisao_de_ajuste(self):
        self.review("| F1 | minor | Sources/A.swift:1 | x | y |\n| F2 | blocking | Sources/A.swift:1 | x | y |\n")
        self.prepare(decision='- 2026-12-08T09:00:00Z adjustment review-01: "fix F2"\n' + self.AJUSTE)
        self.proporcional()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "result: formal PASS", NAO_CONFERIDO]))

    def test_sem_decisao_de_ajuste(self):
        self.prepare(decision="")
        self.proporcional()
        self.defeito("proportional qa: without the decision `adjustment review-01` in ## Decisions")

    def test_review_inexistente(self):
        (self.run_dir / "review-01.md").unlink()
        self.proporcional()
        self.defeito("proportional qa: missing review-01.md")

    def test_review_retry_vale_mais_que_o_nome_base(self):
        (self.run_dir / "review-01-retry.md").write_text(
            (self.run_dir / "review-01.md").read_text().replace("| F1 | minor |", "| F1 | blocking |"))
        self.proporcional()
        self.defeito("proportional qa: the selection of review-01 includes blocking")

    def test_so_o_retry_existe(self):
        (self.run_dir / "review-01.md").rename(self.run_dir / "review-01-retry.md")
        self.proporcional()
        self.assertEqual(self.rodar("qa"), (0, ["ok", "result: formal PASS", NAO_CONFERIDO]))

    def test_selecao_sem_ids(self):
        self.review("| F1 | blocking | Sources/A.swift:1 | x | y |\n")
        self.prepare(decision='- 2026-12-08T10:00:00Z adjustment review-01 (pilot): "Fix a selection"\n')
        self.proporcional()
        self.defeito("proportional qa: the selection of review-01 reaches no finding")

    def test_ajuste_posterior_de_outra_origem(self):
        self.prepare(decision=self.AJUSTE + '- 2026-12-08T11:00:00Z adjustment final (pilot): "corrigir o texto"\n')
        self.proporcional()
        self.defeito("proportional qa: the last adjustment decision is `adjustment final`, not `adjustment review-01`")

    def test_fail_depois_do_pass_herdado(self):
        self.report("round-02-qa.md", verdict="FAIL", round="02", commit=self.new)
        self.prepare(round_nn="03")
        self.proporcional(round_nn="03")
        self.defeito("proportional qa: FAIL in r02 after the PASS inherited from r01")

    def test_diff_com_teste_exige_contraprova(self):
        self.new = self.commitar({"DemoAppTests/ATests.swift": TESTES + "func testQuatro() {}\n"})
        self.prepare()
        self.proporcional()
        code, lines = self.rodar("qa")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("proportional qa: missing or empty counterproof") for l in lines), lines)

    def test_contrato_mudou(self):
        (self.run_dir / "contract-r2.md").write_text((self.run_dir / "contract-r1.md").read_text())
        self.prepare(contract="contract-r2.md")
        self.proporcional(contract="contract-r2.md")
        self.defeito("proportional qa: the contract changed since the inherited PASS")

    def test_sem_nota_da_rodada(self):
        self.prepare(note=f"- 2026-12-08T10:01:00Z proportional qa r03: {self.previous}..{self.new} (review-01)\n")
        self.proporcional()
        self.defeito("reduced qa: without the note `reduced qa r02: <previous SHA>..<SHA>` in ## Notes")


class ObstaculosTest(Base):
    def report(self, name: str, *lines: str):
        body = "".join(f"- {l}\n" for l in lines) or "-\n"
        (self.run_dir / name).write_text(f"# Rodada\n- run: {RUN_ID}\n## Obstacles\n{body}## Observations\n- -\n")

    def obstacles(self, role: str) -> tuple[int, list[str]]:
        return self.rodar("obstacles", role)

    def test_rodada_01_imprime_so_traco(self):
        self.report("round-01-build.md", "make x → erro; workaround: y; source: z")
        self.assertEqual(self.obstacles("Developer"), (0, ["-"]))
        self.assertEqual(self.obstacles("QA"), (0, ["-"]))

    def test_rodada_03_traz_rodadas_anteriores_sem_duplicata_a_mais_recente_primeiro(self):
        self.gravar_run(round_nn="03")
        self.report("round-01-qa.md", "velho → a", "repetido → b", "none", "-")
        self.report("round-02-qa.md", "novo → c", "repetido → b")
        self.report("round-03-qa.md", "vigente → d")
        self.assertEqual(self.obstacles("QA"), (0, ["- novo → c", "- repetido → b", "- velho → a"]))

    def test_relatorio_de_retry_vence(self):
        self.gravar_run(round_nn="02")
        self.report("round-01-qa.md", "original → a")
        self.report("round-01-qa-reask.md", "refeito → b")
        self.assertEqual(self.obstacles("QA"), (0, ["- refeito → b"]))

    def test_teto_de_dez_linhas(self):
        self.gravar_run(round_nn="02")
        self.report("round-01-qa.md", *[f"passo {i} → erro" for i in range(15)])
        code, lines = self.obstacles("QA")
        self.assertEqual((code, len(lines)), (0, 10))
        self.assertEqual(lines[0], "- passo 0 → erro")

    def test_programador_descarta_id_de_expectations_e_run_dir_e_conta(self):
        self.gravar_run(round_nn="02")
        self.report("round-01-build.md", "teste da E2 falha → x", f"abre {self.run_dir}/a → y", "make z → w")
        self.assertEqual(self.obstacles("Developer"), (0, ["- make z → w", "discarded: 2"]))

    def test_qa_mantem_linha_com_id_de_expectations(self):
        self.gravar_run(round_nn="02")
        self.report("round-01-qa.md", "E1 não roda → x")
        self.assertEqual(self.obstacles("QA"), (0, ["- E1 não roda → x"]))

    def test_papeis_nao_se_misturam(self):
        self.gravar_run(round_nn="02")
        self.report("round-01-build.md", "do build → a")
        self.report("round-01-qa.md", "do qa → b")
        self.assertEqual(self.obstacles("Developer"), (0, ["- do build → a"]))
        self.assertEqual(self.obstacles("QA"), (0, ["- do qa → b"]))

    def test_linha_com_nenhum_no_inicio_e_ignorada(self):
        self.gravar_run(round_nn="02")
        self.report("round-01-qa.md", "None.", "NONE today", "none; all good", "real → erro",
                       "None of the simulators free → simctl falhou")
        self.assertEqual(self.obstacles("QA"),
                         (0, ["- real → erro", "- None of the simulators free → simctl falhou"]))

    def test_qa_descarta_e_conta_linha_que_o_pedido_recusaria(self):
        self.gravar_run(round_nn="02")
        self.report("round-01-qa.md", "cita contract-r2.md → x", "placeholder {DEVICE} → y", "real → erro")
        self.assertEqual(self.obstacles("QA"), (0, ["- real → erro", "discarded: 2"]))

    def test_relatorio_anterior_fora_de_utf8_sai_com_2(self):
        self.gravar_run(round_nn="02")
        (self.run_dir / "round-01-qa.md").write_bytes(b"## Obst\xc3\xa1culos\n- \xff\n")
        self.assertEqual(self.obstacles("QA")[0], 2)

    def test_uso_errado_e_run_md_ilegivel_saem_com_2(self):
        self.assertEqual(self.rodar("obstacles", "Orchestrator")[0], 2)
        self.assertEqual(self.rodar("obstacles")[0], 2)
        (self.run_dir / "run.md").unlink()
        self.assertEqual(self.obstacles("QA")[0], 2)


class QaAparenciaTest(QaBase):
    """Aceite visual informativo: com a coluna `class` no contrato, o `qa` calcula as medidas da rodada e compara
    com o veredito do QA, sem mudar o resultado."""

    TABLE = ("## Context\n| mode | element | property | class | value | source |\n| --- | --- | --- | --- | --- | --- |\n"
              "| all | A | height | fixed | 50 | t |\n\n- variants: -\n")

    def measurements(self, height: float = 50, commit: str | None = None):
        data = {"format": "fire-measurements/1", "commit": commit or self.commit, "platform": "ios", "variant": {},
                 "screen": {"width": 400, "height": 800}, "safe_area": {"top": 50, "base": 30},
                 "elements": {"A": {"frame": [16, 400, 368, height], "role": "control"}}}
        (self.run_dir / "evidence" / "r01-measurements-padrao.json").write_text(json.dumps(data))

    def com_tabela(self):
        contract = self.run_dir / "contract-r1.md"
        contract.write_text(contract.read_text().replace("## Expectations", self.TABLE + "## Expectations"))

    def test_sem_coluna_classe_nao_imprime(self):
        self.report()
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))
        self.assertFalse((self.run_dir / "round-01-qa-appearance.txt").exists())

    def test_aprovado(self):
        self.com_tabela()
        self.measurements()
        self.report()
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS",
                                                    "appearance: validator approved; QA PASS (informative)"]))

    def test_divergencia_nao_reprova(self):
        self.com_tabela()
        self.measurements(height=60)
        self.report()
        code, lines, _ = self.outcome()
        self.assertEqual(code, 0)
        self.assertEqual(lines[:2], ["ok", "result: formal PASS"])
        self.assertIn("measured 60.0, expected 50.0", lines[2])
        self.assertEqual(lines[3:], ["appearance: validator failed; QA PASS (informative)",
                                      "appearance: divergence: QA PASS with a failed or unmeasured row"])
        registro = (self.run_dir / "round-01-qa-appearance.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(registro, lines[2:])

    def test_commit_de_outra_rodada_e_sem_arquivo(self):
        self.com_tabela()
        self.measurements(commit="f" * 40)
        self.report(verdict="FAIL", sintoma="- E1: x: y\n")
        lines = self.outcome()[1]
        self.assertTrue(any("commit 'ffff" in l for l in lines), lines)
        self.assertEqual(lines[-1], "appearance: validator failed; QA FAIL (informative)")
        (self.run_dir / "evidence" / "r01-measurements-padrao.json").unlink()
        self.assertIn("appearance: no measurements file", self.outcome()[1])


class Revisao(Base):
    """`rounds.py review`: todo `Local` do `review-NN.md` cita `caminho:linha` existente no commit validado."""

    def prepare(self, locais: list[str]) -> str:
        commit = self.commitar()
        run = (self.run_dir / "run.md").read_text()
        (self.run_dir / "run.md").write_text(
            run.replace("- phase: build", "- phase: review").replace(
                "\n## Notes", f"- last validated commit: {commit}\n- next action: await Reviewer review-01 (full)\n\n## Notes", 1))
        lines = "".join(f"| F{i} | minor | {loc} | x | y |\n" for i, loc in enumerate(locais, 1))
        (self.run_dir / "review-01.md").write_text(
            "# Review 01\n- verdict: REQUEST-CHANGES\n\n| Id | Severity | Location | Finding | Suggestion |\n|---|---|---|---|---|\n"
            + lines)
        return commit

    def test_citacao_existente_passa(self):
        self.prepare(["Sources/A.swift:1", "`DemoAppTests/ATests.swift:2-3`", "Sources/A.swift:1; Sources/A.swift:1"])
        code, output = self.rodar("review")
        self.assertEqual((code, output[0]), (0, "ok"), output)

    def test_local_sem_linha_arquivo_ausente_e_linha_fora_reprovam(self):
        self.prepare(["Sources/A.swift", "Sources/Nao.swift:1", "Sources/A.swift:99"])
        code, output = self.rodar("review")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("F1: Location without path:line") for l in output), output)
        self.assertTrue(any(l.startswith("F2: Sources/Nao.swift does not exist") for l in output), output)
        self.assertTrue(any(l.startswith("F3: Sources/A.swift:99 is outside the file") for l in output), output)

    def test_retry_le_o_relatorio_retry_e_recusa_outro_nome(self):
        self.prepare(["Sources/A.swift"])
        (self.run_dir / "review-01-retry.md").write_text(
            "| Id | Severity | Location | Finding | Suggestion |\n|---|---|---|---|---|\n| F1 | minor | Sources/A.swift:1 | x | y |\n")
        self.assertEqual(self.rodar("review", "--report", "review-01-retry.md")[0], 0)
        self.assertEqual(self.rodar("review", "--report", "review-02.md")[0], 2)

    def test_sem_proxima_acao_de_revisor_sai_2(self):
        self.commitar()
        self.assertEqual(self.rodar("review")[0], 2)


if __name__ == "__main__":
    unittest.main()
