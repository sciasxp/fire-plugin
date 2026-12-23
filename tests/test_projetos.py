"""Perfis de projeto que a skill entrega em `projetos/` e a matriz que os lista."""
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
import perfil  # noqa: E402

PROJETOS = RAIZ / "projetos"
STATUS_PERMITIDOS = re.compile(r"suportado|em qualificação|planejado \(F\d\)")

# Valores do demo-ios de antes do perfil, copiados de propósito: derivá-los do arquivo não provaria nada.
DEMO_IOS = {
    "perfil": "fire-projeto/1",
    "nome": "demo-ios",
    "repositório": "~/Projetos/demo-ios",
    "prefixo_worktree": "demo-ios-fire",
    "chave": "PROJ-[0-9]+",
    "branch_bug": "fix",
    "branch_outros": "feat",
    "base_padrão": "main",
    "bases_proibidas": "develop",
    "plataforma": "ios-simulator",
    "xcodeproj": "DemoApp.xcodeproj",
    "teste_alvo": "make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULADOR}'",
    "gate_canônico": "make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULADOR}' DDD_BASE_REF={BASE_SHA}",
    "testes_padrão": "func test[A-Za-z0-9_]*|@Test([^A-Za-z0-9_]|$)",
    "testes_caminhos": "*Tests*",
    "gatilho_banco": "realm",
    "handoff": "envio-externo",
    "teardown_extra": 'make -C "{WORKTREE}" sim-gate-delete',
}
DEMO_IOS_PILHA = (
    "3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).\n"
    "4. A plataforma: modificador SwiftUI ou UIKit, Codable, restrição do banco, comportamento nativo do sistema."
)

DEMO_UIKIT = {
    "perfil": "fire-projeto/1",
    "nome": "demo-uikit",
    "repositório": "~/Projetos/demo-uikit",
    "prefixo_worktree": "demo-uikit-fire",
    "chave": "PROJ-[0-9]+",
    "branch_bug": "fix",
    "branch_outros": "feature",
    "base_padrão": "main",
    "bases_proibidas": "develop",
    "plataforma": "ios-simulator",
    "xcodeproj": "DemoLegacy.xcodeproj",
    "teste_alvo": "make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULADOR}'",
    "gate_canônico": "make verify-ddd test SIM_DESTINATION='platform=iOS Simulator,name={SIMULADOR},OS=26.5'",
    "testes_padrão": "func test[A-Za-z0-9_]*",
    "testes_caminhos": "*Tests*",
    "gatilho_banco": "realm",
    "handoff": "nenhum",
    "teardown_extra": "-",
    "autorizacao_execucao": "contrato",
}
DEMO_UIKIT_PILHA = (
    "3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).\n"
    "4. A plataforma: UIKit com Storyboard, Codable, restrição do banco, comportamento nativo do sistema."
)


DEMO_ANDROID = {
    "perfil": "fire-projeto/1",
    "nome": "demo-android",
    "repositório": "~/Projetos/demo-android",
    "prefixo_worktree": "demo-android-fire",
    "chave": "PROJ-[0-9]+",
    "branch_bug": "fix",
    "branch_outros": "feat",
    "base_padrão": "master",
    "bases_proibidas": "develop",
    "plataforma": "jvm-gradle",
    "xcodeproj": "-",
    "teste_alvo": "./gradlew <módulo>:testDebugUnitTest --tests <filtro> --rerun -PtestMetaspace=1g -PtestForks=3",
    "gate_canônico": "./gradlew assembleDebug app:testDebugUnitTest --rerun -PtestMetaspace=1g -PtestForks=3",
    "testes_padrão": "^[[:space:]]*@Test",
    "testes_caminhos": "*/src/test/*",
    "gatilho_banco": "room",
    "handoff": "nenhum",
    "teardown_extra": "-",
    "preparo_worktree": 'printf \'sdk.dir=%s\\n\' "${ANDROID_HOME:?}" > "{WORKTREE}/local.properties"',
    "autorizacao_execucao": "contrato",
}
DEMO_ANDROID_PILHA = (
    "3. Kotlin 1.9 com jvmTarget 17, respeitando minSdk 26 (confira antes de usar API mais nova).\n"
    "4. A plataforma: Android com Compose e XML/dataBinding, Room (ORMLite legado), testes JUnit4 com mockk, "
    "Truth e Robolectric; commits no formato `<tipo>(<escopo>): <mensagem em português, imperativo, minúsculas> "
    "(PROJ-N)` de `.claude/rules/commits.md`."
)


def _perfis() -> list[Path]:
    return sorted(p for p in PROJETOS.glob("*.md") if p.name != "README.md")


def _linhas_da_matriz() -> list[tuple[str, str, str]]:
    """Linhas `| projeto | status | evidência |` do README, sem o cabeçalho nem o separador."""
    linhas = []
    for linha in (PROJETOS / "README.md").read_text(encoding="utf-8").splitlines():
        if not linha.startswith("|"):
            continue
        celulas = tuple(c.strip() for c in linha.strip("|").split("|"))
        if celulas[0] == "Projeto" or set(celulas[0]) <= set("-: "):
            continue
        linhas.append(celulas)
    return linhas


class PerfisEntreguesTests(unittest.TestCase):
    def test_todo_perfil_da_skill_valida(self):
        perfis = _perfis()
        self.assertTrue(perfis, "projetos/ não tem nenhum perfil")
        for caminho in perfis:
            with self.subTest(perfil=caminho.stem):
                self.assertEqual(perfil.validar(perfil.carregar(caminho), caminho.stem), [])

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
            globs = perfil.carregar(PROJETOS / f"{nome}.md")["caminhos_sensíveis"].split(";")
            for caminho, esperado in [(c, True) for c in dentro] + [(c, False) for c in fora]:
                with self.subTest(projeto=nome, caminho=caminho):
                    self.assertEqual(any(fnmatchcase(caminho, g) for g in globs), esperado)

    def test_demo_ios_preserva_valores_de_antes(self):
        dados = perfil.carregar(PROJETOS / "demo-ios.md")
        pilha = dados.pop("pilha")
        self.assertEqual(dados.pop("handoff_pilha"), "-")
        self.assertNotIn(dados.pop("caminhos_sensíveis"), ("", "-"))
        self.assertEqual(dados, DEMO_IOS)
        self.assertEqual(pilha, DEMO_IOS_PILHA)

    def test_demo_ios_simulador_vai_pelo_destino_documentado_do_makefile(self):
        """O Makefile trata SIMULATOR_DEVICE como modelo de aparelho: o simulador do Fire entra por SIM_DESTINATION."""
        dados = perfil.carregar(PROJETOS / "demo-ios.md")
        for campo, seletor in (("teste_alvo", "id"), ("gate_canônico", "name")):
            destino = f"SIM_DESTINATION='platform=iOS Simulator,{seletor}={{SIMULADOR}}'"
            self.assertIn(destino, dados[campo])
            self.assertNotIn("SIMULATOR_DEVICE", dados[campo])

    def test_demo_ios_testes_padrao_conta_xctest_e_swift_testing(self):
        """A etapa 4 com o perfil: `func test…` (XCTest) e `@Test` (Swift Testing), sem helper nem comentário."""
        dados = perfil.carregar(PROJETOS / "demo-ios.md")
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
        return subprocess.run(["git", "-C", raiz, "grep", "-h", "-o", "-E", dados["testes_padrão"], "--",
                               dados["testes_caminhos"]], capture_output=True, text=True, env=ambiente)

    def test_demo_uikit_segue_a_spec(self):
        dados = perfil.carregar(PROJETOS / "demo-uikit.md")
        pilha = dados.pop("pilha")
        self.assertNotIn(dados.pop("caminhos_sensíveis"), ("", "-"))
        self.assertEqual(dados, DEMO_UIKIT)
        self.assertEqual(pilha, DEMO_UIKIT_PILHA)

    def test_simulador_do_fire_vai_pela_linha_de_comando(self):
        dados = perfil.carregar(PROJETOS / "demo-uikit.md")
        for campo in ("teste_alvo", "gate_canônico"):
            self.assertIn(" SIM_DESTINATION='platform=iOS Simulator,", dados[campo])
            self.assertIn("{SIMULADOR}", dados[campo])
        self.assertIn(",OS=26.5'", dados["gate_canônico"])

    def test_demo_android_valido(self):
        caminho = PROJETOS / "demo-android.md"
        self.assertEqual(perfil.validar(perfil.carregar(caminho), "demo-android"), [])

    def test_demo_android_campos(self):
        dados = perfil.carregar(PROJETOS / "demo-android.md")
        self.assertEqual(dados["base_padrão"], "master")
        self.assertEqual(dados["bases_proibidas"], "develop")
        self.assertEqual(dados["plataforma"], "jvm-gradle")
        self.assertEqual(dados["handoff"], "nenhum")
        self.assertEqual(dados["autorizacao_execucao"], "contrato")
        self.assertEqual(dados["gate_canônico"], "./gradlew assembleDebug app:testDebugUnitTest --rerun -PtestMetaspace=1g -PtestForks=3")
        self.assertTrue(dados["teste_alvo"].endswith(" --rerun -PtestMetaspace=1g -PtestForks=3"), dados["teste_alvo"])
        self.assertIn("{WORKTREE}", dados["preparo_worktree"])
        pilha = dados.pop("pilha")
        self.assertNotIn(dados.pop("caminhos_sensíveis"), ("", "-"))
        self.assertEqual(dados, DEMO_ANDROID)
        self.assertEqual(pilha, DEMO_ANDROID_PILHA)

    def test_demo_android_selecionado_pelo_nome(self):
        # com `nome`, o cwd não é consultado: o teste não depende de ~/Projetos/demo-android existir
        with tempfile.TemporaryDirectory() as cwd:
            escolhido = perfil.selecionar(PROJETOS, cwd=Path(cwd), nome="demo-android")
        self.assertEqual(escolhido, PROJETOS / "demo-android.md")

    def test_demo_android_testes_padrao_conta_um_por_teste(self):
        """O comando da etapa 4 com o perfil: um item por `@Test`, Kotlin e Java, sem helper nem comentário."""
        dados = perfil.carregar(PROJETOS / "demo-android.md")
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
            lista = subprocess.run(["git", "-C", raiz, "grep", "-h", "-o", "-E", dados["testes_padrão"], "--",
                                    dados["testes_caminhos"]], capture_output=True, text=True, env=ambiente)
        self.assertEqual(lista.returncode, 0, lista.stderr)
        self.assertEqual([linha.strip() for linha in lista.stdout.splitlines()], ["@Test"] * 3, lista.stdout)


class MatrizDeProjetosTests(unittest.TestCase):
    def test_matriz_cobre_os_perfis(self):
        linhas = _linhas_da_matriz()
        self.assertTrue(linhas, "o README não tem linhas na matriz")
        for projeto, status, _evidencia in linhas:
            with self.subTest(projeto=projeto):
                self.assertTrue(STATUS_PERMITIDOS.fullmatch(status), f"status inválido: {status!r}")
        projetos_da_matriz = [projeto for projeto, _, _ in linhas]
        self.assertEqual(len(projetos_da_matriz), len(set(projetos_da_matriz)), "projeto repetido na matriz")
        for caminho in _perfis():
            self.assertIn(caminho.stem, projetos_da_matriz, f"{caminho.stem} sem linha na matriz")

    def test_projeto_em_qualificacao_ou_suportado_tem_perfil(self):
        for projeto, status, _ in _linhas_da_matriz():
            if status in ("suportado", "em qualificação"):
                with self.subTest(projeto=projeto):
                    self.assertTrue((PROJETOS / f"{projeto}.md").is_file())

    def test_suportado_tem_evidencia(self):
        for projeto, status, evidencia in _linhas_da_matriz():
            if status == "suportado":
                with self.subTest(projeto=projeto):
                    self.assertNotIn(evidencia, ("", "-"))

if __name__ == "__main__":
    unittest.main()
