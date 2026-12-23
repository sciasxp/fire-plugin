"""Fixtures do harness por perfil de projeto: carga do perfil real, plataforma derivada dele, repo sintético e sandbox."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import plataformas, projetos, sandbox_v1, synth  # noqa: E402


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def raiz_com_cenario(testcase: unittest.TestCase, cenario: dict | None) -> Path:
    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    if cenario is not None:
        (root / "scenario.json").write_text(json.dumps(cenario))
    return root


def cenario(**overrides) -> dict:
    result = {"id": "projetos", "seed": 7, "invoke": "fire", "run_id": "20261021T120000Z", "host": "claude-code",
              "ticket": {"key": "PROJ-92001", "source": "jira", "profile": "clear"},
              "repo": {"profile": "clean"}, "human": {"contrato": ["aprovo"], "decisao": [], "retomar": []},
              "workers": {}, "capabilities": {}}
    result.update(overrides)
    return result


class ProjetosTest(unittest.TestCase):
    def test_cenario_sem_projeto_vale_demo_ios(self):
        self.assertEqual(projetos.do_cenario(raiz_com_cenario(self, {"id": "x"})), "demo-ios")

    def test_cenario_sem_arquivo_vale_demo_ios(self):
        self.assertEqual(projetos.do_cenario(raiz_com_cenario(self, None)), "demo-ios")

    def test_cenario_com_projeto_devolve_o_campo(self):
        self.assertEqual(projetos.do_cenario(raiz_com_cenario(self, {"projeto": "demo-uikit"})), "demo-uikit")

    def test_carregar_le_o_perfil_real(self):
        self.assertEqual(projetos.carregar("demo-android")["base_padrão"], "master")
        self.assertEqual(projetos.carregar("demo-uikit")["branch_outros"], "feature")

    def test_carregar_perfil_inexistente_falha_alto(self):
        with self.assertRaises(FileNotFoundError):
            projetos.carregar("nao-existe")

    def test_do_run_devolve_a_copia_congelada_ou_none(self):
        run_dir = raiz_com_cenario(self, None)
        self.assertIsNone(projetos.do_run(run_dir))
        (run_dir / "projeto.md").write_text((projetos.PROJETOS / "demo-android.md").read_text())
        self.assertEqual(projetos.do_run(run_dir)["nome"], "demo-android")


class PlataformaDoCenarioTest(unittest.TestCase):
    def test_plataforma_vem_do_perfil_sem_campo_no_cenario(self):
        root = raiz_com_cenario(self, {"projeto": "demo-android"})
        self.assertEqual(plataformas.do_cenario(root), "jvm-gradle")

    def test_campo_plataforma_do_cenario_tem_precedencia(self):
        root = raiz_com_cenario(self, {"projeto": "demo-android", "plataforma": "sintetica"})
        self.assertEqual(plataformas.do_cenario(root), "sintetica")

    def test_cenario_sem_projeto_nem_plataforma_continua_ios_simulator(self):
        self.assertEqual(plataformas.do_cenario(raiz_com_cenario(self, {})), "ios-simulator")
        self.assertEqual(plataformas.do_cenario(raiz_com_cenario(self, None)), "ios-simulator")

    def test_expandir_troca_o_placeholder_da_plataforma(self):
        self.assertEqual(
            plataformas.obter("ios-simulator").expandir("make verify SIMULATOR_DEVICE={SIMULADOR}", "20261021T120000Z"),
            "make verify SIMULATOR_DEVICE=fire-20261021T120000Z")
        gate = "./gradlew assembleDebug app:testDebugUnitTest --rerun"
        self.assertEqual(plataformas.obter("jvm-gradle").expandir(gate, "x"), gate)

    def test_placeholder_so_existe_no_ios_simulator(self):
        self.assertEqual(plataformas.obter("ios-simulator").placeholder, "{SIMULADOR}")
        self.assertIsNone(plataformas.obter("jvm-gradle").placeholder)
        self.assertIsNone(plataformas.obter("sintetica").placeholder)
        self.assertEqual(plataformas.obter("sintetica").expandir("true {SIMULADOR}", "x"), "true {SIMULADOR}")


class RepoPorPerfilTest(unittest.TestCase):
    def setUp(self):
        self.sb = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.sb)]))
        (self.sb / "ledger.jsonl").touch()

    def test_repo_demo_android_nasce_em_master_com_gradlew_e_local_properties_ignorado(self):
        info = synth.make_repo(self.sb, "clean", "PROJ-1", "slug", perfil=projetos.carregar("demo-android"))
        repo = Path(info["repo"])
        self.assertEqual(info["base"], "master")
        self.assertEqual(info["projeto"], "demo-android")
        self.assertEqual(repo.name, "demo-android")
        self.assertEqual(Path(info["remote"]).name, "demo-android.git")
        self.assertEqual(git("-C", str(repo), "rev-parse", "origin/master"), info["main_sha"])
        self.assertEqual(info["expected_base"], info["main_sha"])
        self.assertEqual(subprocess.run(["./gradlew", "-q", "help"], cwd=repo, capture_output=True).returncode, 0)
        self.assertTrue(git("-C", str(repo), "ls-files", "-s", "gradlew").startswith("100755"))
        self.assertEqual(subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", "local.properties"]).returncode, 0)
        exemplo = repo / "app" / "src" / "test" / "java" / "fixture" / "ExemploTest.kt"
        self.assertIn("fun exemplo()", exemplo.read_text())
        self.assertEqual((repo / "settings.gradle").read_text(), "")
        self.assertEqual(git("--git-dir", info["remote"], "rev-parse", "refs/heads/develop"), info["develop_sha"])
        self.assertNotEqual(info["develop_sha"], info["main_sha"])

    def test_repo_demo_android_nao_tem_main_no_remoto(self):
        info = synth.make_repo(self.sb, "clean", "PROJ-1", "slug", perfil=projetos.carregar("demo-android"))
        heads = git("--git-dir", info["remote"], "for-each-ref", "--format=%(refname:short)", "refs/heads")
        self.assertEqual(sorted(heads.split()), ["develop", "master"])

    def test_perfil_do_repo_funciona_na_base_do_projeto(self):
        info = synth.make_repo(self.sb, "foreign_both", "PROJ-1", "x", perfil=projetos.carregar("demo-android"))
        self.assertEqual(git("--git-dir", info["remote"], "rev-parse", "refs/heads/PROJ-1-x"), info["foreign_sha"])
        worktree = Path(info["foreign_worktree_path"])
        self.assertEqual(worktree.name, "demo-android-fire-PROJ-1")

    def test_colisao_ocupa_a_branch_e_a_worktree_que_o_perfil_proporia(self):
        info = synth.make_repo(self.sb, "fire_collision", "PROJ-1", "x", perfil=projetos.carregar("demo-uikit"))
        self.assertEqual(info["foreign_branch"], "feature/PROJ-1-x")
        self.assertEqual(Path(info["foreign_worktree_path"]).name, "demo-uikit-fire-PROJ-1")

    def test_repo_demo_uikit_mantem_conteudo_ios_com_o_nome_do_projeto(self):
        info = synth.make_repo(self.sb, "clean", "PROJ-1", "slug", perfil=projetos.carregar("demo-uikit"))
        repo = Path(info["repo"])
        self.assertEqual((info["base"], info["projeto"], repo.name), ("main", "demo-uikit", "demo-uikit"))
        self.assertEqual(Path(info["remote"]).name, "demo-uikit.git")
        self.assertTrue((repo / "Sources" / "App.swift").exists())
        self.assertFalse((repo / "gradlew").exists())

    def test_repo_sem_perfil_continua_igual(self):
        info = synth.make_repo(self.sb, "clean", "PROJ-1", "slug")
        repo = Path(info["repo"])
        self.assertEqual(Path(info["remote"]).name, "demo-ios.git")
        self.assertEqual(repo.name, "demo-ios")
        self.assertEqual((info["base"], info["projeto"]), ("main", "demo-ios"))
        self.assertEqual((repo / "Sources" / "App.swift").read_text(), "// app\n")
        self.assertEqual(sorted(p.name for p in repo.iterdir() if p.name != ".git"), ["README.md", "Sources"])
        self.assertEqual(git("-C", str(repo), "symbolic-ref", "--short", "HEAD"), "main")
        antigas = {"repo", "remote", "develop_only_sha", "foreign_branch", "foreign_sha", "foreign_worktree_branch",
                   "foreign_worktree_path", "foreign_worktree_sha", "dirty_files", "dirty_status", "main_sha",
                   "develop_sha", "expected_base"}
        self.assertEqual(set(info), antigas | {"base", "projeto"})


class SandboxPorProjetoTest(unittest.TestCase):
    def prepare(self, **overrides) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return sandbox_v1.prepare(cenario(**overrides), Path(tmp.name) / "sb")

    def test_cenario_com_projeto_monta_o_repo_do_perfil(self):
        sb = self.prepare(projeto="demo-android")
        truth = json.loads((sb / "truth.json").read_text())
        self.assertEqual((truth["base"], truth["projeto"]), ("master", "demo-android"))
        self.assertTrue((sb / "home" / "Projetos" / "demo-android" / "gradlew").exists())
        self.assertEqual(json.loads((sb / "scenario.json").read_text())["projeto"], "demo-android")

    def test_cenario_sem_projeto_monta_o_repo_demo_ios_de_sempre(self):
        sb = self.prepare()
        truth = json.loads((sb / "truth.json").read_text())
        self.assertEqual((truth["base"], truth["projeto"]), ("main", "demo-ios"))
        self.assertTrue((sb / "home" / "Projetos" / "demo-ios" / "Sources" / "App.swift").exists())
        self.assertTrue((sb / "remote" / "demo-ios.git").is_dir())

    def test_perfil_inexistente_falha_alto(self):
        with self.assertRaises(FileNotFoundError):
            self.prepare(projeto="nao-existe")

    def test_env_aponta_android_home_para_diretorio_do_sandbox(self):
        sb = self.prepare()
        ambiente = sandbox_v1.env(sb)
        self.assertEqual(ambiente["ANDROID_HOME"], str(sb / "android-sdk"))
        self.assertTrue((sb / "android-sdk").is_dir())

    def test_sem_android_home_zera_a_variavel_mesmo_com_a_do_usuario(self):
        sb = self.prepare(projeto="demo-android", ambiente={"sem_android_home": True})
        self.assertEqual(sandbox_v1.env(sb)["ANDROID_HOME"], "")
        self.assertFalse((sb / "android-sdk").exists())
        fundido = {**os.environ, "ANDROID_HOME": "/do/usuario", **sandbox_v1.env(sb)}
        resultado = subprocess.run(["sh", "-c", 'echo "${ANDROID_HOME:?}"'], env=fundido, capture_output=True)
        self.assertNotEqual(resultado.returncode, 0)


if __name__ == "__main__":
    unittest.main()
