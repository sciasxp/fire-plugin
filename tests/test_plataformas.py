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
from tests.harness import platforms  # noqa: E402

PLATFORMS = project.PLATFORMS
IOS = PLATFORMS / "ios-simulator.md"


def _plataforma_valida(**sobrescritas: str | None) -> dict[str, str]:
    """Plataforma `nova` com os seis campos e as quatro seções; `chave=None` remove a chave."""
    data = {
        "platform": "fire-platform/1",
        "id": "nova",
        "tools": "xcodebuild;xcrun",
        "probe": "xcrun simctl list devices",
        "placeholder": "{SIMULATOR}",
        "profile_fields": "xcodeproj",
        "## Preflight": "Confirme as ferramentas.",
        "## Resources": "Reserve o que a execução usa.",
        "## Teardown": "Remova só o que a execução criou.",
        "## Hosts": "- `claude-code`: ajuste do host.",
    }
    data.update(sobrescritas)
    return {key: value for key, value in data.items() if value is not None}


class PlataformasTest(unittest.TestCase):
    def assertErroCita(self, errors: list[str], excerpt: str):
        self.assertTrue(any(excerpt in error for error in errors), f"nenhum erro cita {excerpt!r}: {errors}")

    def test_plataformas_versionadas_sao_validas(self):
        files = [p for p in PLATFORMS.glob("*.md") if p.name != "README.md"]
        self.assertIn("ios-simulator", [p.stem for p in files])
        for file in files:
            self.assertEqual(project.validate_platform(project.load(file), file.stem), [])

    def test_ios_simulator_tem_o_texto_extraido(self):
        data = project.load(IOS)
        self.assertEqual(data["tools"], "xcodebuild;xcrun")
        self.assertEqual(data["probe"], "xcrun simctl list devices")
        self.assertEqual(data["placeholder"], "{SIMULATOR}")
        self.assertEqual(data["profile_fields"], "xcodeproj")
        for excerpt in ("`iPhone 17`", "`FIRE_SIM_DEVICE`", "runtime iOS mais recente"):
            self.assertIn(excerpt, data["## Preflight"])
        for excerpt in ("WorkspacePath=<worktree>/<xcodeproj>",
                       'xcrun simctl create "fire-<RUN_ID>" <tipo> <runtime-id>',
                       "`{SIMULATOR}` vale `fire-<RUN_ID>`", "- simulator: -"):
            self.assertIn(excerpt, data["## Resources"])
        for excerpt in ("~/Library/Developer/Xcode/DerivedData/", "xcrun simctl list devices --json",
                       "Se a worktree ficar, preserve também o DerivedData."):
            self.assertIn(excerpt, data["## Teardown"])

    def test_validacao_visual_e_secao_opcional_conhecida(self):
        for content in (None, "Prove a tela por harness de teste."):
            with self.subTest(content=content):
                data = _plataforma_valida(**{"## Visual validation": content})
                self.assertEqual(project.validate_platform(data, "nova"), [])
        errors = project.validate_platform(_plataforma_valida(**{"## Validacao": "x"}), "nova")
        self.assertErroCita(errors, "## Validacao: unknown field or section")

    def test_testes_novos_e_secao_opcional_conhecida(self):
        for content in (None, "Inclua o plano do gate em Arquivos."):
            with self.subTest(content=content):
                data = _plataforma_valida(**{"## New tests": content})
                self.assertEqual(project.validate_platform(data, "nova"), [])

    def test_ios_simulator_declara_testes_novos(self):
        data = project.load(PLATFORMS / "ios-simulator.md")
        self.assertIn("DemoAppFastTests.xctestplan", data["## New tests"])
        self.assertEqual(project.validate_platform(data, "ios-simulator"), [])

    def test_ios_simulator_declara_validacao_visual(self):
        data = project.load(PLATFORMS / "ios-simulator.md")
        self.assertIn("harness de evidência", data["## Visual validation"].replace("Harness", "harness"))
        self.assertEqual(project.validate_platform(data, "ios-simulator"), [])

    def test_jvm_gradle_declara_validacao_visual(self):
        visual = project.load(PLATFORMS / "jvm-gradle.md")["## Visual validation"]
        for excerpt in ("Harness de evidência", "@GraphicsMode(GraphicsMode.Mode.NATIVE)", "values-<idioma>",
                       "Nunca uma lista fixa", "setFontScale", "hasVisualOverflow", "getEllipsisCount",
                       "<run_dir>/evidence/rNN-", "git status --porcelain"):
            self.assertIn(excerpt, visual)

    def test_jvm_gradle_declara_testes_novos(self):
        new_items = project.load(PLATFORMS / "jvm-gradle.md")["## New tests"]
        for excerpt in ("TEST-<FQN>.xml", 'skipped="0"', "evidence/"):
            self.assertIn(excerpt, new_items)

    def test_jvm_gradle_valida(self):
        file = PLATFORMS / "jvm-gradle.md"
        data = project.load(file)
        self.assertEqual(project.validate_platform(data, "jvm-gradle"), [])
        self.assertEqual(data["tools"], "java")
        self.assertEqual(data["probe"], "./gradlew -q help")
        self.assertEqual(data["placeholder"], "-")
        self.assertEqual(data["profile_fields"], "-")

    def test_jvm_gradle_preflight_exige_saida_zero_e_registra_a_jvm(self):
        preflight = project.load(PLATFORMS / "jvm-gradle.md")["## Preflight"]
        self.assertIn(
            "Rode `java -version` e confirme saída 0 (no macOS, `/usr/bin/java` existe mesmo sem "
            "JDK) e registre em `## Notes` a linha `- <ISO> jvm: <primeira linha de java -version>; "
            "JAVA_HOME=<valor ou vazio>`.", preflight)
        self.assertIn("A compatibilidade com o Gradle do wrapper é verificada depois do preparo "
                      "(ver Recursos).", preflight)

    def test_jvm_gradle_recursos_usa_a_causa_do_gradle_na_proxima_acao(self):
        recursos = project.load(PLATFORMS / "jvm-gradle.md")["## Resources"]
        self.assertIn("rode `./gradlew -q help` na worktree", recursos)
        self.assertIn(
            "com a primeira linha depois de `* What went wrong:` (ou, sem ela, a última linha de "
            "erro) em `next action`", recursos)
        self.assertNotIn("com a última linha de erro em `next action`", recursos)

    def test_jvm_gradle_hosts_pede_confirmar_o_wrapper_na_qualificacao(self):
        hosts = project.load(PLATFORMS / "jvm-gradle.md")["## Hosts"]
        self.assertIn(
            "- `claude-code`: a sonda repete o wrapper no ambiente do worker. Confirme que o Developer "
            "roda `./gradlew` sem prompt de permissão e com JDK compatível.", hosts)

    def test_jvm_gradle_sonda_usa_o_wrapper(self):
        self.assertEqual(project.load(PLATFORMS / "jvm-gradle.md")["probe"], "./gradlew -q help")

    def test_jvm_gradle_reserva_emulador_sem_criar(self):
        template = platforms.obter("jvm-gradle")
        self.assertEqual(template.campos_recurso, ("emulator",))
        self.assertEqual(template.fields(Path("/x")), {"emulator": "-"})
        self.assertEqual(template.criar("run", {}, {}), [])
        self.assertEqual(template.teardown(Path("/x"), "run", {}, True), [])
        self.assertEqual(template.auditar(Path("/x"), Path("/x/run"), {}, {}), [])

    def test_jvm_gradle_emulador_por_execucao(self):
        data = project.load(PLATFORMS / "jvm-gradle.md")
        recursos, teardown, visual = data["## Resources"], data["## Teardown"], data["## Visual validation"]
        self.assertIn("- `- emulator: -`, até a criação.", recursos)
        self.assertIn("só quando alguma linha `- E<n>:` do contrato aprovado diz `no emulador`", recursos)
        self.assertIn("AVDMANAGER_OPTS=\"-Dcom.android.sdkmanager.toolsdir=$ANDROID_HOME/cmdline-tools/latest\" "
                      "avdmanager create avd -n \"fire-<RUN_ID>\"", recursos)
        self.assertIn("Grave `- emulator: fire-<RUN_ID> <pacote>` no manifesto", recursos)
        self.assertIn("avdmanager delete avd -n \"fire-<RUN_ID>\"", teardown)
        self.assertIn("Nome divergente ou falha na remoção preserva a AVD", teardown)
        self.assertIn("`adb -s <serial> emu avd name` responde `fire-<RUN_ID>`", visual)
        self.assertIn("Com `emulator: -` no manifesto, expectativa `no emulador` é `BLOCKED` no QA.", visual)
        self.assertNotIn("ainda não reserva emulador", visual)

    def test_jvm_gradle_nunca_para_daemons(self):
        text = (PLATFORMS / "jvm-gradle.md").read_text()
        self.assertIn("Nunca rode `./gradlew --stop`", text)
        self.assertIn("nem apague `~/.gradle`", text)
        self.assertEqual(text.count("--stop"), 1)

    def test_preflight_da_jvm_gradle_nomeia_a_ferramenta_ausente(self):
        with mock.patch.dict(os.environ, {"FIRE_FAKE_MISSING_TOOLS": "java"}):
            with self.assertRaisesRegex(ValueError, "^java indisponível$"):
                platforms.obter("jvm-gradle").preflight()

    def test_valida_passa(self):
        self.assertEqual(project.validate_platform(_plataforma_valida(), "nova"), [])

    def test_esquema_errado_falha(self):
        errors = project.validate_platform(_plataforma_valida(platform="fire-plataforma/2"), "nova")
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("platform:"), errors)

    def test_id_diferente_do_arquivo_falha(self):
        errors = project.validate_platform(_plataforma_valida(id="outra"), "nova")
        self.assertErroCita(errors, "id:")

    def test_id_fora_do_formato_falha(self):
        errors = project.validate_platform(_plataforma_valida(id="Nova"), "Nova")
        self.assertErroCita(errors, "id:")

    def test_sonda_com_metacaractere_falha(self):
        for probe in ("xcrun simctl list devices; rm -rf ~", "xcrun | cat", "xcrun $(id)"):
            with self.subTest(probe=probe):
                errors = project.validate_platform(_plataforma_valida(probe=probe), "nova")
                self.assertTrue(any(e.startswith("probe:") for e in errors), errors)

    def test_sonda_que_sai_da_worktree_falha(self):
        for probe in ("./..", "./../gradlew -q help", "./x/../../gradlew"):
            with self.subTest(probe=probe):
                errors = project.validate_platform(_plataforma_valida(probe=probe), "nova")
                self.assertTrue(any(e.startswith("probe:") for e in errors), errors)

    def test_sonda_fora_das_ferramentas_falha(self):
        errors = project.validate_platform(_plataforma_valida(probe="bash -c x"), "nova")
        self.assertTrue(any(e.startswith("probe:") for e in errors), errors)

    def test_ferramentas_vazias_falha(self):
        errors = project.validate_platform(_plataforma_valida(tools=""), "nova")
        self.assertTrue(any(e.startswith("tools:") for e in errors), errors)

    def test_ferramentas_mal_separadas_falham(self):
        for ferramentas in ("xcodebuild; xcrun", "xcodebuild;;xcrun", "xcodebuild;", "XcodeBuild"):
            with self.subTest(ferramentas=ferramentas):
                errors = project.validate_platform(_plataforma_valida(tools=ferramentas), "nova")
                self.assertTrue(any(e.startswith("tools:") for e in errors), errors)

    def test_campo_ausente_falha(self):
        for field in ("platform", "id", "tools", "probe"):
            with self.subTest(field=field):
                errors = project.validate_platform(_plataforma_valida(**{field: None}), "nova")
                self.assertIn(f"{field}: missing field", errors)

    def test_campo_novo_ausente_falha(self):
        for field in ("placeholder", "profile_fields"):
            with self.subTest(field=field):
                self.assertIn(field, project.PLATFORM_FIELDS)
                errors = project.validate_platform(_plataforma_valida(**{field: None}), "nova")
                self.assertEqual(errors, [f"{field}: missing field"])

    def test_placeholder_valido_passa(self):
        for value in ("-", "{SIMULATOR}", "{ALVO_X}"):
            with self.subTest(placeholder=value):
                self.assertEqual(project.validate_platform(_plataforma_valida(placeholder=value), "nova"), [])

    def test_placeholder_invalido_falha(self):
        for value in ("SIMULADOR", "{WORKTREE}", "{simulador}", "{A} {B}", ""):
            with self.subTest(placeholder=value):
                errors = project.validate_platform(_plataforma_valida(placeholder=value), "nova")
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].startswith("placeholder:"), errors)

    def test_campos_do_perfil_valido_passa(self):
        self.assertEqual(project.PLATFORM_PROFILE_FIELDS, ("xcodeproj",))
        for value in ("-", "xcodeproj"):
            with self.subTest(campos_do_perfil=value):
                self.assertEqual(project.validate_platform(_plataforma_valida(profile_fields=value), "nova"), [])

    def test_campos_do_perfil_desconhecido_falha(self):
        for value in ("test", "xcodeproj;test", "xcodeproj; xcodeproj", "-;xcodeproj", ""):
            with self.subTest(campos_do_perfil=value):
                errors = project.validate_platform(_plataforma_valida(profile_fields=value), "nova")
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].startswith("profile_fields:"), errors)

    def test_secao_obrigatoria_ausente_falha(self):
        for section in ("## Preflight", "## Resources", "## Teardown"):
            with self.subTest(section=section):
                errors = project.validate_platform(_plataforma_valida(**{section: None}), "nova")
                self.assertIn(f"{section}: missing or empty section", errors)

    def test_secao_obrigatoria_vazia_falha(self):
        errors = project.validate_platform(_plataforma_valida(**{"## Teardown": ""}), "nova")
        self.assertIn("## Teardown: missing or empty section", errors)

    def test_hosts_e_opcional(self):
        self.assertEqual(project.validate_platform(_plataforma_valida(**{"## Hosts": None}), "nova"), [])

    def test_chave_desconhecida_falha(self):
        errors = project.validate_platform(_plataforma_valida(stack="3. x"), "nova")
        self.assertIn("stack: unknown field or section", errors)
        errors = project.validate_platform(_plataforma_valida(**{"## Outra": "x"}), "nova")
        self.assertIn("## Outra: unknown field or section", errors)

    def test_do_cenario_sem_campo_e_ios_simulator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(platforms.do_cenario(root), "ios-simulator")
            (root / "scenario.json").write_text(json.dumps({"id": "legado"}))
            self.assertEqual(platforms.do_cenario(root), "ios-simulator")
            (root / "scenario.json").write_text(json.dumps({"id": "nova", "platform": "sintetica"}))
            self.assertEqual(platforms.do_cenario(root), "sintetica")

    def test_obter_plataforma_desconhecida_levanta(self):
        with self.assertRaises(platforms.PlataformaDesconhecida):
            platforms.obter("inexistente")

    def test_campos_de_recurso_e_remocao_por_plataforma(self):
        self.assertEqual(platforms.obter("ios-simulator").campos_recurso, ("deriveddata", "simulator"))
        for id_, fields in (("jvm-gradle", ("emulator",)), ("sintetica", ())):
            with self.subTest(platform=id_):
                template = platforms.obter(id_)
                self.assertEqual(template.campos_recurso, fields)
                self.assertIsNone(template.remover_recurso({"simulator": "udid fire-x runtime"}))

    def test_manifesto_base_mais_recursos_cobre_o_ios(self):
        self.assertEqual(ff.ENVIRONMENT_BASE,
                         ("ticket", "run", "environment", "repository", "branch", "worktree", "teardown"))
        self.assertEqual(set(ff.ENVIRONMENT_BASE + platforms.obter("ios-simulator").campos_recurso),
                         set(ff.ENVIRONMENT_FIELDS))

    def test_obter_usa_o_xcodeproj_do_perfil_so_quando_ele_existe(self):
        fields = lambda profile: platforms.obter("ios-simulator", profile).fields(Path("/wt"))["deriveddata"]
        self.assertEqual(fields(None), "WorkspacePath=/wt/DemoApp.xcodeproj")
        self.assertEqual(fields({"xcodeproj": "-"}), "WorkspacePath=/wt/DemoApp.xcodeproj")
        self.assertEqual(fields({}), "WorkspacePath=/wt/DemoApp.xcodeproj")
        self.assertEqual(fields({"xcodeproj": "DemoLegacy.xcodeproj"}),
                         "WorkspacePath=/wt/DemoLegacy.xcodeproj")
        self.assertIsInstance(platforms.obter("jvm-gradle", {"xcodeproj": "X.xcodeproj"}), platforms.JvmGradle)

    def test_read_json_devolve_o_fallback_sem_arquivo_ou_com_json_invalido(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(ff.read_json(root / "ausente.json", {"a": 1}), {"a": 1})
            self.assertIsNone(ff.read_json(root / "ausente.json"))
            (root / "ruim.json").write_text("{")
            self.assertEqual(ff.read_json(root / "ruim.json", []), [])
            (root / "ok.json").write_text('{"b": 2}')
            self.assertEqual(ff.read_json(root / "ok.json", {}), {"b": 2})

    def test_sonda_de_cada_modelo_esta_nas_ferramentas(self):
        for id_, template in platforms.REGISTRO.items():
            with self.subTest(platform=id_):
                self.assertTrue(template.probe[0] in template.ferramentas or template.probe[0].startswith("./"))

    def test_preflight_da_sintetica_nomeia_a_ferramenta_da_sonda(self):
        with mock.patch.dict(os.environ, {"FIRE_FAKE_MISSING_TOOLS": "true"}):
            with self.assertRaisesRegex(ValueError, "^true indisponível$"):
                platforms.obter("sintetica").preflight()

    def test_modelo_do_harness_bate_com_o_arquivo_da_plataforma(self):
        for file in (p for p in PLATFORMS.glob("*.md") if p.name != "README.md"):
            data = project.load(file)
            template = platforms.obter(file.stem)  # toda plataforma versionada tem modelo no harness
            self.assertEqual(template.probe, tuple(data["probe"].split()))
            self.assertEqual(template.ferramentas, tuple(data["tools"].split(";")))
            self.assertEqual(template.placeholder, None if data["placeholder"] == "-" else data["placeholder"])


if __name__ == "__main__":
    unittest.main()
