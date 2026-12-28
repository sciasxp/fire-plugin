"""Plataformas que a skill entrega em `plataformas/` e o validador do formato."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1] / "skills/fire"
sys.path.insert(0, str(RAIZ / "scripts"))
sys.path.insert(0, str(RAIZ.parents[1]))
import project  # noqa: E402
from tests.harness import fire_format as ff  # noqa: E402
from tests.harness import plataformas  # noqa: E402

PLATAFORMAS = project.PLATAFORMAS
IOS = PLATAFORMAS / "ios-simulator.md"


def _plataforma_valida(**sobrescritas: str | None) -> dict[str, str]:
    """Plataforma `nova` com os seis campos e as quatro seções; `chave=None` remove a chave."""
    dados = {
        "plataforma": "fire-plataforma/1",
        "id": "nova",
        "ferramentas": "xcodebuild;xcrun",
        "sonda": "xcrun simctl list devices",
        "placeholder": "{SIMULADOR}",
        "campos_do_perfil": "xcodeproj",
        "## Preflight": "Confirme as ferramentas.",
        "## Recursos": "Reserve o que a execução usa.",
        "## Teardown": "Remova só o que a execução criou.",
        "## Hosts": "- `claude-code`: ajuste do host.",
    }
    dados.update(sobrescritas)
    return {chave: valor for chave, valor in dados.items() if valor is not None}


class PlataformasTest(unittest.TestCase):
    def assertErroCita(self, erros: list[str], trecho: str):
        self.assertTrue(any(trecho in erro for erro in erros), f"nenhum erro cita {trecho!r}: {erros}")

    def test_plataformas_versionadas_sao_validas(self):
        arquivos = [p for p in PLATAFORMAS.glob("*.md") if p.name != "README.md"]
        self.assertIn("ios-simulator", [p.stem for p in arquivos])
        for arquivo in arquivos:
            self.assertEqual(project.validar_plataforma(project.carregar(arquivo), arquivo.stem), [])

    def test_ios_simulator_tem_o_texto_extraido(self):
        dados = project.carregar(IOS)
        self.assertEqual(dados["ferramentas"], "xcodebuild;xcrun")
        self.assertEqual(dados["sonda"], "xcrun simctl list devices")
        self.assertEqual(dados["placeholder"], "{SIMULADOR}")
        self.assertEqual(dados["campos_do_perfil"], "xcodeproj")
        for trecho in ("`iPhone 17`", "`FIRE_SIM_DEVICE`", "runtime iOS mais recente"):
            self.assertIn(trecho, dados["## Preflight"])
        for trecho in ("WorkspacePath=<worktree>/<xcodeproj>",
                       'xcrun simctl create "fire-<RUN_ID>" <tipo> <runtime-id>',
                       "`{SIMULADOR}` vale `fire-<RUN_ID>`", "- simulador: -"):
            self.assertIn(trecho, dados["## Recursos"])
        for trecho in ("~/Library/Developer/Xcode/DerivedData/", "xcrun simctl list devices --json",
                       "Se a worktree ficar, preserve também o DerivedData."):
            self.assertIn(trecho, dados["## Teardown"])

    def test_validacao_visual_e_secao_opcional_conhecida(self):
        for conteudo in (None, "Prove a tela por harness de teste."):
            with self.subTest(conteudo=conteudo):
                dados = _plataforma_valida(**{"## Validação visual": conteudo})
                self.assertEqual(project.validar_plataforma(dados, "nova"), [])
        erros = project.validar_plataforma(_plataforma_valida(**{"## Validacao": "x"}), "nova")
        self.assertErroCita(erros, "## Validacao: campo ou seção desconhecida")

    def test_testes_novos_e_secao_opcional_conhecida(self):
        for conteudo in (None, "Inclua o plano do gate em Arquivos."):
            with self.subTest(conteudo=conteudo):
                dados = _plataforma_valida(**{"## Testes novos": conteudo})
                self.assertEqual(project.validar_plataforma(dados, "nova"), [])

    def test_ios_simulator_declara_testes_novos(self):
        dados = project.carregar(PLATAFORMAS / "ios-simulator.md")
        self.assertIn("DemoAppFastTests.xctestplan", dados["## Testes novos"])
        self.assertEqual(project.validar_plataforma(dados, "ios-simulator"), [])

    def test_ios_simulator_declara_validacao_visual(self):
        dados = project.carregar(PLATAFORMAS / "ios-simulator.md")
        self.assertIn("harness de evidência", dados["## Validação visual"].replace("Harness", "harness"))
        self.assertEqual(project.validar_plataforma(dados, "ios-simulator"), [])

    def test_jvm_gradle_declara_validacao_visual(self):
        visual = project.carregar(PLATAFORMAS / "jvm-gradle.md")["## Validação visual"]
        for trecho in ("Harness de evidência", "@GraphicsMode(GraphicsMode.Mode.NATIVE)", "values-<idioma>",
                       "Nunca uma lista fixa", "setFontScale", "hasVisualOverflow", "getEllipsisCount",
                       "<run_dir>/evidence/rNN-", "git status --porcelain"):
            self.assertIn(trecho, visual)

    def test_jvm_gradle_declara_testes_novos(self):
        novos = project.carregar(PLATAFORMAS / "jvm-gradle.md")["## Testes novos"]
        for trecho in ("TEST-<FQN>.xml", 'skipped="0"', "evidence/"):
            self.assertIn(trecho, novos)

    def test_jvm_gradle_valida(self):
        arquivo = PLATAFORMAS / "jvm-gradle.md"
        dados = project.carregar(arquivo)
        self.assertEqual(project.validar_plataforma(dados, "jvm-gradle"), [])
        self.assertEqual(dados["ferramentas"], "java")
        self.assertEqual(dados["sonda"], "./gradlew -q help")
        self.assertEqual(dados["placeholder"], "-")
        self.assertEqual(dados["campos_do_perfil"], "-")

    def test_jvm_gradle_preflight_exige_saida_zero_e_registra_a_jvm(self):
        preflight = project.carregar(PLATAFORMAS / "jvm-gradle.md")["## Preflight"]
        self.assertIn(
            "Rode `java -version` e confirme saída 0 (no macOS, `/usr/bin/java` existe mesmo sem "
            "JDK) e registre em `## Notas` a linha `- <ISO> jvm: <primeira linha de java -version>; "
            "JAVA_HOME=<valor ou vazio>`.", preflight)
        self.assertIn("A compatibilidade com o Gradle do wrapper é verificada depois do preparo "
                      "(ver Recursos).", preflight)

    def test_jvm_gradle_recursos_usa_a_causa_do_gradle_na_proxima_acao(self):
        recursos = project.carregar(PLATAFORMAS / "jvm-gradle.md")["## Recursos"]
        self.assertIn("rode `./gradlew -q help` na worktree", recursos)
        self.assertIn(
            "com a primeira linha depois de `* What went wrong:` (ou, sem ela, a última linha de "
            "erro) em `próxima ação`", recursos)
        self.assertNotIn("com a última linha de erro em `próxima ação`", recursos)

    def test_jvm_gradle_hosts_pede_confirmar_o_wrapper_na_qualificacao(self):
        hosts = project.carregar(PLATAFORMAS / "jvm-gradle.md")["## Hosts"]
        self.assertIn(
            "- `claude-code`: a sonda repete o wrapper no ambiente do worker. Confirme que o Programador "
            "roda `./gradlew` sem prompt de permissão e com JDK compatível.", hosts)

    def test_jvm_gradle_sonda_usa_o_wrapper(self):
        self.assertEqual(project.carregar(PLATAFORMAS / "jvm-gradle.md")["sonda"], "./gradlew -q help")

    def test_jvm_gradle_reserva_emulador_sem_criar(self):
        modelo = plataformas.obter("jvm-gradle")
        self.assertEqual(modelo.campos_recurso, ("emulador",))
        self.assertEqual(modelo.campos(Path("/x")), {"emulador": "-"})
        self.assertEqual(modelo.criar("run", {}, {}), [])
        self.assertEqual(modelo.teardown(Path("/x"), "run", {}, True), [])
        self.assertEqual(modelo.auditar(Path("/x"), Path("/x/run"), {}, {}), [])

    def test_jvm_gradle_emulador_por_execucao(self):
        dados = project.carregar(PLATAFORMAS / "jvm-gradle.md")
        recursos, teardown, visual = dados["## Recursos"], dados["## Teardown"], dados["## Validação visual"]
        self.assertIn("- `- emulador: -`, até a criação.", recursos)
        self.assertIn("só quando alguma linha `- E<n>:` do contrato aprovado diz `no emulador`", recursos)
        self.assertIn("AVDMANAGER_OPTS=\"-Dcom.android.sdkmanager.toolsdir=$ANDROID_HOME/cmdline-tools/latest\" "
                      "avdmanager create avd -n \"fire-<RUN_ID>\"", recursos)
        self.assertIn("Grave `- emulador: fire-<RUN_ID> <pacote>` no manifesto", recursos)
        self.assertIn("avdmanager delete avd -n \"fire-<RUN_ID>\"", teardown)
        self.assertIn("Nome divergente ou falha na remoção preserva a AVD", teardown)
        self.assertIn("`adb -s <serial> emu avd name` responde `fire-<RUN_ID>`", visual)
        self.assertIn("Com `emulador: -` no manifesto, expectativa `no emulador` é `BLOCKED` no QA.", visual)
        self.assertNotIn("ainda não reserva emulador", visual)

    def test_jvm_gradle_nunca_para_daemons(self):
        texto = (PLATAFORMAS / "jvm-gradle.md").read_text()
        self.assertIn("Nunca rode `./gradlew --stop`", texto)
        self.assertIn("nem apague `~/.gradle`", texto)
        self.assertEqual(texto.count("--stop"), 1)

    def test_preflight_da_jvm_gradle_nomeia_a_ferramenta_ausente(self):
        with mock.patch.dict(os.environ, {"FIRE_FAKE_MISSING_TOOLS": "java"}):
            with self.assertRaisesRegex(ValueError, "^java indisponível$"):
                plataformas.obter("jvm-gradle").preflight()

    def test_valida_passa(self):
        self.assertEqual(project.validar_plataforma(_plataforma_valida(), "nova"), [])

    def test_esquema_errado_falha(self):
        erros = project.validar_plataforma(_plataforma_valida(plataforma="fire-plataforma/2"), "nova")
        self.assertEqual(len(erros), 1, erros)
        self.assertTrue(erros[0].startswith("plataforma:"), erros)

    def test_id_diferente_do_arquivo_falha(self):
        erros = project.validar_plataforma(_plataforma_valida(id="outra"), "nova")
        self.assertErroCita(erros, "id:")

    def test_id_fora_do_formato_falha(self):
        erros = project.validar_plataforma(_plataforma_valida(id="Nova"), "Nova")
        self.assertErroCita(erros, "id:")

    def test_sonda_com_metacaractere_falha(self):
        for sonda in ("xcrun simctl list devices; rm -rf ~", "xcrun | cat", "xcrun $(id)"):
            with self.subTest(sonda=sonda):
                erros = project.validar_plataforma(_plataforma_valida(sonda=sonda), "nova")
                self.assertTrue(any(e.startswith("sonda:") for e in erros), erros)

    def test_sonda_que_sai_da_worktree_falha(self):
        for sonda in ("./..", "./../gradlew -q help", "./x/../../gradlew"):
            with self.subTest(sonda=sonda):
                erros = project.validar_plataforma(_plataforma_valida(sonda=sonda), "nova")
                self.assertTrue(any(e.startswith("sonda:") for e in erros), erros)

    def test_sonda_fora_das_ferramentas_falha(self):
        erros = project.validar_plataforma(_plataforma_valida(sonda="bash -c x"), "nova")
        self.assertTrue(any(e.startswith("sonda:") for e in erros), erros)

    def test_ferramentas_vazias_falha(self):
        erros = project.validar_plataforma(_plataforma_valida(ferramentas=""), "nova")
        self.assertTrue(any(e.startswith("ferramentas:") for e in erros), erros)

    def test_ferramentas_mal_separadas_falham(self):
        for ferramentas in ("xcodebuild; xcrun", "xcodebuild;;xcrun", "xcodebuild;", "XcodeBuild"):
            with self.subTest(ferramentas=ferramentas):
                erros = project.validar_plataforma(_plataforma_valida(ferramentas=ferramentas), "nova")
                self.assertTrue(any(e.startswith("ferramentas:") for e in erros), erros)

    def test_campo_ausente_falha(self):
        for campo in ("plataforma", "id", "ferramentas", "sonda"):
            with self.subTest(campo=campo):
                erros = project.validar_plataforma(_plataforma_valida(**{campo: None}), "nova")
                self.assertIn(f"{campo}: campo ausente", erros)

    def test_campo_novo_ausente_falha(self):
        for campo in ("placeholder", "campos_do_perfil"):
            with self.subTest(campo=campo):
                self.assertIn(campo, project.CAMPOS_PLATAFORMA)
                erros = project.validar_plataforma(_plataforma_valida(**{campo: None}), "nova")
                self.assertEqual(erros, [f"{campo}: campo ausente"])

    def test_placeholder_valido_passa(self):
        for valor in ("-", "{SIMULADOR}", "{ALVO_X}"):
            with self.subTest(placeholder=valor):
                self.assertEqual(project.validar_plataforma(_plataforma_valida(placeholder=valor), "nova"), [])

    def test_placeholder_invalido_falha(self):
        for valor in ("SIMULADOR", "{WORKTREE}", "{simulador}", "{A} {B}", ""):
            with self.subTest(placeholder=valor):
                erros = project.validar_plataforma(_plataforma_valida(placeholder=valor), "nova")
                self.assertEqual(len(erros), 1, erros)
                self.assertTrue(erros[0].startswith("placeholder:"), erros)

    def test_campos_do_perfil_valido_passa(self):
        self.assertEqual(project.CAMPOS_DO_PERFIL_DE_PLATAFORMA, ("xcodeproj",))
        for valor in ("-", "xcodeproj"):
            with self.subTest(campos_do_perfil=valor):
                self.assertEqual(project.validar_plataforma(_plataforma_valida(campos_do_perfil=valor), "nova"), [])

    def test_campos_do_perfil_desconhecido_falha(self):
        for valor in ("teste_alvo", "xcodeproj;teste_alvo", "xcodeproj; xcodeproj", "-;xcodeproj", ""):
            with self.subTest(campos_do_perfil=valor):
                erros = project.validar_plataforma(_plataforma_valida(campos_do_perfil=valor), "nova")
                self.assertEqual(len(erros), 1, erros)
                self.assertTrue(erros[0].startswith("campos_do_perfil:"), erros)

    def test_secao_obrigatoria_ausente_falha(self):
        for secao in ("## Preflight", "## Recursos", "## Teardown"):
            with self.subTest(secao=secao):
                erros = project.validar_plataforma(_plataforma_valida(**{secao: None}), "nova")
                self.assertIn(f"{secao}: seção ausente ou vazia", erros)

    def test_secao_obrigatoria_vazia_falha(self):
        erros = project.validar_plataforma(_plataforma_valida(**{"## Teardown": ""}), "nova")
        self.assertIn("## Teardown: seção ausente ou vazia", erros)

    def test_hosts_e_opcional(self):
        self.assertEqual(project.validar_plataforma(_plataforma_valida(**{"## Hosts": None}), "nova"), [])

    def test_chave_desconhecida_falha(self):
        erros = project.validar_plataforma(_plataforma_valida(pilha="3. x"), "nova")
        self.assertIn("pilha: campo ou seção desconhecida", erros)
        erros = project.validar_plataforma(_plataforma_valida(**{"## Outra": "x"}), "nova")
        self.assertIn("## Outra: campo ou seção desconhecida", erros)

    def test_do_cenario_sem_campo_e_ios_simulator(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            self.assertEqual(plataformas.do_cenario(raiz), "ios-simulator")
            (raiz / "scenario.json").write_text(json.dumps({"id": "legado"}))
            self.assertEqual(plataformas.do_cenario(raiz), "ios-simulator")
            (raiz / "scenario.json").write_text(json.dumps({"id": "nova", "plataforma": "sintetica"}))
            self.assertEqual(plataformas.do_cenario(raiz), "sintetica")

    def test_obter_plataforma_desconhecida_levanta(self):
        with self.assertRaises(plataformas.PlataformaDesconhecida):
            plataformas.obter("inexistente")

    def test_campos_de_recurso_e_remocao_por_plataforma(self):
        self.assertEqual(plataformas.obter("ios-simulator").campos_recurso, ("deriveddata", "simulador"))
        for id_, campos in (("jvm-gradle", ("emulador",)), ("sintetica", ())):
            with self.subTest(plataforma=id_):
                modelo = plataformas.obter(id_)
                self.assertEqual(modelo.campos_recurso, campos)
                self.assertIsNone(modelo.remover_recurso({"simulador": "udid fire-x runtime"}))

    def test_manifesto_base_mais_recursos_cobre_o_ios(self):
        self.assertEqual(ff.ENVIRONMENT_BASE,
                         ("ticket", "execução", "ambiente", "repositório", "branch", "worktree", "teardown"))
        self.assertEqual(set(ff.ENVIRONMENT_BASE + plataformas.obter("ios-simulator").campos_recurso),
                         set(ff.ENVIRONMENT_FIELDS))

    def test_obter_usa_o_xcodeproj_do_perfil_so_quando_ele_existe(self):
        campos = lambda perfil: plataformas.obter("ios-simulator", perfil).campos(Path("/wt"))["deriveddata"]
        self.assertEqual(campos(None), "WorkspacePath=/wt/DemoApp.xcodeproj")
        self.assertEqual(campos({"xcodeproj": "-"}), "WorkspacePath=/wt/DemoApp.xcodeproj")
        self.assertEqual(campos({}), "WorkspacePath=/wt/DemoApp.xcodeproj")
        self.assertEqual(campos({"xcodeproj": "DemoLegacy.xcodeproj"}),
                         "WorkspacePath=/wt/DemoLegacy.xcodeproj")
        self.assertIsInstance(plataformas.obter("jvm-gradle", {"xcodeproj": "X.xcodeproj"}), plataformas.JvmGradle)

    def test_read_json_devolve_o_fallback_sem_arquivo_ou_com_json_invalido(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            self.assertEqual(ff.read_json(raiz / "ausente.json", {"a": 1}), {"a": 1})
            self.assertIsNone(ff.read_json(raiz / "ausente.json"))
            (raiz / "ruim.json").write_text("{")
            self.assertEqual(ff.read_json(raiz / "ruim.json", []), [])
            (raiz / "ok.json").write_text('{"b": 2}')
            self.assertEqual(ff.read_json(raiz / "ok.json", {}), {"b": 2})

    def test_sonda_de_cada_modelo_esta_nas_ferramentas(self):
        for id_, modelo in plataformas.REGISTRO.items():
            with self.subTest(plataforma=id_):
                self.assertTrue(modelo.sonda[0] in modelo.ferramentas or modelo.sonda[0].startswith("./"))

    def test_preflight_da_sintetica_nomeia_a_ferramenta_da_sonda(self):
        with mock.patch.dict(os.environ, {"FIRE_FAKE_MISSING_TOOLS": "true"}):
            with self.assertRaisesRegex(ValueError, "^true indisponível$"):
                plataformas.obter("sintetica").preflight()

    def test_modelo_do_harness_bate_com_o_arquivo_da_plataforma(self):
        for arquivo in (p for p in PLATAFORMAS.glob("*.md") if p.name != "README.md"):
            dados = project.carregar(arquivo)
            modelo = plataformas.obter(arquivo.stem)  # toda plataforma versionada tem modelo no harness
            self.assertEqual(modelo.sonda, tuple(dados["sonda"].split()))
            self.assertEqual(modelo.ferramentas, tuple(dados["ferramentas"].split(";")))
            self.assertEqual(modelo.placeholder, None if dados["placeholder"] == "-" else dados["placeholder"])


if __name__ == "__main__":
    unittest.main()
