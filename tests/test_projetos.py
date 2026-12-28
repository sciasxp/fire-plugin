"""Perfis de exemplo em `fixtures/projetos/`, os mesmos que o harness usa."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from fnmatch import fnmatchcase
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1] / "skills/fire"
sys.path.insert(0, str(RAIZ / "scripts"))
import project  # noqa: E402

PROJETOS = Path(__file__).resolve().parent / "fixtures/projetos"

# Valores do demo-ios de antes do perfil, copiados de propósito: derivá-los do arquivo não provaria nada.
DEMO_IOS = {
    "profile": "fire-project/1",
    "name": "demo-ios",
    "repository": "~/Projetos/demo-ios",
    "worktree_prefix": "demo-ios-fire",
    "key": "PROJ-[0-9]+",
    "bug_branch": "fix",
    "feature_branch": "feat",
    "base": "main",
    "forbidden_bases": "develop",
    "platform": "ios-simulator",
    "xcodeproj": "DemoApp.xcodeproj",
    "test": "make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULATOR}'",
    "gate": "make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}' DDD_BASE_REF={BASE_SHA}",
    "test_pattern": "func test[A-Za-z0-9_]*|@Test([^A-Za-z0-9_]|$)",
    "test_paths": "*Tests*",
    "database_trigger": "realm",
    "handoff": "envio-externo --branch {BRANCH} --run {RUN_DIR}",
    "ontology": "yes",
    "teardown": 'make -C "{WORKTREE}" sim-gate-delete',
}
DEMO_IOS_PILHA = (
    "3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).\n"
    "4. A plataforma: modificador SwiftUI ou UIKit, Codable, restrição do banco, comportamento nativo do sistema."
)

DEMO_UIKIT = {
    "profile": "fire-project/1",
    "name": "demo-uikit",
    "repository": "~/Projetos/demo-uikit",
    "worktree_prefix": "demo-uikit-fire",
    "key": "PROJ-[0-9]+",
    "bug_branch": "fix",
    "feature_branch": "feature",
    "base": "main",
    "forbidden_bases": "develop",
    "platform": "ios-simulator",
    "xcodeproj": "DemoLegacy.xcodeproj",
    "test": "make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULATOR}'",
    "gate": "make verify-ddd test SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR},OS=26.5'",
    "test_pattern": "func test[A-Za-z0-9_]*",
    "test_paths": "*Tests*",
    "database_trigger": "realm",
    "handoff": "-",
    "teardown": "-",
    "execution_authorization": "contract",
}
DEMO_UIKIT_PILHA = (
    "3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).\n"
    "4. A plataforma: UIKit com Storyboard, Codable, restrição do banco, comportamento nativo do sistema."
)


DEMO_ANDROID = {
    "profile": "fire-project/1",
    "name": "demo-android",
    "repository": "~/Projetos/demo-android",
    "worktree_prefix": "demo-android-fire",
    "key": "PROJ-[0-9]+",
    "bug_branch": "fix",
    "feature_branch": "feat",
    "base": "master",
    "forbidden_bases": "develop",
    "platform": "jvm-gradle",
    "xcodeproj": "-",
    "test": "./gradlew <módulo>:testDebugUnitTest --tests <filtro> --rerun -PtestMetaspace=1g -PtestForks=3",
    "gate": "./gradlew assembleDebug app:testDebugUnitTest --rerun -PtestMetaspace=1g -PtestForks=3",
    "test_pattern": "^[[:space:]]*@Test",
    "test_paths": "*/src/test/*",
    "database_trigger": "room",
    "handoff": "-",
    "teardown": "-",
    "setup": 'printf \'sdk.dir=%s\\n\' "${ANDROID_HOME:?}" > "{WORKTREE}/local.properties"',
    "execution_authorization": "contract",
}
DEMO_ANDROID_PILHA = (
    "3. Kotlin 1.9 com jvmTarget 17, respeitando minSdk 26 (confira antes de usar API mais nova).\n"
    "4. A plataforma: Android com Compose e XML/dataBinding, Room (ORMLite legado), testes JUnit4 com mockk, "
    "Truth e Robolectric; commits no formato `<tipo>(<escopo>): <mensagem em português, imperativo, minúsculas> "
    "(PROJ-N)` de `.claude/rules/commits.md`."
)


def _perfis() -> list[Path]:
    return sorted(p for p in PROJETOS.glob("*.md") if p.name != "README.md")


class PerfisEntreguesTests(unittest.TestCase):
    def test_todo_perfil_valida(self):
        perfis = _perfis()
        self.assertTrue(perfis, "sem perfil de exemplo")
        for caminho in perfis:
            with self.subTest(perfil=caminho.stem):
                self.assertEqual(project.validar(project.carregar_perfil(caminho), caminho.stem), [])

    def test_caminhos_sensiveis_cobrem_login_banco_e_ci_sem_pegar_teste_nem_tela(self):
        java = "app/src/main/java/com/example/demo"
        casos = {
            "demo-ios": (("ci_scripts/post_clone.sh", "DemoApp/Auth/LoginService.swift",
                          "DemoApp/Persistence/Migrations/V2.swift"),
                         ("DemoAppTests/Auth/LoginServiceTests.swift", "DemoApp/Views/LoginView.swift")),
            "demo-uikit": (("ci_scripts/post_clone.sh", "DemoLegacy/AppDelegate.swift",
                            "DemoLegacy/Session/Session.swift"),
                           ("DemoLegacyTests/Session/SessionTests.swift",)),
            "demo-android": ((".github/workflows/ci.yml", f"{java}/database/migrations/Migration_1.kt",
                              f"{java}/security/Keys.kt"),
                             ("app/src/test/java/com/example/demo/database/migrations/Migration_1Test.kt",
                              f"{java}/fragments/HomeFragment.kt")),
        }
        for nome, (dentro, fora) in casos.items():
            globs = project.carregar(PROJETOS / f"{nome}.md")["sensitive_paths"].split(";")
            for caminho, esperado in [(c, True) for c in dentro] + [(c, False) for c in fora]:
                with self.subTest(projeto=nome, caminho=caminho):
                    self.assertEqual(any(fnmatchcase(caminho, g) for g in globs), esperado)

    def test_demo_ios_preserva_valores_de_antes(self):
        dados = project.carregar(PROJETOS / "demo-ios.md")
        pilha = dados.pop("pilha")
        self.assertNotIn(dados.pop("sensitive_paths"), ("", "-"))
        self.assertEqual(dados, DEMO_IOS)
        self.assertEqual(pilha, DEMO_IOS_PILHA)

    def test_demo_ios_simulador_vai_pelo_destino_documentado_do_makefile(self):
        """O Makefile trata SIMULATOR_DEVICE como modelo de aparelho: o simulador do Fire entra por SIM_DESTINATION."""
        dados = project.carregar(PROJETOS / "demo-ios.md")
        for campo, seletor in (("test", "id"), ("gate", "name")):
            destino = f"SIM_DESTINATION='platform=iOS Simulator,{seletor}={{SIMULATOR}}'"
            self.assertIn(destino, dados[campo])
            self.assertNotIn("SIMULATOR_DEVICE", dados[campo])

    def test_demo_ios_testes_padrao_conta_xctest_e_swift_testing(self):
        """A etapa 4 com o perfil: `func test…` (XCTest) e `@Test` (Swift Testing), sem helper nem comentário."""
        dados = project.carregar(PROJETOS / "demo-ios.md")
        arquivos = {
            "DemoAppTests/ATests.swift": "final class ATests: XCTestCase {\n    func testSoma() {}\n"
                                                "    func ajuda() {}\n}\n",
            "DemoAppTests/BTests.swift": "struct BTests {\n    @Test(\"título\") func soma() {}\n\n"
                                                "    @Test\n    func sozinho() {}\n\n"
                                                "    @Test(\n        \"parametrizado\",\n        arguments: [1, 2]\n"
                                                "    )\n    func parametrizado(_ x: Int) {}\n"
                                                "    @TestHelper func ajuda() {}\n}\n",
            "DemoApp/Fora.swift": "@Test func fora() {}\n",
        }
        with tempfile.TemporaryDirectory() as raiz:
            lista = self._git_grep(raiz, arquivos, dados)
        self.assertEqual(lista.returncode, 0, lista.stderr)
        achados = [linha.strip() for linha in lista.stdout.splitlines()]
        self.assertEqual(sorted(achados), sorted(["func testSoma", "@Test(", "@Test", "@Test("]), lista.stdout)

    @staticmethod
    def _git_grep(raiz, arquivos, dados):
        ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        for caminho, texto in arquivos.items():
            (Path(raiz) / caminho).parent.mkdir(parents=True, exist_ok=True)
            (Path(raiz) / caminho).write_text(texto)
        subprocess.run(["git", "-C", raiz, "init", "-q"], check=True, env=ambiente)
        subprocess.run(["git", "-C", raiz, "add", "."], check=True, env=ambiente)
        return subprocess.run(["git", "-C", raiz, "grep", "-h", "-o", "-E", dados["test_pattern"], "--",
                               dados["test_paths"]], capture_output=True, text=True, env=ambiente)

    def test_demo_uikit_segue_a_spec(self):
        dados = project.carregar(PROJETOS / "demo-uikit.md")
        pilha = dados.pop("pilha")
        self.assertNotIn(dados.pop("sensitive_paths"), ("", "-"))
        self.assertEqual(dados, DEMO_UIKIT)
        self.assertEqual(pilha, DEMO_UIKIT_PILHA)

    def test_simulador_do_fire_vai_pela_linha_de_comando(self):
        dados = project.carregar(PROJETOS / "demo-uikit.md")
        for campo in ("test", "gate"):
            self.assertIn(" SIM_DESTINATION='platform=iOS Simulator,", dados[campo])
            self.assertIn("{SIMULATOR}", dados[campo])
        self.assertIn(",OS=26.5'", dados["gate"])

    def test_demo_android_valido(self):
        caminho = PROJETOS / "demo-android.md"
        self.assertEqual(project.validar(project.carregar(caminho), "demo-android"), [])

    def test_demo_android_campos(self):
        dados = project.carregar(PROJETOS / "demo-android.md")
        self.assertEqual(dados["base"], "master")
        self.assertEqual(dados["forbidden_bases"], "develop")
        self.assertEqual(dados["platform"], "jvm-gradle")
        self.assertEqual(dados["handoff"], "-")
        self.assertEqual(dados["execution_authorization"], "contract")
        self.assertEqual(dados["gate"], "./gradlew assembleDebug app:testDebugUnitTest --rerun -PtestMetaspace=1g -PtestForks=3")
        self.assertTrue(dados["test"].endswith(" --rerun -PtestMetaspace=1g -PtestForks=3"), dados["test"])
        self.assertIn("{WORKTREE}", dados["setup"])
        pilha = dados.pop("pilha")
        self.assertNotIn(dados.pop("sensitive_paths"), ("", "-"))
        self.assertEqual(dados, DEMO_ANDROID)
        self.assertEqual(pilha, DEMO_ANDROID_PILHA)

    def test_demo_android_selecionado_pelo_nome(self):
        # com `name`, o cwd não é consultado: o teste não depende de ~/Projetos/demo-android existir
        with tempfile.TemporaryDirectory() as cwd:
            escolhido = project.selecionar(PROJETOS, cwd=Path(cwd), nome="demo-android")
        self.assertEqual(escolhido, PROJETOS / "demo-android.md")

    def test_demo_android_testes_padrao_conta_um_por_teste(self):
        """O comando da etapa 4 com o perfil: um item por `@Test`, Kotlin e Java, sem helper nem comentário."""
        dados = project.carregar(PROJETOS / "demo-android.md")
        arquivos = {
            "app/src/test/java/a/ATest.kt": "class ATest {\n    @Test\n    fun `soma dois`() {}\n\n"
                                            "    @Test\n    @Config(qualifiers = \"land\")\n    fun girado() {}\n\n"
                                            "    private fun ajuda(x: Int) = x\n    // @Test\n    /* @Test */\n}\n",
            "app/src/test/java/a/BTest.java": "class BTest {\n    @Test(expected = E.class)\n"
                                              "    public void testFalha() {}\n}\n",
            "app/src/main/java/a/A.kt": "@Test\nfun fora() {}\n",
        }
        ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        with tempfile.TemporaryDirectory() as raiz:
            for caminho, texto in arquivos.items():
                (Path(raiz) / caminho).parent.mkdir(parents=True, exist_ok=True)
                (Path(raiz) / caminho).write_text(texto)
            subprocess.run(["git", "-C", raiz, "init", "-q"], check=True, env=ambiente)
            subprocess.run(["git", "-C", raiz, "add", "."], check=True, env=ambiente)
            lista = subprocess.run(["git", "-C", raiz, "grep", "-h", "-o", "-E", dados["test_pattern"], "--",
                                    dados["test_paths"]], capture_output=True, text=True, env=ambiente)
        self.assertEqual(lista.returncode, 0, lista.stderr)
        self.assertEqual([linha.strip() for linha in lista.stdout.splitlines()], ["@Test"] * 3, lista.stdout)


if __name__ == "__main__":
    unittest.main()
