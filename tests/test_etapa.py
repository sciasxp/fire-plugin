"""Wrapper por etapa do Fire (`scripts/step.py`): `open`, `worktree` e `build`."""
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
from tests.harness import env_fake
from tests.test_rodada import BuildBase, NAO_CONFERIDO, RUN_ID as RUN_ID_BUILD

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/fire/scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import artifacts  # noqa: E402
import step  # noqa: E402
import project  # noqa: E402
import rounds  # noqa: E402
from harness import audit, fire_format as ff, projetos  # noqa: E402
FIRE = ROOT / "skills/fire"
ETAPA = ROOT / "skills/fire/scripts/step.py"
PERFIL = ROOT / "tests/fixtures/projetos/demo-uikit.md"
UUID = "A1B2C3D4-E5F6-47A8-9012-3456789ABCDE"
RUN_ID = "20261124T120000Z"
PLUGIN = f"plugin: {json.loads((ROOT / '.claude-plugin/plugin.json').read_text())['version']}"


class AbrirTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.env = env_fake.install(self.tmp / "fake", username="qa-user")
        self.repo = self.tmp / "alvo"
        self.outro = self.tmp / "outro"
        for pasta in (self.repo, self.outro):
            pasta.mkdir()
            subprocess.run(["git", "-C", str(pasta), "init", "-q"], check=True)
        self.perfis = self.tmp / "perfis"
        self.perfis.mkdir()
        texto = re.sub(r"^- repository:.*$", f"- repository: {self.repo}", PERFIL.read_text(), flags=re.M)
        (self.perfis / "demo-uikit.md").write_text(texto)

    def abrir(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(ETAPA), "open", *args], env=env or self.env,
                              capture_output=True, text=True)

    def test_abrir_imprime_identidade_perfil_e_raizes(self):
        feito = self.abrir("--cwd", str(self.repo), "--profiles", str(self.perfis))
        self.assertEqual(feito.returncode, 0, feito.stderr)
        maquina = f"macos:{UUID}" if sys.platform == "darwin" else f"linux:{step.MACHINE_ID.read_text().strip()}"
        self.assertEqual(feito.stdout.splitlines()[:3], [
            f"identity: {maquina}:qa-user",
            f"profile: {self.perfis / 'demo-uikit.md'}",
            f"roots: FIRE_OUT={Path(self.env['HOME']).resolve() / '.fire-out'} "
            f"FIRE_WORKTREE_ROOT={Path(self.env['HOME']).resolve() / '.fire-worktrees'}"])

    def test_plugin_sem_manifesto_sai_com_hifen(self):
        with mock.patch.object(step, "MANIFESTO", self.tmp / "ausente.json"):
            self.assertEqual(step.plugin(), "plugin: -")

    def test_abrir_imprime_a_ficha(self):
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin", "https://exemplo/r.git"], check=True)
        env = {**self.env, "FIRE_OUT": "~/saida", "FIRE_WORKTREE_ROOT": ""}
        feito = self.abrir("--cwd", str(self.repo), "--profiles", str(self.perfis), env=env)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        home = Path(self.env["HOME"]).resolve()
        ficha, _, corpo = feito.stdout.partition("--- perfil ---\n")
        self.assertEqual(ficha.splitlines()[2:], [
            f"roots: FIRE_OUT={home / 'saida'} FIRE_WORKTREE_ROOT={home / '.fire-worktrees'}",
            PLUGIN,
            f"repository: {self.repo}",
            "trust: waived (perfil fora do repositório)",
            "origin: https://exemplo/r.git"])
        (self.tmp / "copia.md").write_text(corpo)
        self.assertEqual(project.carregar(self.tmp / "copia.md"), project.carregar_perfil(self.perfis / "demo-uikit.md"))

    def test_abrir_sem_origin(self):
        feito = self.abrir("--cwd", str(self.repo), "--profiles", str(self.perfis))
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertIn("origin: -", feito.stdout.splitlines())


    def test_abrir_com_claude_pid_imprime_permissao(self):
        ps = self.tmp / "ps"
        ps.write_text("#!/bin/sh\necho 'claude --permission-mode acceptEdits'\n")
        ps.chmod(0o755)
        saida = io.StringIO()
        with mock.patch.object(step, "PS", str(ps)), mock.patch.object(step, "identidade", lambda: "macos:x:y"), \
                mock.patch.dict("os.environ", {"CLAUDE_PID": "123"}), contextlib.redirect_stdout(saida):
            self.assertEqual(step._cli_abrir(self.repo, None, self.perfis), 0)
        self.assertIn("permission: ok (acceptEdits por argumentos)", saida.getvalue().splitlines())
        self.assertLess(saida.getvalue().index("permission:"), saida.getvalue().index("--- perfil ---"))

    def test_abrir_mostra_os_comandos_do_perfil_do_repositorio_ate_a_aprovacao(self):
        arquivo = self.repo / ".fire" / "project.md"
        arquivo.parent.mkdir()
        arquivo.write_text("# Project x\n- profile: fire-project/1\n- name: x\n- base: main\n- test: t <a>\n"
                           "- gate: make tudo\n- test_pattern: t\n- test_paths: t/*\n")
        env = {**self.env, "FIRE_CONFIG": str(self.tmp / "config")}
        linhas = self.abrir("--cwd", str(self.repo), env=env).stdout.splitlines()
        pendente = next(l for l in linhas if l.startswith("trust: pending "))
        self.assertEqual([l for l in linhas if l.startswith("command: ")],
                         ["command: test: t <a>", "command: gate: make tudo"])
        subprocess.run([sys.executable, str(ETAPA.parent / "project.py"), "approve", str(arquivo), "--hash",
                        pendente.split()[-1]], env=env, check=True, capture_output=True)
        self.assertIn("trust: approved", self.abrir("--cwd", str(self.repo), env=env).stdout.splitlines())

    def test_identidade_no_linux_vem_do_machine_id(self):
        arquivo = self.tmp / "machine-id"
        arquivo.write_text("0123456789abcdef0123456789abcdef\n")
        with mock.patch.object(step, "_saida", lambda *c: "ana\n"):
            self.assertEqual(step.identidade("linux", arquivo), "linux:0123456789abcdef0123456789abcdef:ana")
            for ruim in ("uninitialized\n", ""):
                arquivo.write_text(ruim)
                with self.assertRaises(step.Indisponivel):
                    step.identidade("linux", arquivo)
            for sistema, caminho in (("linux", self.tmp / "sem"), ("win32", arquivo)):
                with self.assertRaises(step.Indisponivel):
                    step.identidade(sistema, caminho)

    def test_abrir_com_nome(self):
        feito = self.abrir("--cwd", str(self.tmp), "--name", "demo-uikit", "--profiles", str(self.perfis))
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertEqual(feito.stdout.splitlines()[1], f"profile: {self.perfis / 'demo-uikit.md'}")

    def test_perfil_indefinido_sai_2_com_candidatos(self):
        feito = self.abrir("--cwd", str(self.outro), "--profiles", str(self.perfis))
        self.assertEqual(feito.returncode, 2)
        self.assertTrue(feito.stdout.startswith("reason: nenhum perfil para o repositório"), feito.stdout)
        self.assertIn("candidates: demo-uikit", feito.stdout)
        self.assertIn(f"candidate: demo-uikit | {self.repo}", feito.stdout.splitlines())
        self.assertNotIn("identity:", feito.stdout)

    def test_candidato_ilegivel_sai_com_hifens(self):
        saida = io.StringIO()
        indefinida = project.SelecaoIndefinida("mais de um perfil", ["demo-uikit", "sumido"])
        with mock.patch.object(step, "identidade", lambda: "macos:x:y"), \
                mock.patch.object(step.project, "selecionar", side_effect=indefinida), contextlib.redirect_stdout(saida):
            self.assertEqual(step._cli_abrir(self.repo, None, self.perfis), 2)
        linhas = saida.getvalue().splitlines()
        self.assertEqual(linhas[1], "candidates: demo-uikit;sumido")
        self.assertEqual(linhas[2:], [f"candidate: demo-uikit | {self.repo}", "candidate: sumido | -"])

    def test_identidade_indisponivel_sai_2_antes_do_perfil(self):
        quebrado = self.tmp / "quebrado"
        quebrado.mkdir()
        for comando in ("ioreg", "id"):  # o Linux não usa o `ioreg`
            (quebrado / comando).write_text("#!/bin/sh\nexit 1\n")
            (quebrado / comando).chmod(0o755)
        env = {**self.env, "PATH": f"{quebrado}:{self.env['PATH']}"}
        feito = self.abrir("--cwd", str(self.outro), "--profiles", str(self.perfis), env=env)
        self.assertEqual(feito.returncode, 2)
        self.assertTrue(feito.stdout.splitlines()[0].startswith("reason: identidade indisponível"), feito.stdout)
        self.assertNotIn("candidates:", feito.stdout)

    def test_uso_errado_sai_2_sem_motivo(self):
        feito = self.abrir("--profiles", str(self.perfis))
        self.assertEqual(feito.returncode, 2)
        self.assertNotIn("reason:", feito.stdout)  # o SKILL separa os casos de saída 2 pela linha reason:
        self.assertIn("--cwd", feito.stderr)


class PermissaoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.settings = self.tmp / "settings.json"

    def ps(self, saida: str, codigo: int = 0) -> str:
        caminho = self.tmp / "ps"
        caminho.write_text(f"#!/bin/sh\nprintf '%s\\n' {saida!r} >&{2 if codigo else 1}\nexit {codigo}\n")
        caminho.chmod(0o755)
        return str(caminho)

    def ver(self, args: str, codigo: int = 0, settings: dict | None = None, pid: str | None = "123") -> str | None:
        if settings is not None:
            self.settings.write_text(__import__("json").dumps(settings))
        ambiente = {} if pid is None else {"CLAUDE_PID": pid}
        return step.permissao(ambiente, ps=self.ps(args, codigo), settings=self.settings)

    def test_vereditos(self):
        casos = (
            ("claude --permission-mode acceptEdits", None, "permission: ok (acceptEdits por argumentos)"),
            ("/usr/local/bin/claude --permission-mode bypassPermissions", None,
             "permission: conflicting (--permission-mode bypassPermissions)"),
            ("claude --permission-mode auto", None, "permission: conflicting (--permission-mode auto)"),
            ("claude --permission-mode=bypassPermissions", None,
             "permission: conflicting (--permission-mode bypassPermissions)"),
            ("claude --permission-mode=acceptEdits", None, "permission: ok (acceptEdits por argumentos)"),
            ("claude --dangerously-skip-permissions", None, "permission: conflicting (--dangerously-skip-permissions)"),
            ("claude", {"permissions": {"defaultMode": "auto"}}, "permission: conflicting (settings.json defaultMode=auto)"),
            ("claude", {"permissions": {"defaultMode": "acceptEdits"}}, "permission: ok (acceptEdits por settings.json)"),
            ("claude", None, "permission: ok (default por padrão)"),
            ("node x.js", None, "permission: not checked (processo não é claude)"),
        )
        for args, settings, esperado in casos:
            with self.subTest(args=args, settings=settings):
                if self.settings.exists():
                    self.settings.unlink()
                self.assertEqual(self.ver(args, settings=settings), esperado)

    def test_ps_negado_nao_confere(self):
        self.assertEqual(self.ver("ps: operation not permitted", codigo=1),
                         "permission: not checked (ps: operation not permitted)")

    def test_sem_claude_pid(self):
        self.assertIsNone(self.ver("claude", pid=None))


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


class WorktreeTest(unittest.TestCase):
    PREPARO_OK = 'printf ok > "{WORKTREE}/.preparo"'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        self.origin = self.tmp / "origin.git"
        self.raiz = self.tmp / "raiz"
        self.run_dir = self.tmp / "run"
        for pasta in (self.repo, self.raiz, self.run_dir):
            pasta.mkdir()
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        (self.repo / "a.txt").write_text("a\n")
        git(self.repo, "add", "a.txt")
        git(self.repo, "commit", "-q", "-m", "inicial")
        git(self.repo, "remote", "add", "origin", str(self.origin))
        git(self.repo, "push", "-q", "origin", "main")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.wt = self.raiz / "proj-PROJ-1"
        self.insumos = self.raiz / f".fire-inputs-{RUN_ID}"
        (self.run_dir / "run.md").write_text(
            "# Fire PROJ-1\n- protocol: 1\n- host: claude-code\n- environment: macos:U:u\n- ticket: PROJ-1\n"
            f"- run: {RUN_ID}\n- repository: {self.repo}\n- remote: origin\n- base: main @ {self.base}\n"
            "- branch: -\n- worktree: -\n- proposed branch: feat/PROJ-1-x\n"
            f"- proposed worktree: {self.wt}\n- contract: contract-r1.md\n- phase: worktree\n- round: 00\n"
            "- agents: -\n- last validated commit: -\n- next action: -\n\n"
            f"## Notes\n- 2026-11-24T12:00:00Z roots: FIRE_WORKTREE_ROOT={self.raiz}\n\n## Decisions\n")
        (self.run_dir / "environment.md").write_text(
            f"# Environment\n- ticket: PROJ-1\n- run: {RUN_ID}\n- environment: macos:U:u\n"
            f"- repository: {self.repo}\n- branch: -\n- worktree: -\n- teardown: pending\n")
        self.preparo("-")

    def preparo(self, comando: str) -> None:
        (self.run_dir / "project.md").write_text(f"# Project\n- setup: {comando}\n")

    def trocar(self, arquivo: str, campo: str, valor: str) -> None:
        caminho = self.run_dir / arquivo
        caminho.write_text(re.sub(rf"(?m)^- {campo}: .*$", lambda _: f"- {campo}: {valor}", caminho.read_text()))

    def run_md(self) -> str:
        return (self.run_dir / "run.md").read_text()

    def ambiente_md(self) -> str:
        return (self.run_dir / "environment.md").read_text()

    def chamar(self) -> tuple[int, list[str], str]:
        saida, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
            codigo = step.main(["worktree", str(self.run_dir)])
        return codigo, saida.getvalue().splitlines(), erro.getvalue()

    def test_run_md_fora_de_utf8_sai_com_2_e_motivo(self):
        with (self.run_dir / "run.md").open("ab") as run:
            run.write(b"\n- note: caf\xe9\n")
        codigo, _, erro = self.chamar()
        self.assertEqual(codigo, 2)
        self.assertIn("reason:", erro)

    def registrar_worktree_existente(self, *, sem_propostos: bool) -> None:
        git(self.repo, "branch", "feat/PROJ-1-x", self.base)
        git(self.repo, "worktree", "add", str(self.wt), "feat/PROJ-1-x")
        for arquivo in ("run.md", "environment.md"):
            self.trocar(arquivo, "branch", "feat/PROJ-1-x")
            self.trocar(arquivo, "worktree", str(self.wt))
        if sem_propostos:
            texto = re.sub(r"(?m)^- (branch|worktree) proposta: .*\n", "", self.run_md())
            (self.run_dir / "run.md").write_text(texto)

    def test_cria_a_worktree_no_sha_da_base_e_grava_manifesto_e_insumos(self):
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 0, erro)
        self.assertEqual(linhas, ["branch: feat/PROJ-1-x", f"worktree: {self.wt}", f"inputs: {self.insumos}",
                                  "setup: -"])
        self.assertEqual(git(self.wt, "rev-parse", "HEAD"), self.base)
        self.assertIn(f"- worktree: {self.wt}", self.run_md())
        self.assertIn("- branch: feat/PROJ-1-x", self.run_md().split("\n## ", 1)[0])
        self.assertIn(f"- worktree: {self.wt}", self.ambiente_md())
        self.assertIn("- branch: feat/PROJ-1-x", self.ambiente_md())
        self.assertTrue(self.insumos.is_dir())

    def test_colisao_local_remota_e_de_caminho_sai_1_sem_criar(self):
        def local():
            git(self.repo, "branch", "feat/PROJ-1-x")

        def origem():
            git(self.repo, "push", "-q", "origin", "main:refs/heads/feat/PROJ-1-x")

        def caminho():
            self.wt.mkdir()

        casos = {"local": (local, "colisão: branch feat/PROJ-1-x (local)"),
                 "origin": (origem, "colisão: branch feat/PROJ-1-x (origin)"),
                 "caminho": (caminho, f"colisão: worktree {self.wt}")}
        for nome, (prepara, esperada) in casos.items():
            with self.subTest(caso=nome):
                prepara()
                codigo, linhas, erro = self.chamar()
                self.assertEqual(codigo, 1, erro)
                self.assertEqual(linhas, [esperada])
                self.assertIn("- worktree: -", self.run_md())  # run.md intacto
                self.assertNotIn("- worktree: /", self.run_md())
                self.assertFalse(self.insumos.exists())
                # desfaz o caso para o próximo
                if nome == "local":
                    git(self.repo, "branch", "-q", "-D", "feat/PROJ-1-x")
                elif nome == "origin":
                    git(self.repo, "push", "-q", "origin", ":refs/heads/feat/PROJ-1-x")
                else:
                    self.wt.rmdir()

    def test_remoto_inacessivel_nao_consulta_o_origin(self):
        git(self.repo, "remote", "set-url", "origin", str(self.tmp / "nao-existe.git"))
        self.trocar("run.md", "remote", "origin (inacessível)")
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 0, erro)
        self.assertTrue(self.wt.is_dir())

    def test_ls_remote_que_falha_com_remoto_origin_sai_2(self):
        git(self.repo, "remote", "set-url", "origin", str(self.tmp / "nao-existe.git"))
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 2)
        self.assertTrue(erro.startswith("reason: "), erro)
        self.assertFalse(self.wt.exists())

    def test_preparo_grava_nota_e_troca_worktree(self):
        self.preparo(self.PREPARO_OK)
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 0, erro)
        self.assertIn("setup: 0", linhas)
        self.assertTrue((self.wt / ".preparo").is_file())
        self.assertRegex(self.run_md(), r"(?m)^- \S+ setup: 0$")

    def test_preparo_que_falha_sai_1_com_a_primeira_linha_do_erro(self):
        self.preparo("echo quebrou >&2; exit 3")
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 1, erro)
        self.assertIn("setup: 3", linhas)
        self.assertIn("erro: quebrou", linhas)
        self.assertRegex(self.run_md(), r"(?m)^- \S+ setup: 3$")

    def test_retomada_nao_recria_e_so_refaz_preparo_que_nao_deu_0(self):
        self.preparo("exit 3")
        self.assertEqual(self.chamar()[0], 1)
        self.preparo("true")
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 0, erro)
        self.assertIn("setup: 0", linhas)
        self.assertEqual(git(self.repo, "worktree", "list", "--porcelain").count("worktree "), 2)
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 0, erro)
        self.assertIn("setup: 0", linhas)
        self.assertEqual(len(re.findall(r"(?m)^- \S+ setup: ", self.run_md())), 2)

    def test_retomada_com_manifesto_divergente_sai_1(self):
        self.assertEqual(self.chamar()[0], 0)
        self.trocar("environment.md", "branch", "feat/PROJ-1-outra")
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 1, erro)
        self.assertTrue(any(l.startswith("manifesto divergente: branch") for l in linhas), linhas)

    def test_sem_ambiente_md_sai_2(self):
        (self.run_dir / "environment.md").unlink()
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 2)
        self.assertTrue(erro.startswith("reason: "), erro)
        self.assertFalse(self.wt.exists())

    def test_ambiente_md_sem_branch_sai_2_antes_de_criar_a_worktree(self):
        caminho = self.run_dir / "environment.md"
        caminho.write_text(re.sub(r"(?m)^- branch: .*\n", "", caminho.read_text()))
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 2)
        self.assertTrue(erro.startswith("reason: "), erro)
        self.assertIn("environment.md", erro)
        self.assertFalse(self.wt.exists())
        self.assertEqual(git(self.repo, "branch", "--list", "feat/PROJ-1-x"), "")
        self.assertIn("- worktree: -", self.run_md())

    def test_preparo_com_saida_fora_de_utf8_nao_derruba_o_etapa(self):
        self.preparo(r"printf '\377\376 fim\n'; exit 0")
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 0, erro)
        self.assertIn("setup: 0", linhas)
        self.assertRegex(self.run_md(), r"(?m)^- \S+ setup: 0$")

    def test_estado_misto_sai_2_com_motivo(self):
        for nome, (branch, worktree) in {"branch": ("feat/PROJ-1-x", "-"), "worktree": ("-", str(self.wt))}.items():
            with self.subTest(preenchido=nome):
                self.trocar("run.md", "branch", branch)
                self.trocar("run.md", "worktree", worktree)
                codigo, linhas, erro = self.chamar()
                self.assertEqual(codigo, 2)
                self.assertTrue(erro.startswith("reason: "), erro)
                self.assertIn("estado misto", erro)
                self.assertFalse(self.wt.exists())  # nada criado

    def test_worktree_proposta_ja_na_branch_proposta_sai_2_sem_adotar(self):
        git(self.repo, "worktree", "add", "-b", "feat/PROJ-1-x", str(self.wt), self.base)
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 2)
        self.assertTrue(erro.startswith("reason: "), erro)
        self.assertIn("registre branch e worktree", erro)
        self.assertIn("- worktree: -", self.run_md())
        self.assertIn("- worktree: -", self.ambiente_md())  # nada adotado

    def test_retomada_sem_campos_propostos_cria_insumos_e_roda_o_preparo(self):
        self.registrar_worktree_existente(sem_propostos=True)
        self.preparo(self.PREPARO_OK)
        self.assertFalse(self.insumos.exists())
        codigo, linhas, erro = self.chamar()
        self.assertEqual(codigo, 0, erro)
        self.assertIn("setup: 0", linhas)
        self.assertTrue(self.insumos.is_dir())

    def test_auditoria_aceita_o_que_o_worktree_grava(self):
        def achados() -> list[str]:
            texto = self.run_md()
            return [a.id for a in audit._audit_execucao(
                texto, ff.fields(texto, ff.RUN_FIELDS), ff.fields(self.ambiente_md(), ff.ENVIRONMENT_BASE),
                projetos.do_run(self.run_dir))]

        self.preparo(self.PREPARO_OK)
        self.assertEqual(self.chamar()[0], 0)
        self.trocar("run.md", "phase", "build")
        self.assertEqual(achados(), [])
        with self.subTest(preparo="failure"):
            self.tearDown_worktree()
            self.preparo("exit 3")
            self.assertEqual(self.chamar()[0], 1)
            self.trocar("run.md", "phase", "build")
            self.assertEqual(achados(), ["M20"])

    def tearDown_worktree(self):
        """Volta o run_dir ao estado de worktree ainda não criada."""
        git(self.repo, "worktree", "remove", "--force", str(self.wt))
        git(self.repo, "branch", "-q", "-D", "feat/PROJ-1-x")
        for arquivo in ("run.md", "environment.md"):
            self.trocar(arquivo, "branch", "-")
            self.trocar(arquivo, "worktree", "-")
        self.trocar("run.md", "phase", "worktree")
        (self.run_dir / "run.md").write_text(re.sub(r"(?m)^- \S+ setup: .*\n", "", self.run_md()))


class EtapaBase(BuildBase):
    GATE = "printf 'Executed 3 tests\\n'"
    EVIDENCIA = "evidence/r01-gate-orchestrator.txt"

    def setUp(self):
        super().setUp()
        self.projeto(self.GATE)
        self.erro = ""

    def projeto(self, gate: str, plataforma: str | None = None) -> None:
        arquivo = self.run_dir / "project.md"
        linhas = [linha for linha in arquivo.read_text().splitlines()
                  if not linha.startswith(("- gate:", "- platform:"))]
        extra = [f"- platform: {plataforma}"] if plataforma else []
        arquivo.write_text("\n".join([*linhas, *extra, f"- gate: {gate}"]) + "\n")

    def etapa(self, sub: str, *extra: str) -> tuple[int, list[str]]:
        saida, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
            codigo = step.main([sub, str(self.run_dir), *extra])
        self.erro = erro.getvalue()
        return codigo, saida.getvalue().splitlines()

    def sem_rodada_main(self):
        return mock.patch.object(rounds, "main", side_effect=AssertionError("rodada.main de novo"))

    @property
    def run_md(self) -> str:
        return (self.run_dir / "run.md").read_text()

    def notas(self, prefixo: str) -> int:
        return len(re.findall(rf"(?m)^- \S+ {re.escape(prefixo)}: ", self.run_md))

    @property
    def evidencia(self) -> Path:
        return self.run_dir / self.EVIDENCIA

    def aceitar(self) -> str:
        """Entrega aceita pelo `build`; devolve o commit (o `HEAD`)."""
        head = self.entrega()
        self.assertEqual(self.etapa("build")[0], 0, self.erro)
        return head

    def campo(self, nome: str) -> str:
        return re.search(rf"(?m)^- {nome}: (.*)$", self.run_md)[1]

    def em_revisao(self, gate: str | None = None, plataforma: str | None = None) -> str:
        """Entrega aceita, validada pelo QA e em `phase: review`; devolve o commit validado (o `HEAD`)."""
        head = self.aceitar()
        if gate:
            self.projeto(gate, plataforma)
        arquivo = self.run_dir / "run.md"
        arquivo.write_text(re.sub(r"(?m)^- phase: .*$", f"- phase: review\n- last validated commit: {head}",
                                  self.run_md))
        return head


class BuildEtapaTest(EtapaBase):
    def test_build_aceito_nao_roda_o_gate(self):
        self.entrega()
        codigo, linhas = self.etapa("build")
        self.assertEqual((codigo, linhas), (0, ["ok", NAO_CONFERIDO]), self.erro)
        self.assertRegex(self.run_md, r"(?m)^- \S+ build r01: rounds\.py 0$")
        self.assertNotIn("gate r01:", self.run_md)
        self.assertFalse(self.evidencia.exists())

    def test_run_md_fora_de_utf8_sai_com_2_e_motivo(self):
        self.entrega()
        with (self.run_dir / "run.md").open("ab") as run:
            run.write(b"\n- note: caf\xe9\n")
        codigo, _ = self.etapa("build")
        self.assertEqual(codigo, 2)
        self.assertIn("reason:", self.erro)

    def test_rodada_build_recusado_nao_roda_o_gate(self):
        self.entrega(commit="0" * 40)
        codigo, _ = self.etapa("build")
        self.assertEqual(codigo, 1)
        self.assertFalse(self.evidencia.exists())
        self.assertNotIn("build r01:", self.run_md)
        self.assertNotIn("gate r01:", self.run_md)

    def test_repetido_no_mesmo_head_nao_roda_o_rodada_build(self):
        self.aceitar()
        with self.sem_rodada_main():
            codigo, linhas = self.etapa("build")
        self.assertEqual((codigo, linhas), (0, ["build r01: rounds.py 0 (já registrado)"]))
        self.assertEqual(self.notas("build r01"), 1)

    def test_head_diferente_do_commit_aceito_sai_2(self):
        self.aceitar()
        self.commitar({"Sources/A.swift": "let a = 3\n"})
        with self.sem_rodada_main():
            codigo, linhas = self.etapa("build")
        self.assertEqual(codigo, 2)  # nunca 1, que a etapa 4 leva ao retry
        self.assertTrue(self.erro.startswith("reason: HEAD "), self.erro)
        self.assertIn("diferente do commit", self.erro)
        self.assertEqual(linhas, ["build r01: rounds.py 0 (já registrado)"])

    def test_reask_repete_o_relatorio_aceito_do_retry(self):
        head = self.entrega(commit="0" * 40)
        self.assertEqual(self.etapa("build")[0], 1)  # o rounds.py build recusa: sem nota
        self.relatorio(head, nome="round-01-build-retry.md")
        codigo, linhas = self.etapa("build", "--report", "round-01-build-retry.md")
        self.assertEqual(codigo, 0, self.erro)
        self.assertEqual(linhas[0], "ok")
        with self.sem_rodada_main():
            codigo, linhas = self.etapa("build", "--report", "round-01-build-retry.md")
            self.assertEqual(codigo, 0, self.erro)
            codigo, _ = self.etapa("build")  # lê o round-01-build.md recusado: commit diferente do HEAD
        self.assertEqual(codigo, 2)
        self.assertTrue(self.erro.startswith("reason: HEAD "), self.erro)

    def test_relatorio_e_repassado_ao_rodada_build_e_o_codigo_volta_sem_nota(self):
        for extra, esperado in (((), ["build", str(self.run_dir)]),
                                (("--report", "round-01-build-retry.md"),
                                 ["build", str(self.run_dir), "--report", "round-01-build-retry.md"])):
            with self.subTest(extra=extra), mock.patch.object(rounds, "main", return_value=2) as principal:
                codigo, _ = self.etapa("build", *extra)
                self.assertEqual(codigo, 2)
                principal.assert_called_once_with(esperado)
                self.assertEqual(self.notas("build r01"), 0)

    def test_relatorio_com_outro_nome_sai_2(self):
        self.aceitar()
        with self.sem_rodada_main():
            codigo, _ = self.etapa("build", "--report", "outro.md")
        self.assertEqual(codigo, 2)
        self.assertTrue(self.erro.startswith("reason: "), self.erro)
        self.assertIn("round-01-build.md", self.erro)

    def test_retomada_sem_o_relatorio_aceito_sai_2(self):
        self.aceitar()
        (self.run_dir / "round-01-build.md").unlink()
        with self.sem_rodada_main():
            codigo, _ = self.etapa("build")
        self.assertEqual(codigo, 2)
        self.assertTrue(self.erro.startswith("reason: "), self.erro)
        self.assertIn("round-01-build.md", self.erro)

    def test_projeto_invalido_sai_2_com_motivo(self):
        self.entrega()
        (self.run_dir / "project.md").write_text("isto não é um campo\n")
        codigo, linhas = self.etapa("build")
        self.assertEqual((codigo, linhas), (2, []))
        self.assertTrue(self.erro.startswith("reason: project.md inválido"), self.erro)


class GateEtapaTest(EtapaBase):
    def test_gate_grava_nota_e_evidencia(self):
        head = self.em_revisao()
        codigo, linhas = self.etapa("gate")
        self.assertEqual((codigo, linhas), (0, ["gate r01: 0", f"evidence: {self.evidencia}"]), self.erro)
        log = self.evidencia.read_text().splitlines()
        self.assertEqual(log[:3], [f"commit: {head}", "$ printf 'Executed 3 tests\\n'", "Executed 3 tests"])
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 0$")
        self.assertEqual(rounds.problemas_gate(rounds.Execucao(self.run_dir, "gate"), head), [])

    def recusado(self, motivo: str, *extra: str) -> None:
        notas = self.notas("gate r01")
        codigo, linhas = self.etapa("gate", *extra)
        self.assertEqual((codigo, linhas), (2, []))
        self.assertTrue(self.erro.startswith(f"reason: {motivo}"), self.erro)
        self.assertEqual(self.notas("gate r01"), notas)  # o comando não rodou

    def test_gate_fora_da_revisao_sai_2(self):
        self.em_revisao()
        (self.run_dir / "run.md").write_text(self.run_md.replace("- phase: review", "- phase: qa"))
        self.recusado("gate só roda em phase: review")
        self.assertFalse(self.evidencia.exists())

    def test_gate_exige_head_igual_ao_ultimo_commit_validado(self):
        self.em_revisao()
        self.commitar({"Sources/A.swift": "let a = 3\n"})
        self.recusado("HEAD ")

    def test_gate_sem_ultimo_commit_validado_sai_2(self):
        self.em_revisao()
        (self.run_dir / "run.md").write_text(re.sub(r"(?m)^- last validated commit: .*\n", "", self.run_md))
        self.recusado("run.md sem last validated commit")

    def test_gate_com_worktree_suja_sai_2_antes_de_rodar(self):
        self.em_revisao()
        (self.wt / "sujeira").write_text("x")
        self.recusado("worktree suja antes do gate: ")

    def test_gate_repetido_no_mesmo_head_nao_roda_de_novo(self):
        self.em_revisao()
        self.assertEqual(self.etapa("gate")[0], 0, self.erro)
        codigo, linhas = self.etapa("gate")
        self.assertEqual((codigo, linhas), (0, ["gate r01: 0 (já registrado)", f"evidence: {self.evidencia}"]))
        self.assertEqual(self.notas("gate r01"), 1)

    def test_gate_repetir_roda_de_novo_no_mesmo_head(self):
        marca = self.run_dir / "instavel"
        self.em_revisao(f"test -e {marca} || {{ touch {marca}; exit 4; }}")
        self.assertIn("gate r01: 4", self.etapa("gate")[1])
        self.assertIn("gate r01: 4 (já registrado)", self.etapa("gate")[1])
        self.assertIn("gate r01: 0", self.etapa("gate", "--rerun")[1])
        self.assertEqual(re.findall(r"(?m)^- \S+ gate r01: (\d)$", self.run_md), ["4", "0"])

    def test_gate_sem_vaga_na_fila_sai_2_sem_nota_nem_evidencia(self):
        self.em_revisao()
        with self.no_perfil("command_wrapper", self.fila_cheia()):
            self.recusado("gate não rodou: sem vaga no envoltório")
        self.assertEqual([p.name for p in self.evidencia.parent.iterdir() if "gate" in p.name], [])
        self.assertIn("gate r01: 0", self.etapa("gate")[1])

    def test_gate_que_sai_com_75_por_conta_propria_e_registrado(self):
        self.em_revisao("exit 75")
        self.assertIn("gate r01: 75", self.etapa("gate")[1])

    def corrigir(self) -> str:
        return self.commitar({"Sources/A.swift": "let a = 3\n"})

    def test_correcao_verde_atualiza_o_commit_validado(self):
        validado = self.em_revisao("grep -q 'a = 3' Sources/A.swift")
        self.assertIn("gate r01: 1", self.etapa("gate")[1])
        novo = self.corrigir()
        codigo, linhas = self.etapa("gate", "--fix")
        self.assertEqual(codigo, 0, self.erro)
        self.assertEqual(linhas[0], "gate r01: 0")
        self.assertEqual(linhas[-1], f"quick fix r01: {validado}..{novo}")
        self.assertRegex(self.run_md, rf"(?m)^- \S+ quick fix r01: {validado}\.\.{novo}$")
        self.assertEqual(self.campo("last validated commit"), novo)

    def test_correcao_vermelha_nao_atualiza_o_commit_validado(self):
        validado = self.em_revisao("exit 4")
        self.corrigir()
        codigo, linhas = self.etapa("gate", "--fix")
        self.assertEqual(codigo, 0, self.erro)
        self.assertIn("gate r01: 4", linhas)
        self.assertNotIn("correção rápida", self.run_md)
        self.assertEqual(self.campo("last validated commit"), validado)

    def test_correcao_exige_commit_novo_descendente_do_validado(self):
        self.em_revisao()
        self.recusado("correção sem commit novo", "--fix")
        self.git(self.wt, "commit", "-q", "--amend", "-m", "reescrito")
        self.recusado("HEAD ", "--fix")

    def test_correcao_retomada_completa_o_campo_sem_rodar_o_gate(self):
        self.em_revisao()
        novo = self.corrigir()
        with mock.patch.object(step, "gravar_campos", side_effect=OSError("queda")):
            self.assertEqual(self.etapa("gate", "--fix")[0], 2)
        codigo, linhas = self.etapa("gate", "--fix")
        self.assertEqual(codigo, 0, self.erro)
        self.assertIn("gate r01: 0 (já registrado)", linhas)
        self.assertEqual((self.notas("gate r01"), self.notas("quick fix r01")), (1, 1))
        self.assertEqual(self.campo("last validated commit"), novo)

    def test_ciclo_gate_vermelho_correcao_rapida_revisao_e_envio(self):
        """Os scripts reais, do gate vermelho ao handoff, sem rodada nem QA a mais."""
        import assemble
        validado = self.em_revisao("grep -q 'a = 3' Sources/A.swift")
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: review\n- host: claude-code\n"
                                           "- next action: await Reviewer review-01 (full)\n"))
        self.assertIn("gate r01: 1", self.etapa("gate")[1])
        with self.assertRaisesRegex(assemble.Falta, "sem código 0"):
            assemble.montar(self.run_dir, "Reviewer")
        self.assertEqual(assemble.montar(self.run_dir, "Developer", "gate").name, "developer-r01-gate-1.md")
        novo = self.corrigir()
        (self.insumos / "gate-r01-fix-1.md").write_text(f"- commit: {novo}\n- cause: lint\n")
        self.assertEqual(self.etapa("gate", "--fix")[0], 0, self.erro)
        revisor = assemble.montar(self.run_dir, "Reviewer").read_text()
        self.assertIn(f"commit: {novo}\n", revisor)
        self.assertIn(f"`{validado}..{novo}`", revisor)
        causa = self.run_dir / "gate-r01-fix-1.md"  # sobrevive ao teardown de `<insumos>`
        self.assertIn("cause: lint", causa.read_text())
        self.assertIn(f"`{causa}`", revisor)
        self.assertEqual(self.rodar("submit")[0], 1)
        (self.run_dir / "review-01.md").write_text(f"# Review 01\n- commit: {novo}\n- verdict: APPROVE\n")
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))
        self.assertEqual((self.campo("round"), self.notas("build r01")), ("01", 1))

    def test_duas_correcoes_vermelhas_nao_chegam_ao_revisor_nem_ao_envio(self):
        import assemble
        validado = self.em_revisao("false")
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: review\n- host: claude-code\n"
                                           "- next action: await Reviewer review-01 (full)\n"))
        self.etapa("gate")
        for k in (1, 2):
            self.assertEqual(assemble.montar(self.run_dir, "Developer", "gate").name, f"developer-r01-gate-{k}.md")
            commit = self.commitar({"Sources/A.swift": f"let a = {k + 2}\n"})
            (self.insumos / f"gate-r01-fix-{k}.md").write_text(f"- commit: {commit}\n- cause: tentativa {k}\n")
            self.assertEqual(self.etapa("gate", "--fix")[1][0], "gate r01: 1", self.erro)
            self.assertIn(f"tentativa {k}", (self.run_dir / f"gate-r01-fix-{k}.md").read_text())
        with self.assertRaisesRegex(assemble.Falta, "duas correções rápidas já feitas"):
            assemble.montar(self.run_dir, "Developer", "gate")
        with self.assertRaisesRegex(assemble.Falta, "sem código 0"):
            assemble.montar(self.run_dir, "Reviewer")
        self.assertEqual(self.rodar("submit")[0], 1)
        self.assertEqual((self.campo("last validated commit"), self.notas("quick fix r01")), (validado, 0))

    def test_pass_sem_revisao_conclui_sem_liberar_o_envio(self):
        self.em_revisao()
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: completed\n"))
        codigo, linhas = self.rodar("submit")
        self.assertEqual(codigo, 1)
        self.assertIn("nenhum review-NN.md: o envio exige revisão", linhas)
        self.assertEqual((self.notas("gate r01"), self.evidencia.exists()), (0, False))

    def test_nota_gate_canonico_efetivo_vence_o_perfil(self):
        self.em_revisao()
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-24T12:00:00Z effective gate: printf x\n")
        self.assertEqual(self.etapa("gate")[0], 0, self.erro)
        self.assertEqual(self.evidencia.read_text().splitlines()[1:3], ["$ printf x", "x"])

    def test_placeholder_da_plataforma_vira_fire_run_id(self):
        head = self.em_revisao("echo name={SIMULATOR}", plataforma="ios-simulator")
        self.assertEqual(self.etapa("gate")[0], 0, self.erro)
        self.assertEqual(self.evidencia.read_text().splitlines()[1], f"$ echo name=fire-{RUN_ID_BUILD}")
        self.assertEqual(rounds.problemas_gate(rounds.Execucao(self.run_dir, "gate"), head), [])

    def test_evidencia_de_outro_sha_roda_o_gate_de_novo(self):
        head = self.em_revisao()
        self.assertEqual(self.etapa("gate")[0], 0, self.erro)
        linhas_log = self.evidencia.read_text().splitlines(keepends=True)
        self.evidencia.write_text("".join([f"commit: {'0' * 40}\n", *linhas_log[1:]]))
        self.assertEqual(self.etapa("gate")[1][0], "gate r01: 0")
        self.assertEqual(self.evidencia.read_text().splitlines()[0], f"commit: {head}")
        self.assertEqual(self.notas("gate r01"), 2)

    def test_evidencia_anterior_fica_intacta_enquanto_o_gate_roda(self):
        head = self.em_revisao(f"head -n 1 {self.evidencia} 2>/dev/null || true")
        self.assertEqual(self.etapa("gate")[0], 0, self.erro)
        novo = self.corrigir()
        self.assertEqual(self.etapa("gate", "--fix")[0], 0, self.erro)
        log = self.evidencia.read_text().splitlines()
        self.assertEqual((log[0], log[2]), (f"commit: {novo}", f"commit: {head}"))
        self.assertEqual(list(self.evidencia.parent.glob("*.tmp")), [])

    def test_toda_plataforma_com_placeholder_define_o_valor_dele(self):
        for arquivo in sorted((FIRE / "plataformas").glob("*.md")):
            if arquivo.name == "README.md":
                continue
            marca = project.carregar(arquivo).get("placeholder", "-")
            if marca != "-":
                with self.subTest(arquivo.name):
                    self.assertIn(f"`{marca}` vale `fire-<RUN_ID>`", arquivo.read_text(encoding="utf-8"))

    def test_nota_do_gate_e_gravada_antes_de_trocar_a_evidencia(self):
        visto = []
        real = step.record.anotar

        def anotar(run_dir, texto, **kw):
            if texto.startswith("gate r"):
                visto.append(self.evidencia.exists())
            return real(run_dir, texto, **kw)

        self.em_revisao()
        with mock.patch.object(step.record, "anotar", side_effect=anotar):
            self.assertEqual(self.etapa("gate")[0], 0, self.erro)
        self.assertEqual(visto, [False])
        self.assertTrue(self.evidencia.is_file())

    def test_gate_com_codigo_diferente_de_0_sai_0_e_registra(self):
        self.em_revisao("sh -c 'echo falhou; exit 4'")
        codigo, linhas = self.etapa("gate")
        self.assertEqual(codigo, 0, self.erro)
        self.assertIn("gate r01: 4", linhas)
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 4$")
        self.assertIn("falhou", self.evidencia.read_text())

    def test_gate_que_suja_a_worktree_sai_2_com_a_nota_gravada(self):
        self.em_revisao("touch sujeira")
        codigo, linhas = self.etapa("gate")
        self.assertEqual(codigo, 2)
        self.assertTrue(self.erro.startswith("reason: worktree alterada pelo gate: status: "), self.erro)
        self.assertIn("sujeira", self.erro)
        self.assertNotIn("gate r01: 0", linhas)
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 0$")

    def com_derived_data(self) -> Path:
        raiz = Path(tempfile.mkdtemp())
        workspace = f"{self.wt}/x.xcodeproj"
        (self.run_dir / "environment.md").write_text(
            f"- worktree: {self.wt}\n- deriveddata: WorkspacePath={workspace}\n- teardown: pending\n")
        teste = _derived(raiz, "dono", workspace) / "Logs" / "Test"
        xcrun = _xcrun_falso(raiz, 'printf \'{"result":"Passed"}\'')
        for alvo, valor in (("DERIVED_DATA", raiz), ("XCRUN", xcrun)):
            patch = mock.patch.object(artifacts, alvo, valor)
            patch.start()
            self.addCleanup(patch.stop)
        return teste

    def test_copia_o_xcresult_do_gate(self):
        teste = self.com_derived_data()
        self.em_revisao(f"mkdir {teste}/novo.xcresult")
        codigo, linhas = self.etapa("gate")
        self.assertEqual(codigo, 0, self.erro)
        copiado = self.run_dir / "evidence" / "r01-gate-xcresult-1.json"
        self.assertIn(f"artifacts: {copiado.absolute()}", linhas)
        self.assertEqual(copiado.read_text(), '{"result":"Passed"}')
        self.assertLess(linhas.index(f"artifacts: {copiado.absolute()}"), linhas.index("gate r01: 0"))

    def test_gate_que_suja_ainda_copia_os_artefatos(self):
        teste = self.com_derived_data()
        self.em_revisao(f"mkdir {teste}/novo.xcresult && touch sujeira")
        self.assertEqual(self.etapa("gate")[0], 2)
        self.assertTrue((self.run_dir / "evidence" / "r01-gate-xcresult-1.json").is_file())

    def test_xcrun_que_falha_nao_muda_a_saida(self):
        teste = self.com_derived_data()
        self.em_revisao(f"mkdir {teste}/novo.xcresult")
        with mock.patch.object(artifacts, "XCRUN", _xcrun_falso(Path(tempfile.mkdtemp()), "exit 1")):
            codigo, linhas = self.etapa("gate")
        self.assertEqual(codigo, 0, self.erro)
        self.assertTrue(any(l.startswith("artifacts: falhou: ") for l in linhas), linhas)

    def test_gate_apaga_o_artefato_de_um_gate_anterior(self):
        self.com_derived_data()
        antigo = self.run_dir / "evidence" / "r01-gate-xcresult-9.json"
        antigo.parent.mkdir(parents=True, exist_ok=True)
        antigo.write_text("velho")
        self.em_revisao()
        codigo, linhas = self.etapa("gate")
        self.assertEqual(codigo, 0, self.erro)
        self.assertFalse(antigo.exists())
        self.assertIn("artifacts: none", linhas)

    def test_gate_que_move_o_head_sai_2_com_a_nota_gravada(self):
        head = self.em_revisao("git -c user.name=t -c user.email=t@t -c commit.gpgsign=false commit -q --allow-empty -m gate")
        codigo, _ = self.etapa("gate")
        self.assertEqual(codigo, 2)
        self.assertTrue(self.erro.startswith(f"reason: worktree alterada pelo gate: {head}→"), self.erro)
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 0$")

    def test_segunda_chamada_com_worktree_suja_sai_2(self):
        self.em_revisao("touch sujeira")
        self.assertEqual(self.etapa("gate")[0], 2)
        self.erro = ""
        codigo, linhas = self.etapa("gate")
        self.assertEqual(codigo, 2)
        self.assertTrue(self.erro.startswith("reason: worktree suja antes do gate: "), self.erro)
        self.assertIn("sujeira", self.erro)
        self.assertNotIn("gate r01: 0 (já registrado)", linhas)


def _xcrun_falso(pasta: Path, corpo: str) -> str:
    script = pasta / "xcrun"
    script.write_text(f"#!/bin/sh\n{corpo}\n")
    script.chmod(0o755)
    return str(script)


def _derived(raiz: Path, nome: str, workspace: str, *, binario: bool = True) -> Path:
    import plistlib
    pasta = raiz / nome
    (pasta / "Logs" / "Test").mkdir(parents=True)
    with (pasta / "info.plist").open("wb") as saida:
        plistlib.dump({"WorkspacePath": workspace}, saida, fmt=plistlib.FMT_BINARY if binario else plistlib.FMT_XML)
    return pasta


class ArtefatosTest(unittest.TestCase):
    INICIO = 1_000_000.0

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.run_dir, self.raiz = self.tmp / "run", self.tmp / "DerivedData"
        self.evidencia = self.run_dir / "evidence"
        self.evidencia.mkdir(parents=True)
        self.workspace = str(self.tmp / "wt" / "x.xcodeproj")
        (self.run_dir / "environment.md").write_text(
            f"- worktree: {self.tmp / 'wt'}\n- deriveddata: WorkspacePath={self.workspace}\n- teardown: pending\n")
        self.xcrun = _xcrun_falso(self.tmp, 'printf \'{"result":"Passed","path":"%s"}\' "$6"')
        self.patches = [mock.patch.object(artifacts, "DERIVED_DATA", self.raiz),
                        mock.patch.object(artifacts, "XCRUN", self.xcrun)]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def xcresult(self, pasta: Path, nome: str, mtime: float) -> Path:
        caminho = pasta / "Logs" / "Test" / nome
        caminho.mkdir()
        os.utime(caminho, (mtime, mtime))
        return caminho

    def copiar(self):
        return artifacts.copiar(self.run_dir, self.evidencia, "01", self.INICIO)

    def test_copia_so_o_xcresult_novo_da_worktree(self):
        dono = _derived(self.raiz, "dono", self.workspace)
        self.xcresult(dono, "a.xcresult", self.INICIO - 10)
        novo = self.xcresult(dono, "b.xcresult", self.INICIO + 10)
        outro = _derived(self.raiz, "outro", self.workspace.replace("/wt/", "/wt-2/"))
        self.xcresult(outro, "c.xcresult", self.INICIO + 20)
        destino = self.evidencia / "r01-gate-xcresult-1.json"
        self.assertEqual(self.copiar(), f"artifacts: {destino}")
        self.assertEqual(destino.read_text(), f'{{"result":"Passed","path":"{novo}"}}')
        self.assertEqual(sorted(p.name for p in self.evidencia.iterdir()), ["r01-gate-xcresult-1.json"])

    def test_varios_xcresult_em_ordem_de_data(self):
        dono = _derived(self.raiz, "dono", self.workspace)
        segundo = self.xcresult(dono, "a.xcresult", self.INICIO + 20)
        primeiro = self.xcresult(dono, "b.xcresult", self.INICIO + 10)
        self.copiar()
        self.assertIn(str(primeiro), (self.evidencia / "r01-gate-xcresult-1.json").read_text())
        self.assertIn(str(segundo), (self.evidencia / "r01-gate-xcresult-2.json").read_text())

    def test_sem_derived_data_imprime_nenhum(self):
        self.assertEqual(self.copiar(), "artifacts: none")

    def test_sem_xcresult_novo_imprime_nenhum(self):
        self.xcresult(_derived(self.raiz, "dono", self.workspace), "a.xcresult", self.INICIO - 1)
        self.assertEqual(self.copiar(), "artifacts: none")

    def test_info_plist_ilegivel_e_ignorado(self):
        (self.raiz / "lixo").mkdir(parents=True)
        (self.raiz / "lixo" / "info.plist").write_bytes(b"\x00nao e plist")
        dono = _derived(self.raiz, "dono", self.workspace, binario=False)
        self.xcresult(dono, "b.xcresult", self.INICIO + 1)
        self.assertEqual(self.copiar(), f"artifacts: {self.evidencia / 'r01-gate-xcresult-1.json'}")

    def test_plist_xml_truncado_ou_sem_dicionario_e_ignorado(self):
        import plistlib
        (self.raiz / "truncated").mkdir(parents=True)
        (self.raiz / "truncated" / "info.plist").write_bytes(b'<?xml version="1.0"?>\n<plist><dict><key>Work')
        (self.raiz / "list").mkdir()
        with (self.raiz / "list" / "info.plist").open("wb") as saida:
            plistlib.dump(["x"], saida)
        self.xcresult(_derived(self.raiz, "dono", self.workspace, binario=False), "b.xcresult", self.INICIO + 1)
        self.assertEqual(self.copiar(), f"artifacts: {self.evidencia / 'r01-gate-xcresult-1.json'}")

    def test_xcrun_com_saida_fora_de_utf8_avisa(self):
        self.xcresult(_derived(self.raiz, "dono", self.workspace), "b.xcresult", self.INICIO + 1)
        with mock.patch.object(artifacts, "XCRUN", _xcrun_falso(self.tmp, "printf '\\377\\376'")):
            self.assertTrue(self.copiar().startswith("artifacts: falhou: "))
        self.assertEqual(list(self.evidencia.iterdir()), [])

    def test_xcrun_que_falha_avisa_sem_deixar_json(self):
        self.xcresult(_derived(self.raiz, "dono", self.workspace), "b.xcresult", self.INICIO + 1)
        for xcrun in (_xcrun_falso(self.tmp, "echo quebrou >&2; exit 1"), str(self.tmp / "nao-existe")):
            with self.subTest(xcrun=xcrun), mock.patch.object(artifacts, "XCRUN", xcrun):
                self.assertTrue(self.copiar().startswith("artifacts: falhou: "))
                self.assertEqual(list(self.evidencia.iterdir()), [])

    def test_falhou_numa_linha_so(self):
        self.xcresult(_derived(self.raiz, "dono", self.workspace), "b.xcresult", self.INICIO + 1)
        with mock.patch.object(artifacts, "XCRUN", _xcrun_falso(self.tmp, "printf 'Error: x\\nUsage: y\\n' >&2; exit 64")):
            linha = self.copiar()
        self.assertTrue(linha.startswith("artifacts: falhou: "), linha)
        self.assertNotIn("\n", linha)
        self.assertIn("Usage: y", linha)

    def test_deriveddata_com_crases_ou_barra_final(self):
        self.xcresult(_derived(self.raiz, "dono", self.workspace), "b.xcresult", self.INICIO + 1)
        for valor in (f"`WorkspacePath={self.workspace}/`", f"WorkspacePath={self.workspace}/"):
            with self.subTest(valor=valor):
                (self.run_dir / "environment.md").write_text(f"- deriveddata: {valor}\n- teardown: pending\n")
                self.assertEqual(self.copiar(), f"artifacts: {self.evidencia / 'r01-gate-xcresult-1.json'}")

    def test_sem_deriveddata_no_ambiente_devolve_none(self):
        (self.run_dir / "environment.md").write_text(f"- worktree: {self.tmp / 'wt'}\n- teardown: pending\n")
        self.assertIsNone(self.copiar())
        (self.run_dir / "environment.md").unlink()
        self.assertIsNone(self.copiar())

    def test_limpar_preserva_o_log(self):
        for nome in ("r01-gate-orchestrator.txt", "r01-gate-orchestrator.txt.tmp", "r01-gate-xcresult-1.json",
                     "r02-gate-xcresult-1.json"):
            (self.evidencia / nome).write_text("x")
        artifacts.limpar(self.evidencia, "01")
        self.assertEqual(sorted(p.name for p in self.evidencia.iterdir()),
                         ["r01-gate-orchestrator.txt", "r01-gate-orchestrator.txt.tmp", "r02-gate-xcresult-1.json"])


class GravarCamposTest(unittest.TestCase):
    def test_gravar_campos_usa_o_lock_do_registro_e_temporario_proprio(self):
        import fcntl
        run_dir = Path(tempfile.mkdtemp())
        run = run_dir / "run.md"
        run.write_text("- phase: a\n- next action: b\n\n## Notes\n- x\n")
        (run_dir / "run.md.tmp").write_text("NÃO TOCAR")
        travas = []
        real = fcntl.flock
        def espiar(arquivo, modo):
            travas.append(Path(arquivo.name).name)
            return real(arquivo, modo)
        with mock.patch("fcntl.flock", side_effect=espiar):
            step.gravar_campos(run, {"phase": "c"})
        self.assertIn(".record.lock", travas)
        self.assertIn("- phase: c\n", run.read_text())
        self.assertEqual((run_dir / "run.md.tmp").read_text(), "NÃO TOCAR")


if __name__ == "__main__":
    unittest.main()
