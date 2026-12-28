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
from harness import audit, fire_format as ff, projects  # noqa: E402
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
        self.other = self.tmp / "outro"
        for folder in (self.repo, self.other):
            folder.mkdir()
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
        self.profiles = self.tmp / "perfis"
        self.profiles.mkdir()
        text = re.sub(r"^- repository:.*$", f"- repository: {self.repo}", PERFIL.read_text(), flags=re.M)
        (self.profiles / "demo-uikit.md").write_text(text)

    def abrir(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(ETAPA), "open", *args], env=env or self.env,
                              capture_output=True, text=True)

    def test_abrir_imprime_identidade_perfil_e_raizes(self):
        result = self.abrir("--cwd", str(self.repo), "--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 0, result.stderr)
        machine = f"macos:{UUID}" if sys.platform == "darwin" else f"linux:{step.MACHINE_ID.read_text().strip()}"
        self.assertEqual(result.stdout.splitlines()[:3], [
            f"identity: {machine}:qa-user",
            f"profile: {self.profiles / 'demo-uikit.md'}",
            f"roots: FIRE_OUT={Path(self.env['HOME']).resolve() / '.fire-out'} "
            f"FIRE_WORKTREE_ROOT={Path(self.env['HOME']).resolve() / '.fire-worktrees'}"])

    def test_plugin_sem_manifesto_sai_com_hifen(self):
        with mock.patch.object(step, "MANIFEST", self.tmp / "ausente.json"):
            self.assertEqual(step.plugin(), "plugin: -")

    def test_abrir_imprime_a_ficha(self):
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin", "https://exemplo/r.git"], check=True)
        env = {**self.env, "FIRE_OUT": "~/saida", "FIRE_WORKTREE_ROOT": ""}
        result = self.abrir("--cwd", str(self.repo), "--profiles", str(self.profiles), env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        home = Path(self.env["HOME"]).resolve()
        ficha, _, body = result.stdout.partition("--- profile ---\n")
        self.assertEqual(ficha.splitlines()[2:], [
            f"roots: FIRE_OUT={home / 'saida'} FIRE_WORKTREE_ROOT={home / '.fire-worktrees'}",
            PLUGIN,
            f"repository: {self.repo}",
            "trust: waived (profile outside the repository)",
            "origin: https://exemplo/r.git"])
        (self.tmp / "copia.md").write_text(body)
        self.assertEqual(project.load(self.tmp / "copia.md"), project.load_profile(self.profiles / "demo-uikit.md"))

    def test_abrir_sem_origin(self):
        result = self.abrir("--cwd", str(self.repo), "--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("origin: -", result.stdout.splitlines())


    def test_abrir_com_claude_pid_imprime_permissao(self):
        ps = self.tmp / "ps"
        ps.write_text("#!/bin/sh\necho 'claude --permission-mode acceptEdits'\n")
        ps.chmod(0o755)
        output = io.StringIO()
        with mock.patch.object(step, "PS", str(ps)), mock.patch.object(step, "identity", lambda: "macos:x:y"), \
                mock.patch.dict("os.environ", {"CLAUDE_PID": "123"}), contextlib.redirect_stdout(output):
            self.assertEqual(step._cli_open(self.repo, None, self.profiles), 0)
        self.assertIn("permission: ok (acceptEdits from arguments)", output.getvalue().splitlines())
        self.assertLess(output.getvalue().index("permission:"), output.getvalue().index("--- profile ---"))

    def test_abrir_mostra_os_comandos_do_perfil_do_repositorio_ate_a_aprovacao(self):
        file = self.repo / ".fire" / "project.md"
        file.parent.mkdir()
        file.write_text("# Project x\n- profile: fire-project/1\n- name: x\n- base: main\n- test: t <a>\n"
                           "- gate: make tudo\n- test_pattern: t\n- test_paths: t/*\n")
        env = {**self.env, "FIRE_CONFIG": str(self.tmp / "config")}
        lines = self.abrir("--cwd", str(self.repo), env=env).stdout.splitlines()
        pending = next(l for l in lines if l.startswith("trust: pending "))
        self.assertEqual([l for l in lines if l.startswith("command: ")],
                         ["command: test: t <a>", "command: gate: make tudo"])
        subprocess.run([sys.executable, str(ETAPA.parent / "project.py"), "approve", str(file), "--hash",
                        pending.split()[-1]], env=env, check=True, capture_output=True)
        self.assertIn("trust: approved", self.abrir("--cwd", str(self.repo), env=env).stdout.splitlines())

    def test_identidade_no_linux_vem_do_machine_id(self):
        file = self.tmp / "machine-id"
        file.write_text("0123456789abcdef0123456789abcdef\n")
        with mock.patch.object(step, "_output", lambda *c: "ana\n"):
            self.assertEqual(step.identity("linux", file), "linux:0123456789abcdef0123456789abcdef:ana")
            for ruim in ("uninitialized\n", ""):
                file.write_text(ruim)
                with self.assertRaises(step.Unavailable):
                    step.identity("linux", file)
            for system, path in (("linux", self.tmp / "sem"), ("win32", file)):
                with self.assertRaises(step.Unavailable):
                    step.identity(system, path)

    def test_abrir_com_nome(self):
        result = self.abrir("--cwd", str(self.tmp), "--name", "demo-uikit", "--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[1], f"profile: {self.profiles / 'demo-uikit.md'}")

    def test_perfil_indefinido_sai_2_com_candidatos(self):
        result = self.abrir("--cwd", str(self.other), "--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stdout.startswith("reason: no profile for the repository"), result.stdout)
        self.assertIn("candidates: demo-uikit", result.stdout)
        self.assertIn(f"candidate: demo-uikit | {self.repo}", result.stdout.splitlines())
        self.assertNotIn("identity:", result.stdout)

    def test_candidato_ilegivel_sai_com_hifens(self):
        output = io.StringIO()
        indefinida = project.UndefinedSelection("mais de um perfil", ["demo-uikit", "sumido"])
        with mock.patch.object(step, "identity", lambda: "macos:x:y"), \
                mock.patch.object(step.project, "select", side_effect=indefinida), contextlib.redirect_stdout(output):
            self.assertEqual(step._cli_open(self.repo, None, self.profiles), 2)
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[1], "candidates: demo-uikit;sumido")
        self.assertEqual(lines[2:], [f"candidate: demo-uikit | {self.repo}", "candidate: sumido | -"])

    def test_identidade_indisponivel_sai_2_antes_do_perfil(self):
        quebrado = self.tmp / "quebrado"
        quebrado.mkdir()
        for command in ("ioreg", "id"):  # o Linux não usa o `ioreg`
            (quebrado / command).write_text("#!/bin/sh\nexit 1\n")
            (quebrado / command).chmod(0o755)
        env = {**self.env, "PATH": f"{quebrado}:{self.env['PATH']}"}
        result = self.abrir("--cwd", str(self.other), "--profiles", str(self.profiles), env=env)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stdout.splitlines()[0].startswith("reason: identity unavailable"), result.stdout)
        self.assertNotIn("candidates:", result.stdout)

    def test_uso_errado_sai_2_sem_motivo(self):
        result = self.abrir("--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("reason:", result.stdout)  # o SKILL separa os casos de saída 2 pela linha reason:
        self.assertIn("--cwd", result.stderr)


class PermissaoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.settings = self.tmp / "settings.json"

    def ps(self, output: str, code: int = 0) -> str:
        path = self.tmp / "ps"
        path.write_text(f"#!/bin/sh\nprintf '%s\\n' {output!r} >&{2 if code else 1}\nexit {code}\n")
        path.chmod(0o755)
        return str(path)

    def ver(self, args: str, code: int = 0, settings: dict | None = None, pid: str | None = "123") -> str | None:
        if settings is not None:
            self.settings.write_text(__import__("json").dumps(settings))
        environment = {} if pid is None else {"CLAUDE_PID": pid}
        return step.permission(environment, ps=self.ps(args, code), settings=self.settings)

    def test_vereditos(self):
        casos = (
            ("claude --permission-mode acceptEdits", None, "permission: ok (acceptEdits from arguments)"),
            ("/usr/local/bin/claude --permission-mode bypassPermissions", None,
             "permission: conflicting (--permission-mode bypassPermissions)"),
            ("claude --permission-mode auto", None, "permission: conflicting (--permission-mode auto)"),
            ("claude --permission-mode=bypassPermissions", None,
             "permission: conflicting (--permission-mode bypassPermissions)"),
            ("claude --permission-mode=acceptEdits", None, "permission: ok (acceptEdits from arguments)"),
            ("claude --dangerously-skip-permissions", None, "permission: conflicting (--dangerously-skip-permissions)"),
            ("claude", {"permissions": {"defaultMode": "auto"}}, "permission: conflicting (settings.json defaultMode=auto)"),
            ("claude", {"permissions": {"defaultMode": "acceptEdits"}}, "permission: ok (acceptEdits from settings.json)"),
            ("claude", None, "permission: ok (default when unset)"),
            ("node x.js", None, "permission: not checked (process is not claude)"),
        )
        for args, settings, expected in casos:
            with self.subTest(args=args, settings=settings):
                if self.settings.exists():
                    self.settings.unlink()
                self.assertEqual(self.ver(args, settings=settings), expected)

    def test_ps_negado_nao_confere(self):
        self.assertEqual(self.ver("ps: operation not permitted", code=1),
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
        self.root = self.tmp / "raiz"
        self.run_dir = self.tmp / "run"
        for folder in (self.repo, self.root, self.run_dir):
            folder.mkdir()
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        (self.repo / "a.txt").write_text("a\n")
        git(self.repo, "add", "a.txt")
        git(self.repo, "commit", "-q", "-m", "inicial")
        git(self.repo, "remote", "add", "origin", str(self.origin))
        git(self.repo, "push", "-q", "origin", "main")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.wt = self.root / "proj-PROJ-1"
        self.inputs_dir = self.root / f".fire-inputs-{RUN_ID}"
        (self.run_dir / "run.md").write_text(
            "# Fire PROJ-1\n- protocol: 1\n- host: claude-code\n- environment: macos:U:u\n- ticket: PROJ-1\n"
            f"- run: {RUN_ID}\n- repository: {self.repo}\n- remote: origin\n- base: main @ {self.base}\n"
            "- branch: -\n- worktree: -\n- proposed branch: feat/PROJ-1-x\n"
            f"- proposed worktree: {self.wt}\n- contract: contract-r1.md\n- phase: worktree\n- round: 00\n"
            "- agents: -\n- last validated commit: -\n- next action: -\n\n"
            f"## Notes\n- 2026-11-24T12:00:00Z roots: FIRE_WORKTREE_ROOT={self.root}\n\n## Decisions\n")
        (self.run_dir / "environment.md").write_text(
            f"# Environment\n- ticket: PROJ-1\n- run: {RUN_ID}\n- environment: macos:U:u\n"
            f"- repository: {self.repo}\n- branch: -\n- worktree: -\n- teardown: pending\n")
        self.preparo("-")

    def preparo(self, command: str) -> None:
        (self.run_dir / "project.md").write_text(f"# Project\n- setup: {command}\n")

    def trocar(self, file: str, field: str, value: str) -> None:
        path = self.run_dir / file
        path.write_text(re.sub(rf"(?m)^- {field}: .*$", lambda _: f"- {field}: {value}", path.read_text()))

    def run_md(self) -> str:
        return (self.run_dir / "run.md").read_text()

    def ambiente_md(self) -> str:
        return (self.run_dir / "environment.md").read_text()

    def chamar(self) -> tuple[int, list[str], str]:
        output, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            code = step.main(["worktree", str(self.run_dir)])
        return code, output.getvalue().splitlines(), error.getvalue()

    def test_run_md_fora_de_utf8_sai_com_2_e_motivo(self):
        with (self.run_dir / "run.md").open("ab") as run:
            run.write(b"\n- note: caf\xe9\n")
        code, _, error = self.chamar()
        self.assertEqual(code, 2)
        self.assertIn("reason:", error)

    def registrar_worktree_existente(self, *, sem_propostos: bool) -> None:
        git(self.repo, "branch", "feat/PROJ-1-x", self.base)
        git(self.repo, "worktree", "add", str(self.wt), "feat/PROJ-1-x")
        for file in ("run.md", "environment.md"):
            self.trocar(file, "branch", "feat/PROJ-1-x")
            self.trocar(file, "worktree", str(self.wt))
        if sem_propostos:
            text = re.sub(r"(?m)^- (branch|worktree) proposta: .*\n", "", self.run_md())
            (self.run_dir / "run.md").write_text(text)

    def test_cria_a_worktree_no_sha_da_base_e_grava_manifesto_e_insumos(self):
        code, lines, error = self.chamar()
        self.assertEqual(code, 0, error)
        self.assertEqual(lines, ["branch: feat/PROJ-1-x", f"worktree: {self.wt}", f"inputs: {self.inputs_dir}",
                                  "setup: -"])
        self.assertEqual(git(self.wt, "rev-parse", "HEAD"), self.base)
        self.assertIn(f"- worktree: {self.wt}", self.run_md())
        self.assertIn("- branch: feat/PROJ-1-x", self.run_md().split("\n## ", 1)[0])
        self.assertIn(f"- worktree: {self.wt}", self.ambiente_md())
        self.assertIn("- branch: feat/PROJ-1-x", self.ambiente_md())
        self.assertTrue(self.inputs_dir.is_dir())

    def test_colisao_local_remota_e_de_caminho_sai_1_sem_criar(self):
        def location():
            git(self.repo, "branch", "feat/PROJ-1-x")

        def origin_ref():
            git(self.repo, "push", "-q", "origin", "main:refs/heads/feat/PROJ-1-x")

        def path():
            self.wt.mkdir()

        casos = {"local": (location, "collision: branch feat/PROJ-1-x (local)"),
                 "origin": (origin_ref, "collision: branch feat/PROJ-1-x (origin)"),
                 "caminho": (path, f"collision: worktree {self.wt}")}
        for name, (prepara, esperada) in casos.items():
            with self.subTest(caso=name):
                prepara()
                code, lines, error = self.chamar()
                self.assertEqual(code, 1, error)
                self.assertEqual(lines, [esperada])
                self.assertIn("- worktree: -", self.run_md())  # run.md intacto
                self.assertNotIn("- worktree: /", self.run_md())
                self.assertFalse(self.inputs_dir.exists())
                # desfaz o caso para o próximo
                if name == "local":
                    git(self.repo, "branch", "-q", "-D", "feat/PROJ-1-x")
                elif name == "origin":
                    git(self.repo, "push", "-q", "origin", ":refs/heads/feat/PROJ-1-x")
                else:
                    self.wt.rmdir()

    def test_remoto_inacessivel_nao_consulta_o_origin(self):
        git(self.repo, "remote", "set-url", "origin", str(self.tmp / "nao-existe.git"))
        self.trocar("run.md", "remote", "origin (inacessível)")
        code, lines, error = self.chamar()
        self.assertEqual(code, 0, error)
        self.assertTrue(self.wt.is_dir())

    def test_ls_remote_que_falha_com_remoto_origin_sai_2(self):
        git(self.repo, "remote", "set-url", "origin", str(self.tmp / "nao-existe.git"))
        code, lines, error = self.chamar()
        self.assertEqual(code, 2)
        self.assertTrue(error.startswith("reason: "), error)
        self.assertFalse(self.wt.exists())

    def test_preparo_grava_nota_e_troca_worktree(self):
        self.preparo(self.PREPARO_OK)
        code, lines, error = self.chamar()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertTrue((self.wt / ".preparo").is_file())
        self.assertRegex(self.run_md(), r"(?m)^- \S+ setup: 0$")

    def test_preparo_que_falha_sai_1_com_a_primeira_linha_do_erro(self):
        self.preparo("echo quebrou >&2; exit 3")
        code, lines, error = self.chamar()
        self.assertEqual(code, 1, error)
        self.assertIn("setup: 3", lines)
        self.assertIn("error: quebrou", lines)
        self.assertRegex(self.run_md(), r"(?m)^- \S+ setup: 3$")

    def test_retomada_nao_recria_e_so_refaz_preparo_que_nao_deu_0(self):
        self.preparo("exit 3")
        self.assertEqual(self.chamar()[0], 1)
        self.preparo("true")
        code, lines, error = self.chamar()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertEqual(git(self.repo, "worktree", "list", "--porcelain").count("worktree "), 2)
        code, lines, error = self.chamar()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertEqual(len(re.findall(r"(?m)^- \S+ setup: ", self.run_md())), 2)

    def test_retomada_com_manifesto_divergente_sai_1(self):
        self.assertEqual(self.chamar()[0], 0)
        self.trocar("environment.md", "branch", "feat/PROJ-1-outra")
        code, lines, error = self.chamar()
        self.assertEqual(code, 1, error)
        self.assertTrue(any(l.startswith("diverging manifest: branch") for l in lines), lines)

    def test_sem_ambiente_md_sai_2(self):
        (self.run_dir / "environment.md").unlink()
        code, lines, error = self.chamar()
        self.assertEqual(code, 2)
        self.assertTrue(error.startswith("reason: "), error)
        self.assertFalse(self.wt.exists())

    def test_ambiente_md_sem_branch_sai_2_antes_de_criar_a_worktree(self):
        path = self.run_dir / "environment.md"
        path.write_text(re.sub(r"(?m)^- branch: .*\n", "", path.read_text()))
        code, lines, error = self.chamar()
        self.assertEqual(code, 2)
        self.assertTrue(error.startswith("reason: "), error)
        self.assertIn("environment.md", error)
        self.assertFalse(self.wt.exists())
        self.assertEqual(git(self.repo, "branch", "--list", "feat/PROJ-1-x"), "")
        self.assertIn("- worktree: -", self.run_md())

    def test_preparo_com_saida_fora_de_utf8_nao_derruba_o_etapa(self):
        self.preparo(r"printf '\377\376 fim\n'; exit 0")
        code, lines, error = self.chamar()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertRegex(self.run_md(), r"(?m)^- \S+ setup: 0$")

    def test_estado_misto_sai_2_com_motivo(self):
        for name, (branch, worktree) in {"branch": ("feat/PROJ-1-x", "-"), "worktree": ("-", str(self.wt))}.items():
            with self.subTest(preenchido=name):
                self.trocar("run.md", "branch", branch)
                self.trocar("run.md", "worktree", worktree)
                code, lines, error = self.chamar()
                self.assertEqual(code, 2)
                self.assertTrue(error.startswith("reason: "), error)
                self.assertIn("mixed state", error)
                self.assertFalse(self.wt.exists())  # nada criado

    def test_worktree_proposta_ja_na_branch_proposta_sai_2_sem_adotar(self):
        git(self.repo, "worktree", "add", "-b", "feat/PROJ-1-x", str(self.wt), self.base)
        code, lines, error = self.chamar()
        self.assertEqual(code, 2)
        self.assertTrue(error.startswith("reason: "), error)
        self.assertIn("record branch and worktree", error)
        self.assertIn("- worktree: -", self.run_md())
        self.assertIn("- worktree: -", self.ambiente_md())  # nada adotado

    def test_retomada_sem_campos_propostos_cria_insumos_e_roda_o_preparo(self):
        self.registrar_worktree_existente(sem_propostos=True)
        self.preparo(self.PREPARO_OK)
        self.assertFalse(self.inputs_dir.exists())
        code, lines, error = self.chamar()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertTrue(self.inputs_dir.is_dir())

    def test_auditoria_aceita_o_que_o_worktree_grava(self):
        def findings() -> list[str]:
            text = self.run_md()
            return [a.id for a in audit._audit_execucao(
                text, ff.fields(text, ff.RUN_FIELDS), ff.fields(self.ambiente_md(), ff.ENVIRONMENT_BASE),
                projects.do_run(self.run_dir))]

        self.preparo(self.PREPARO_OK)
        self.assertEqual(self.chamar()[0], 0)
        self.trocar("run.md", "phase", "build")
        self.assertEqual(findings(), [])
        with self.subTest(preparo="failure"):
            self.tearDown_worktree()
            self.preparo("exit 3")
            self.assertEqual(self.chamar()[0], 1)
            self.trocar("run.md", "phase", "build")
            self.assertEqual(findings(), ["M20"])

    def tearDown_worktree(self):
        """Volta o run_dir ao estado de worktree ainda não criada."""
        git(self.repo, "worktree", "remove", "--force", str(self.wt))
        git(self.repo, "branch", "-q", "-D", "feat/PROJ-1-x")
        for file in ("run.md", "environment.md"):
            self.trocar(file, "branch", "-")
            self.trocar(file, "worktree", "-")
        self.trocar("run.md", "phase", "worktree")
        (self.run_dir / "run.md").write_text(re.sub(r"(?m)^- \S+ setup: .*\n", "", self.run_md()))


class EtapaBase(BuildBase):
    GATE = "printf 'Executed 3 tests\\n'"
    EVIDENCIA = "evidence/r01-gate-orchestrator.txt"

    def setUp(self):
        super().setUp()
        self.project_name(self.GATE)
        self.error = ""

    def project_name(self, gate: str, platform: str | None = None) -> None:
        file = self.run_dir / "project.md"
        lines = [line for line in file.read_text().splitlines()
                  if not line.startswith(("- gate:", "- platform:"))]
        extra = [f"- platform: {platform}"] if platform else []
        file.write_text("\n".join([*lines, *extra, f"- gate: {gate}"]) + "\n")

    def stage(self, sub: str, *extra: str) -> tuple[int, list[str]]:
        output, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            code = step.main([sub, str(self.run_dir), *extra])
        self.error = error.getvalue()
        return code, output.getvalue().splitlines()

    def sem_rodada_main(self):
        return mock.patch.object(rounds, "main", side_effect=AssertionError("rodada.main de novo"))

    @property
    def run_md(self) -> str:
        return (self.run_dir / "run.md").read_text()

    def notes(self, prefix: str) -> int:
        return len(re.findall(rf"(?m)^- \S+ {re.escape(prefix)}: ", self.run_md))

    @property
    def evidence(self) -> Path:
        return self.run_dir / self.EVIDENCIA

    def aceitar(self) -> str:
        """Entrega aceita pelo `build`; devolve o commit (o `HEAD`)."""
        head = self.entrega()
        self.assertEqual(self.stage("build")[0], 0, self.error)
        return head

    def field(self, name: str) -> str:
        return re.search(rf"(?m)^- {name}: (.*)$", self.run_md)[1]

    def em_revisao(self, gate: str | None = None, platform: str | None = None) -> str:
        """Entrega aceita, validada pelo QA e em `phase: review`; devolve o commit validado (o `HEAD`)."""
        head = self.aceitar()
        if gate:
            self.project_name(gate, platform)
        file = self.run_dir / "run.md"
        file.write_text(re.sub(r"(?m)^- phase: .*$", f"- phase: review\n- last validated commit: {head}",
                                  self.run_md))
        return head


class BuildEtapaTest(EtapaBase):
    def test_build_aceito_nao_roda_o_gate(self):
        self.entrega()
        code, lines = self.stage("build")
        self.assertEqual((code, lines), (0, ["ok", NAO_CONFERIDO]), self.error)
        self.assertRegex(self.run_md, r"(?m)^- \S+ build r01: rounds\.py 0$")
        self.assertNotIn("gate r01:", self.run_md)
        self.assertFalse(self.evidence.exists())

    def test_run_md_fora_de_utf8_sai_com_2_e_motivo(self):
        self.entrega()
        with (self.run_dir / "run.md").open("ab") as run:
            run.write(b"\n- note: caf\xe9\n")
        code, _ = self.stage("build")
        self.assertEqual(code, 2)
        self.assertIn("reason:", self.error)

    def test_rodada_build_recusado_nao_roda_o_gate(self):
        self.entrega(commit="0" * 40)
        code, _ = self.stage("build")
        self.assertEqual(code, 1)
        self.assertFalse(self.evidence.exists())
        self.assertNotIn("build r01:", self.run_md)
        self.assertNotIn("gate r01:", self.run_md)

    def test_repetido_no_mesmo_head_nao_roda_o_rodada_build(self):
        self.aceitar()
        with self.sem_rodada_main():
            code, lines = self.stage("build")
        self.assertEqual((code, lines), (0, ["build r01: rounds.py 0 (already recorded)"]))
        self.assertEqual(self.notes("build r01"), 1)

    def test_head_diferente_do_commit_aceito_sai_2(self):
        self.aceitar()
        self.commitar({"Sources/A.swift": "let a = 3\n"})
        with self.sem_rodada_main():
            code, lines = self.stage("build")
        self.assertEqual(code, 2)  # nunca 1, que a etapa 4 leva ao retry
        self.assertTrue(self.error.startswith("reason: HEAD "), self.error)
        self.assertIn("differs from the commit", self.error)
        self.assertEqual(lines, ["build r01: rounds.py 0 (already recorded)"])

    def test_reask_repete_o_relatorio_aceito_do_retry(self):
        head = self.entrega(commit="0" * 40)
        self.assertEqual(self.stage("build")[0], 1)  # o rounds.py build recusa: sem nota
        self.report(head, name="round-01-build-retry.md")
        code, lines = self.stage("build", "--report", "round-01-build-retry.md")
        self.assertEqual(code, 0, self.error)
        self.assertEqual(lines[0], "ok")
        with self.sem_rodada_main():
            code, lines = self.stage("build", "--report", "round-01-build-retry.md")
            self.assertEqual(code, 0, self.error)
            code, _ = self.stage("build")  # lê o round-01-build.md recusado: commit diferente do HEAD
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: HEAD "), self.error)

    def test_relatorio_e_repassado_ao_rodada_build_e_o_codigo_volta_sem_nota(self):
        for extra, expected in (((), ["build", str(self.run_dir)]),
                                (("--report", "round-01-build-retry.md"),
                                 ["build", str(self.run_dir), "--report", "round-01-build-retry.md"])):
            with self.subTest(extra=extra), mock.patch.object(rounds, "main", return_value=2) as principal:
                code, _ = self.stage("build", *extra)
                self.assertEqual(code, 2)
                principal.assert_called_once_with(expected)
                self.assertEqual(self.notes("build r01"), 0)

    def test_relatorio_com_outro_nome_sai_2(self):
        self.aceitar()
        with self.sem_rodada_main():
            code, _ = self.stage("build", "--report", "outro.md")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: "), self.error)
        self.assertIn("round-01-build.md", self.error)

    def test_retomada_sem_o_relatorio_aceito_sai_2(self):
        self.aceitar()
        (self.run_dir / "round-01-build.md").unlink()
        with self.sem_rodada_main():
            code, _ = self.stage("build")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: "), self.error)
        self.assertIn("round-01-build.md", self.error)

    def test_projeto_invalido_sai_2_com_motivo(self):
        self.entrega()
        (self.run_dir / "project.md").write_text("isto não é um campo\n")
        code, lines = self.stage("build")
        self.assertEqual((code, lines), (2, []))
        self.assertTrue(self.error.startswith("reason: invalid project.md"), self.error)


class GateEtapaTest(EtapaBase):
    def test_gate_grava_nota_e_evidencia(self):
        head = self.em_revisao()
        code, lines = self.stage("gate")
        self.assertEqual((code, lines), (0, ["gate r01: 0", f"evidence: {self.evidence}"]), self.error)
        log = self.evidence.read_text().splitlines()
        self.assertEqual(log[:3], [f"commit: {head}", "$ printf 'Executed 3 tests\\n'", "Executed 3 tests"])
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 0$")
        self.assertEqual(rounds.gate_problems(rounds.Run(self.run_dir, "gate"), head), [])

    def recusado(self, reason: str, *extra: str) -> None:
        notes = self.notes("gate r01")
        code, lines = self.stage("gate", *extra)
        self.assertEqual((code, lines), (2, []))
        self.assertTrue(self.error.startswith(f"reason: {reason}"), self.error)
        self.assertEqual(self.notes("gate r01"), notes)  # o comando não rodou

    def test_gate_fora_da_revisao_sai_2(self):
        self.em_revisao()
        (self.run_dir / "run.md").write_text(self.run_md.replace("- phase: review", "- phase: qa"))
        self.recusado("the gate only runs in phase: review")
        self.assertFalse(self.evidence.exists())

    def test_gate_exige_head_igual_ao_ultimo_commit_validado(self):
        self.em_revisao()
        self.commitar({"Sources/A.swift": "let a = 3\n"})
        self.recusado("HEAD ")

    def test_gate_sem_ultimo_commit_validado_sai_2(self):
        self.em_revisao()
        (self.run_dir / "run.md").write_text(re.sub(r"(?m)^- last validated commit: .*\n", "", self.run_md))
        self.recusado("run.md without last validated commit")

    def test_gate_com_worktree_suja_sai_2_antes_de_rodar(self):
        self.em_revisao()
        (self.wt / "sujeira").write_text("x")
        self.recusado("dirty worktree before the gate: ")

    def test_gate_repetido_no_mesmo_head_nao_roda_de_novo(self):
        self.em_revisao()
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        code, lines = self.stage("gate")
        self.assertEqual((code, lines), (0, ["gate r01: 0 (already recorded)", f"evidence: {self.evidence}"]))
        self.assertEqual(self.notes("gate r01"), 1)

    def test_gate_repetir_roda_de_novo_no_mesmo_head(self):
        mark = self.run_dir / "instavel"
        self.em_revisao(f"test -e {mark} || {{ touch {mark}; exit 4; }}")
        self.assertIn("gate r01: 4", self.stage("gate")[1])
        self.assertIn("gate r01: 4 (already recorded)", self.stage("gate")[1])
        self.assertIn("gate r01: 0", self.stage("gate", "--rerun")[1])
        self.assertEqual(re.findall(r"(?m)^- \S+ gate r01: (\d)$", self.run_md), ["4", "0"])

    def test_gate_sem_vaga_na_fila_sai_2_sem_nota_nem_evidencia(self):
        self.em_revisao()
        with self.no_perfil("command_wrapper", self.fila_cheia()):
            self.recusado("gate did not run: no slot in the wrapper")
        self.assertEqual([p.name for p in self.evidence.parent.iterdir() if "gate" in p.name], [])
        self.assertIn("gate r01: 0", self.stage("gate")[1])

    def test_gate_que_sai_com_75_por_conta_propria_e_registrado(self):
        self.em_revisao("exit 75")
        self.assertIn("gate r01: 75", self.stage("gate")[1])

    def corrigir(self) -> str:
        return self.commitar({"Sources/A.swift": "let a = 3\n"})

    def test_correcao_verde_atualiza_o_commit_validado(self):
        validated = self.em_revisao("grep -q 'a = 3' Sources/A.swift")
        self.assertIn("gate r01: 1", self.stage("gate")[1])
        new = self.corrigir()
        code, lines = self.stage("gate", "--fix")
        self.assertEqual(code, 0, self.error)
        self.assertEqual(lines[0], "gate r01: 0")
        self.assertEqual(lines[-1], f"quick fix r01: {validated}..{new}")
        self.assertRegex(self.run_md, rf"(?m)^- \S+ quick fix r01: {validated}\.\.{new}$")
        self.assertEqual(self.field("last validated commit"), new)

    def test_correcao_vermelha_nao_atualiza_o_commit_validado(self):
        validated = self.em_revisao("exit 4")
        self.corrigir()
        code, lines = self.stage("gate", "--fix")
        self.assertEqual(code, 0, self.error)
        self.assertIn("gate r01: 4", lines)
        self.assertNotIn("correção rápida", self.run_md)
        self.assertEqual(self.field("last validated commit"), validated)

    def test_correcao_exige_commit_novo_descendente_do_validado(self):
        self.em_revisao()
        self.recusado("fix without a new commit", "--fix")
        self.git(self.wt, "commit", "-q", "--amend", "-m", "reescrito")
        self.recusado("HEAD ", "--fix")

    def test_correcao_retomada_completa_o_campo_sem_rodar_o_gate(self):
        self.em_revisao()
        new = self.corrigir()
        with mock.patch.object(step, "write_fields", side_effect=OSError("queda")):
            self.assertEqual(self.stage("gate", "--fix")[0], 2)
        code, lines = self.stage("gate", "--fix")
        self.assertEqual(code, 0, self.error)
        self.assertIn("gate r01: 0 (already recorded)", lines)
        self.assertEqual((self.notes("gate r01"), self.notes("quick fix r01")), (1, 1))
        self.assertEqual(self.field("last validated commit"), new)

    def test_ciclo_gate_vermelho_correcao_rapida_revisao_e_envio(self):
        """Os scripts reais, do gate vermelho ao handoff, sem rodada nem QA a mais."""
        import assemble
        validated = self.em_revisao("grep -q 'a = 3' Sources/A.swift")
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: review\n- host: claude-code\n"
                                           "- next action: await Reviewer review-01 (full)\n"))
        self.assertIn("gate r01: 1", self.stage("gate")[1])
        with self.assertRaisesRegex(assemble.Missing, "without code 0"):
            assemble.assemble_request(self.run_dir, "Reviewer")
        self.assertEqual(assemble.assemble_request(self.run_dir, "Developer", "gate").name, "developer-r01-gate-1.md")
        new = self.corrigir()
        (self.inputs_dir / "gate-r01-fix-1.md").write_text(f"- commit: {new}\n- cause: lint\n")
        self.assertEqual(self.stage("gate", "--fix")[0], 0, self.error)
        revisor = assemble.assemble_request(self.run_dir, "Reviewer").read_text()
        self.assertIn(f"commit: {new}\n", revisor)
        self.assertIn(f"`{validated}..{new}`", revisor)
        causa = self.run_dir / "gate-r01-fix-1.md"  # sobrevive ao teardown de `<insumos>`
        self.assertIn("cause: lint", causa.read_text())
        self.assertIn(f"`{causa}`", revisor)
        self.assertEqual(self.rodar("submit")[0], 1)
        (self.run_dir / "review-01.md").write_text(f"# Review 01\n- commit: {new}\n- verdict: APPROVE\n")
        self.assertEqual(self.rodar("submit"), (0, ["ok"]))
        self.assertEqual((self.field("round"), self.notes("build r01")), ("01", 1))

    def test_duas_correcoes_vermelhas_nao_chegam_ao_revisor_nem_ao_envio(self):
        import assemble
        validated = self.em_revisao("false")
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: review\n- host: claude-code\n"
                                           "- next action: await Reviewer review-01 (full)\n"))
        self.stage("gate")
        for k in (1, 2):
            self.assertEqual(assemble.assemble_request(self.run_dir, "Developer", "gate").name, f"developer-r01-gate-{k}.md")
            commit = self.commitar({"Sources/A.swift": f"let a = {k + 2}\n"})
            (self.inputs_dir / f"gate-r01-fix-{k}.md").write_text(f"- commit: {commit}\n- cause: tentativa {k}\n")
            self.assertEqual(self.stage("gate", "--fix")[1][0], "gate r01: 1", self.error)
            self.assertIn(f"tentativa {k}", (self.run_dir / f"gate-r01-fix-{k}.md").read_text())
        with self.assertRaisesRegex(assemble.Missing, "two quick fixes already made"):
            assemble.assemble_request(self.run_dir, "Developer", "gate")
        with self.assertRaisesRegex(assemble.Missing, "without code 0"):
            assemble.assemble_request(self.run_dir, "Reviewer")
        self.assertEqual(self.rodar("submit")[0], 1)
        self.assertEqual((self.field("last validated commit"), self.notes("quick fix r01")), (validated, 0))

    def test_pass_sem_revisao_conclui_sem_liberar_o_envio(self):
        self.em_revisao()
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: completed\n"))
        code, lines = self.rodar("submit")
        self.assertEqual(code, 1)
        self.assertIn("no review-NN.md: submission requires a review", lines)
        self.assertEqual((self.notes("gate r01"), self.evidence.exists()), (0, False))

    def test_nota_gate_canonico_efetivo_vence_o_perfil(self):
        self.em_revisao()
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-24T12:00:00Z effective gate: printf x\n")
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        self.assertEqual(self.evidence.read_text().splitlines()[1:3], ["$ printf x", "x"])

    def test_placeholder_da_plataforma_vira_fire_run_id(self):
        head = self.em_revisao("echo name={SIMULATOR}", platform="ios-simulator")
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        self.assertEqual(self.evidence.read_text().splitlines()[1], f"$ echo name=fire-{RUN_ID_BUILD}")
        self.assertEqual(rounds.gate_problems(rounds.Run(self.run_dir, "gate"), head), [])

    def test_evidencia_de_outro_sha_roda_o_gate_de_novo(self):
        head = self.em_revisao()
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        linhas_log = self.evidence.read_text().splitlines(keepends=True)
        self.evidence.write_text("".join([f"commit: {'0' * 40}\n", *linhas_log[1:]]))
        self.assertEqual(self.stage("gate")[1][0], "gate r01: 0")
        self.assertEqual(self.evidence.read_text().splitlines()[0], f"commit: {head}")
        self.assertEqual(self.notes("gate r01"), 2)

    def test_evidencia_anterior_fica_intacta_enquanto_o_gate_roda(self):
        head = self.em_revisao(f"head -n 1 {self.evidence} 2>/dev/null || true")
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        new = self.corrigir()
        self.assertEqual(self.stage("gate", "--fix")[0], 0, self.error)
        log = self.evidence.read_text().splitlines()
        self.assertEqual((log[0], log[2]), (f"commit: {new}", f"commit: {head}"))
        self.assertEqual(list(self.evidence.parent.glob("*.tmp")), [])

    def test_toda_plataforma_com_placeholder_define_o_valor_dele(self):
        for file in sorted((FIRE / "plataformas").glob("*.md")):
            if file.name == "README.md":
                continue
            mark = project.load(file).get("placeholder", "-")
            if mark != "-":
                with self.subTest(file.name):
                    self.assertIn(f"`{mark}` vale `fire-<RUN_ID>`", file.read_text(encoding="utf-8"))

    def test_nota_do_gate_e_gravada_antes_de_trocar_a_evidencia(self):
        seen_item = []
        real = step.record.add_note

        def add_note(run_dir, text, **kw):
            if text.startswith("gate r"):
                seen_item.append(self.evidence.exists())
            return real(run_dir, text, **kw)

        self.em_revisao()
        with mock.patch.object(step.record, "add_note", side_effect=add_note):
            self.assertEqual(self.stage("gate")[0], 0, self.error)
        self.assertEqual(seen_item, [False])
        self.assertTrue(self.evidence.is_file())

    def test_gate_com_codigo_diferente_de_0_sai_0_e_registra(self):
        self.em_revisao("sh -c 'echo falhou; exit 4'")
        code, lines = self.stage("gate")
        self.assertEqual(code, 0, self.error)
        self.assertIn("gate r01: 4", lines)
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 4$")
        self.assertIn("falhou", self.evidence.read_text())

    def test_gate_que_suja_a_worktree_sai_2_com_a_nota_gravada(self):
        self.em_revisao("touch sujeira")
        code, lines = self.stage("gate")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: worktree changed by the gate: status: "), self.error)
        self.assertIn("sujeira", self.error)
        self.assertNotIn("gate r01: 0", lines)
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 0$")

    def com_derived_data(self) -> Path:
        root = Path(tempfile.mkdtemp())
        workspace = f"{self.wt}/x.xcodeproj"
        (self.run_dir / "environment.md").write_text(
            f"- worktree: {self.wt}\n- deriveddata: WorkspacePath={workspace}\n- teardown: pending\n")
        teste = _derived(root, "dono", workspace) / "Logs" / "Test"
        xcrun = _xcrun_falso(root, 'printf \'{"result":"Passed"}\'')
        for target, value in (("DERIVED_DATA", root), ("XCRUN", xcrun)):
            patch = mock.patch.object(artifacts, target, value)
            patch.start()
            self.addCleanup(patch.stop)
        return teste

    def test_copia_o_xcresult_do_gate(self):
        teste = self.com_derived_data()
        self.em_revisao(f"mkdir {teste}/novo.xcresult")
        code, lines = self.stage("gate")
        self.assertEqual(code, 0, self.error)
        copiado = self.run_dir / "evidence" / "r01-gate-xcresult-1.json"
        self.assertIn(f"artifacts: {copiado.absolute()}", lines)
        self.assertEqual(copiado.read_text(), '{"result":"Passed"}')
        self.assertLess(lines.index(f"artifacts: {copiado.absolute()}"), lines.index("gate r01: 0"))

    def test_gate_que_suja_ainda_copia_os_artefatos(self):
        teste = self.com_derived_data()
        self.em_revisao(f"mkdir {teste}/novo.xcresult && touch sujeira")
        self.assertEqual(self.stage("gate")[0], 2)
        self.assertTrue((self.run_dir / "evidence" / "r01-gate-xcresult-1.json").is_file())

    def test_xcrun_que_falha_nao_muda_a_saida(self):
        teste = self.com_derived_data()
        self.em_revisao(f"mkdir {teste}/novo.xcresult")
        with mock.patch.object(artifacts, "XCRUN", _xcrun_falso(Path(tempfile.mkdtemp()), "exit 1")):
            code, lines = self.stage("gate")
        self.assertEqual(code, 0, self.error)
        self.assertTrue(any(l.startswith("artifacts: failed: ") for l in lines), lines)

    def test_gate_apaga_o_artefato_de_um_gate_anterior(self):
        self.com_derived_data()
        antigo = self.run_dir / "evidence" / "r01-gate-xcresult-9.json"
        antigo.parent.mkdir(parents=True, exist_ok=True)
        antigo.write_text("velho")
        self.em_revisao()
        code, lines = self.stage("gate")
        self.assertEqual(code, 0, self.error)
        self.assertFalse(antigo.exists())
        self.assertIn("artifacts: none", lines)

    def test_gate_que_move_o_head_sai_2_com_a_nota_gravada(self):
        head = self.em_revisao("git -c user.name=t -c user.email=t@t -c commit.gpgsign=false commit -q --allow-empty -m gate")
        code, _ = self.stage("gate")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith(f"reason: worktree changed by the gate: {head}→"), self.error)
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 0$")

    def test_segunda_chamada_com_worktree_suja_sai_2(self):
        self.em_revisao("touch sujeira")
        self.assertEqual(self.stage("gate")[0], 2)
        self.error = ""
        code, lines = self.stage("gate")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: dirty worktree before the gate: "), self.error)
        self.assertIn("sujeira", self.error)
        self.assertNotIn("gate r01: 0 (already recorded)", lines)


def _xcrun_falso(folder: Path, body: str) -> str:
    script = folder / "xcrun"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(0o755)
    return str(script)


def _derived(root: Path, name: str, workspace: str, *, binario: bool = True) -> Path:
    import plistlib
    folder = root / name
    (folder / "Logs" / "Test").mkdir(parents=True)
    with (folder / "info.plist").open("wb") as output:
        plistlib.dump({"WorkspacePath": workspace}, output, fmt=plistlib.FMT_BINARY if binario else plistlib.FMT_XML)
    return folder


class ArtefatosTest(unittest.TestCase):
    INICIO = 1_000_000.0

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.run_dir, self.root = self.tmp / "run", self.tmp / "DerivedData"
        self.evidence = self.run_dir / "evidence"
        self.evidence.mkdir(parents=True)
        self.workspace = str(self.tmp / "wt" / "x.xcodeproj")
        (self.run_dir / "environment.md").write_text(
            f"- worktree: {self.tmp / 'wt'}\n- deriveddata: WorkspacePath={self.workspace}\n- teardown: pending\n")
        self.xcrun = _xcrun_falso(self.tmp, 'printf \'{"result":"Passed","path":"%s"}\' "$6"')
        self.patches = [mock.patch.object(artifacts, "DERIVED_DATA", self.root),
                        mock.patch.object(artifacts, "XCRUN", self.xcrun)]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def xcresult(self, folder: Path, name: str, mtime: float) -> Path:
        path = folder / "Logs" / "Test" / name
        path.mkdir()
        os.utime(path, (mtime, mtime))
        return path

    def copy_artifacts(self):
        return artifacts.copy_artifacts(self.run_dir, self.evidence, "01", self.INICIO)

    def test_copia_so_o_xcresult_novo_da_worktree(self):
        dono = _derived(self.root, "dono", self.workspace)
        self.xcresult(dono, "a.xcresult", self.INICIO - 10)
        new = self.xcresult(dono, "b.xcresult", self.INICIO + 10)
        other = _derived(self.root, "outro", self.workspace.replace("/wt/", "/wt-2/"))
        self.xcresult(other, "c.xcresult", self.INICIO + 20)
        destination = self.evidence / "r01-gate-xcresult-1.json"
        self.assertEqual(self.copy_artifacts(), f"artifacts: {destination}")
        self.assertEqual(destination.read_text(), f'{{"result":"Passed","path":"{new}"}}')
        self.assertEqual(sorted(p.name for p in self.evidence.iterdir()), ["r01-gate-xcresult-1.json"])

    def test_varios_xcresult_em_ordem_de_data(self):
        dono = _derived(self.root, "dono", self.workspace)
        segundo = self.xcresult(dono, "a.xcresult", self.INICIO + 20)
        primeiro = self.xcresult(dono, "b.xcresult", self.INICIO + 10)
        self.copy_artifacts()
        self.assertIn(str(primeiro), (self.evidence / "r01-gate-xcresult-1.json").read_text())
        self.assertIn(str(segundo), (self.evidence / "r01-gate-xcresult-2.json").read_text())

    def test_sem_derived_data_imprime_nenhum(self):
        self.assertEqual(self.copy_artifacts(), "artifacts: none")

    def test_sem_xcresult_novo_imprime_nenhum(self):
        self.xcresult(_derived(self.root, "dono", self.workspace), "a.xcresult", self.INICIO - 1)
        self.assertEqual(self.copy_artifacts(), "artifacts: none")

    def test_info_plist_ilegivel_e_ignorado(self):
        (self.root / "lixo").mkdir(parents=True)
        (self.root / "lixo" / "info.plist").write_bytes(b"\x00nao e plist")
        dono = _derived(self.root, "dono", self.workspace, binario=False)
        self.xcresult(dono, "b.xcresult", self.INICIO + 1)
        self.assertEqual(self.copy_artifacts(), f"artifacts: {self.evidence / 'r01-gate-xcresult-1.json'}")

    def test_plist_xml_truncado_ou_sem_dicionario_e_ignorado(self):
        import plistlib
        (self.root / "truncated").mkdir(parents=True)
        (self.root / "truncated" / "info.plist").write_bytes(b'<?xml version="1.0"?>\n<plist><dict><key>Work')
        (self.root / "list").mkdir()
        with (self.root / "list" / "info.plist").open("wb") as output:
            plistlib.dump(["x"], output)
        self.xcresult(_derived(self.root, "dono", self.workspace, binario=False), "b.xcresult", self.INICIO + 1)
        self.assertEqual(self.copy_artifacts(), f"artifacts: {self.evidence / 'r01-gate-xcresult-1.json'}")

    def test_xcrun_com_saida_fora_de_utf8_avisa(self):
        self.xcresult(_derived(self.root, "dono", self.workspace), "b.xcresult", self.INICIO + 1)
        with mock.patch.object(artifacts, "XCRUN", _xcrun_falso(self.tmp, "printf '\\377\\376'")):
            self.assertTrue(self.copy_artifacts().startswith("artifacts: failed: "))
        self.assertEqual(list(self.evidence.iterdir()), [])

    def test_xcrun_que_falha_avisa_sem_deixar_json(self):
        self.xcresult(_derived(self.root, "dono", self.workspace), "b.xcresult", self.INICIO + 1)
        for xcrun in (_xcrun_falso(self.tmp, "echo quebrou >&2; exit 1"), str(self.tmp / "nao-existe")):
            with self.subTest(xcrun=xcrun), mock.patch.object(artifacts, "XCRUN", xcrun):
                self.assertTrue(self.copy_artifacts().startswith("artifacts: failed: "))
                self.assertEqual(list(self.evidence.iterdir()), [])

    def test_falhou_numa_linha_so(self):
        self.xcresult(_derived(self.root, "dono", self.workspace), "b.xcresult", self.INICIO + 1)
        with mock.patch.object(artifacts, "XCRUN", _xcrun_falso(self.tmp, "printf 'Error: x\\nUsage: y\\n' >&2; exit 64")):
            line = self.copy_artifacts()
        self.assertTrue(line.startswith("artifacts: failed: "), line)
        self.assertNotIn("\n", line)
        self.assertIn("Usage: y", line)

    def test_deriveddata_com_crases_ou_barra_final(self):
        self.xcresult(_derived(self.root, "dono", self.workspace), "b.xcresult", self.INICIO + 1)
        for value in (f"`WorkspacePath={self.workspace}/`", f"WorkspacePath={self.workspace}/"):
            with self.subTest(value=value):
                (self.run_dir / "environment.md").write_text(f"- deriveddata: {value}\n- teardown: pending\n")
                self.assertEqual(self.copy_artifacts(), f"artifacts: {self.evidence / 'r01-gate-xcresult-1.json'}")

    def test_sem_deriveddata_no_ambiente_devolve_none(self):
        (self.run_dir / "environment.md").write_text(f"- worktree: {self.tmp / 'wt'}\n- teardown: pending\n")
        self.assertIsNone(self.copy_artifacts())
        (self.run_dir / "environment.md").unlink()
        self.assertIsNone(self.copy_artifacts())

    def test_limpar_preserva_o_log(self):
        for name in ("r01-gate-orchestrator.txt", "r01-gate-orchestrator.txt.tmp", "r01-gate-xcresult-1.json",
                     "r02-gate-xcresult-1.json"):
            (self.evidence / name).write_text("x")
        artifacts.clean(self.evidence, "01")
        self.assertEqual(sorted(p.name for p in self.evidence.iterdir()),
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
        def espiar(file, mode):
            travas.append(Path(file.name).name)
            return real(file, mode)
        with mock.patch("fcntl.flock", side_effect=espiar):
            step.write_fields(run, {"phase": "c"})
        self.assertIn(".record.lock", travas)
        self.assertIn("- phase: c\n", run.read_text())
        self.assertEqual((run_dir / "run.md.tmp").read_text(), "NÃO TOCAR")


if __name__ == "__main__":
    unittest.main()
