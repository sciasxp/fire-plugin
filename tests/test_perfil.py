"""Perfil de projeto do Fire: carga, validação, seleção, aprovação e cópia congelada."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import project  # noqa: E402

SCRIPT = SCRIPTS / "project.py"

# variáveis que fazem o git responder por outro repositório que não o de `-C`
GIT_ENVIRONMENT = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

CAMPOS_VALIDOS = {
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
    "test": "make <alvo> SIMULATOR_DEVICE={SIMULATOR}",
    "gate": "make verify SIMULATOR_DEVICE={SIMULATOR}",
    "test_pattern": "func test[A-Za-z0-9_]*",
    "test_paths": "*Tests*",
    "database_trigger": "realm",
    "handoff": "enviar {BRANCH}",
    "teardown": 'make -C "{WORKTREE}" sim-gate-delete',
}
_LISTA_COM_VALOR_VAZIO = (
    "key, forbidden_bases, handoff, teardown, xcodeproj, setup, execution_authorization, "
    "sensitive_paths, red, command_wrapper, knowledge, knowledge_command e ontology")
PILHA_VALIDA = (
    "3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).\n"
    "4. A plataforma: modificador SwiftUI ou UIKit, Codable, restrição do banco, comportamento nativo do sistema."
)


_PLATAFORMA_VALIDA = """# Platform {id}

- platform: fire-platform/1
- id: {id}
- tools: xcodebuild;xcrun
- probe: xcrun simctl list devices
- placeholder: {placeholder}
- profile_fields: {fields}

## Preflight

Confirme as ferramentas.

## Resources

Reserve o que a execução usa.

## Teardown

Remova só o que a execução criou.
"""


def _texto_plataforma(id: str, placeholder: str = "{SIMULATOR}", fields: str = "xcodeproj") -> str:
    """Plataforma de fixture; o padrão é o contrato do ios-simulator."""
    return _PLATAFORMA_VALIDA.format(id=id, placeholder=placeholder, fields=fields)


def _perfil_valido(stack: str = PILHA_VALIDA, **sobrescritas: str | None) -> str:
    """Texto do perfil do demo-ios; `campo=None` remove o campo, `campo="x"` troca o valor."""
    fields = {**CAMPOS_VALIDOS, **sobrescritas}
    lines = [f"- {name}: {value}" for name, value in fields.items() if value is not None]
    return "# Project demo-ios\n" + "\n".join(lines) + "\n\n## Stack\n" + stack + "\n"


def _com_linha(text: str, line: str) -> str:
    """Insere `linha` ao fim dos campos, antes da seção `## Stack`."""
    return text.replace("\n\n## Stack", f"\n{line}\n\n## Stack")


class PerfilTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _gravar(self, text: str, name: str = "demo-ios") -> Path:
        path = Path(self.tmp.name) / f"{name}.md"
        path.write_text(text, encoding="utf-8")
        return path

    def _erros(self, text: str, name: str = "demo-ios") -> list[str]:
        return project.validate(project.load(self._gravar(text, name)), name)

    def assertErroCita(self, errors: list[str], excerpt: str):
        self.assertTrue(any(excerpt in error for error in errors), f"nenhum erro cita {excerpt!r}: {errors}")

    def test_perfil_valido_nao_tem_erros(self):
        self.assertEqual(self._erros(_perfil_valido()), [])

    def test_carregar_devolve_os_18_campos_e_a_pilha(self):
        data = project.load(self._gravar(_perfil_valido()))
        self.assertEqual(len(project.FIELDS), 18)
        self.assertEqual({k: data[k] for k in project.FIELDS}, CAMPOS_VALIDOS)
        self.assertEqual(data["stack"], PILHA_VALIDA)
        self.assertEqual(set(data), {*project.FIELDS, "stack"})

    def test_crase_envolvendo_o_valor_inteiro_e_removida_e_asteriscos_sao_literais(self):
        text = _perfil_valido(bug_branch="`fix`", test_paths="*Tests*")
        data = project.load(self._gravar(text))
        self.assertEqual(data["bug_branch"], "fix")
        self.assertEqual(data["test_paths"], "*Tests*")
        self.assertEqual(project.validate(data, "demo-ios"), [])

    def test_crase_no_meio_do_valor_e_preservada(self):
        data = project.load(self._gravar(_perfil_valido(test_pattern="`a` e `b`")))
        self.assertEqual(data["test_pattern"], "`a` e `b`")

    def test_campo_desconhecido_falha(self):
        errors = self._erros(_com_linha(_perfil_valido(), "- base_padrao: main"))
        self.assertErroCita(errors, "base_padrao")

    def test_secao_desconhecida_falha(self):
        errors = self._erros(_perfil_valido() + "\n## Outra\nalgo\n")
        self.assertErroCita(errors, "Outra")

    def test_campo_ausente_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(base=None)), "base")

    def test_pilha_ausente_falha(self):
        text = _perfil_valido().split("\n## Stack")[0]
        self.assertErroCita(self._erros(text), "stack")

    def test_duplicata_conflitante_falha(self):
        conflitante = _com_linha(_perfil_valido(), "- base: master")
        with self.assertRaises(project.InvalidProfile):
            project.load(self._gravar(conflitante))

    def test_duplicata_igual_vale_uma_vez(self):
        igual = _com_linha(_perfil_valido(), "- base: main")
        self.assertEqual(self._erros(igual), [])

    def test_nome_difere_do_arquivo_falha(self):
        errors = self._erros(_perfil_valido(), name="outro-nome")
        self.assertErroCita(errors, "name")

    def test_nome_com_maiuscula_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(name="iOS"), name="iOS"), "name")

    def test_perfil_com_versao_diferente_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(profile="fire-projeto/2")), "profile")

    def test_repositorio_relativo_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(repository="Projetos/demo-ios")), "repository")

    def test_repositorio_absoluto_passa(self):
        self.assertEqual(self._erros(_perfil_valido(repository="/srv/demo-ios")), [])

    def test_placeholders(self):
        self.assertErroCita(self._erros(_perfil_valido(gate="make verify")), "gate")
        self.assertErroCita(self._erros(_perfil_valido(test="make test")), "test")
        self.assertErroCita(self._erros(_perfil_valido(teardown="make x")), "teardown")
        self.assertErroCita(self._erros(_perfil_valido(handoff="{OUTRO}")), "{OUTRO}")
        self.assertErroCita(
            self._erros(_perfil_valido(gate="make verify {SIMULATOR} {OUTRO}")), "{OUTRO}")
        self.assertEqual(self._erros(_perfil_valido(teardown="-")), [])

    def test_quantificador_de_regex_nao_e_placeholder(self):
        self.assertEqual(self._erros(_perfil_valido(key="PROJ-[0-9]{3}")), [])

    def test_base_padrao_invalida_falha(self):
        for invalida in ("-", "origin/..", "feat x"):
            with self.subTest(invalida):
                errors = self._erros(_perfil_valido(base=invalida, forbidden_bases="-"))
                self.assertErroCita(errors, "base")

    def test_base_proibida_igual_a_padrao_falha(self):
        errors = self._erros(_perfil_valido(forbidden_bases="develop;main"))
        self.assertErroCita(errors, "forbidden_bases")

    def test_bases_proibidas_aceita_traco_e_lista(self):
        self.assertEqual(self._erros(_perfil_valido(forbidden_bases="-")), [])
        self.assertEqual(self._erros(_perfil_valido(forbidden_bases="develop;release")), [])

    def test_bases_proibidas_com_espaco_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(forbidden_bases="develop; release")), "forbidden_bases")

    def test_gatilho_banco_nao_colide_com_gatilho_fixo(self):
        for fixo in ("sync", "security", "cross-module", "ontology", "human"):
            with self.subTest(fixo):
                self.assertErroCita(self._erros(_perfil_valido(database_trigger=fixo)), "database_trigger")

    def test_gatilho_banco_so_minusculas(self):
        self.assertErroCita(self._erros(_perfil_valido(database_trigger="Realm")), "database_trigger")

    def test_plataforma_fora_do_formato_falha(self):
        for value in ("Android", "../projetos/x", "ios simulator"):
            with self.subTest(platform=value):
                errors = self._erros(_perfil_valido(platform=value))
                self.assertTrue(any(e.startswith("platform:") for e in errors), errors)

    def test_plataforma_inexistente_falha(self):
        errors = self._erros(_perfil_valido(platform="ios-simulador"))
        self.assertTrue(any(e.startswith("platform:") and "ios-simulador.md" in e for e in errors), errors)

    def _pasta_de_plataformas(self, name: str, text: str) -> Path:
        folder = Path(self.tmp.name) / "plataformas"
        folder.mkdir(exist_ok=True)
        (folder / f"{name}.md").write_text(text, encoding="utf-8")
        return folder

    def test_plataforma_invalida_falha(self):
        folder = self._pasta_de_plataformas("ios-simulator", _texto_plataforma("ios-simulator").replace(
            "- probe: xcrun simctl list devices", "- probe: bash -c x"))
        data = project.load(self._gravar(_perfil_valido()))
        errors = project.validate(data, "demo-ios", platforms=folder)
        self.assertTrue(any(e.startswith("platform:") and "is invalid" in e and "probe:" in e for e in errors), errors)

    def test_plataforma_ilegivel_vira_plataforma_invalida(self):
        folder = self._pasta_de_plataformas("ios-simulator", "linha solta\n")
        data = project.load(self._gravar(_perfil_valido()))
        errors = project.validate(data, "demo-ios", platforms=folder)
        self.assertTrue(any(e.startswith("platform:") and "is invalid" in e for e in errors), errors)

    def test_plataforma_valida_em_outra_pasta_passa(self):
        folder = self._pasta_de_plataformas("nova", _texto_plataforma("nova"))
        data = project.load(self._gravar(_perfil_valido(platform="nova")))
        self.assertEqual(project.validate(data, "demo-ios", platforms=folder), [])

    def _erros_com(self, platform: str, texto_plataforma: str, **fields: str | None) -> list[str]:
        """Erros de um perfil que aponta para `platform`, definida por `texto_plataforma` numa pasta própria."""
        folder = self._pasta_de_plataformas(platform, texto_plataforma)
        data = project.load(self._gravar(_perfil_valido(platform=platform, **fields)))
        return project.validate(data, "demo-ios", platforms=folder)

    def test_campos_opcionais_ausentes_valem(self):
        self.assertEqual(project.OPTIONAL_FIELDS, ("setup", "execution_authorization", "sensitive_paths",
                                                    "red", "command_wrapper", "knowledge", "knowledge_command",
                                                    "ontology"))
        self.assertTrue(set(project.OPTIONAL_FIELDS).isdisjoint(CAMPOS_VALIDOS))
        self.assertEqual(self._erros(_perfil_valido()), [])

    def test_campos_opcionais_aceitam_traco(self):
        self.assertEqual(self._erros(_perfil_valido(setup="-", execution_authorization="-")), [])

    def test_preparo_com_worktree_vale(self):
        self.assertEqual(self._erros(_perfil_valido(setup='echo x > "{WORKTREE}/local.properties"')), [])

    def test_preparo_sem_worktree_falha(self):
        errors = self._erros(_perfil_valido(setup="echo x"))
        self.assertEqual(errors, ["setup: must be '-' or contain {WORKTREE}"])

    def test_preparo_vazio_falha(self):
        errors = self._erros(_perfil_valido(setup=""))
        self.assertEqual(errors, ["setup: must be '-' or contain {WORKTREE}"])

    def test_autorizacao_valor_invalido_falha(self):
        errors = self._erros(_perfil_valido(execution_authorization="yes"))
        self.assertEqual(errors, ["execution_authorization: must be '-' or contract"])

    def test_autorizacao_contrato_valida(self):
        self.assertEqual(self._erros(_perfil_valido(execution_authorization="contract")), [])


    def test_caminhos_sensiveis_aceita_globs_ou_traco(self):
        for value in ("-", ".gitlab-ci.yml", "App/New Login/*;*.entitlements"):
            with self.subTest(value):
                self.assertEqual(self._erros(_perfil_valido(**{"sensitive_paths": value})), [])

    def test_caminhos_sensiveis_invalido_falha(self):
        rule = "sensitive_paths: must be '-' or globs relative to the repository separated by ';'"
        for value in ("", "a;;b", "/abs/*", "a; b", "a;-"):
            with self.subTest(value):
                self.assertEqual(self._erros(_perfil_valido(**{"sensitive_paths": value})), [rule])

    def test_vermelho_aceita_traco_ou_verificar(self):
        for value in ("-", "verify"):
            with self.subTest(value):
                self.assertEqual(self._erros(_perfil_valido(red=value)), [])
        for value in ("yes", "Verify", ""):
            with self.subTest(value):
                self.assertEqual(self._erros(_perfil_valido(red=value)), ["red: must be '-' or verify"])

    def test_placeholder_desconhecido_vale_tambem_nos_campos_opcionais(self):
        errors = self._erros(_perfil_valido(setup='x "{WORKTREE}" {OUTRO}'))
        self.assertErroCita(errors, "setup: unknown placeholder {OUTRO}")

    def test_preparo_nao_aceita_o_placeholder_da_plataforma(self):
        errors = self._erros(_perfil_valido(setup='echo {SIMULATOR} > "{WORKTREE}/x"'))
        self.assertEqual(
            errors, ["setup: unknown placeholder {SIMULATOR} (accepted: {WORKTREE})"])

    def test_preparo_aceita_expansao_de_shell_com_chaves(self):
        preparo = 'printf x > "{WORKTREE}/a" && echo "${ANDROID_HOME}"'
        self.assertEqual(self._erros(_perfil_valido(setup=preparo)), [])

    def test_plataforma_sem_placeholder_rejeita_simulador(self):
        errors = self._erros_com("sem-marcador", _texto_plataforma("sem-marcador", placeholder="-", fields="-"),
                                xcodeproj="-", test="make test", gate="make verify {SIMULATOR}")
        self.assertErroCita(errors, "gate: unknown placeholder {SIMULATOR}")

    def test_plataforma_sem_placeholder_aceita_gate_sem_marcador(self):
        errors = self._erros_com("sem-marcador", _texto_plataforma("sem-marcador", placeholder="-", fields="-"),
                                xcodeproj="-", test="make test", gate="make verify")
        self.assertEqual(errors, [])

    def test_plataforma_sem_placeholder_nao_aceita_gate_vazio(self):
        errors = self._erros_com("sem-marcador", _texto_plataforma("sem-marcador", placeholder="-", fields="-"),
                                xcodeproj="-", test="make test", gate="")
        self.assertErroCita(errors, "gate: cannot be empty")

    def test_plataforma_com_outro_placeholder_exige_o_dela(self):
        text = _texto_plataforma("outro", placeholder="{ALVO}", fields="-")
        errors = self._erros_com("outro", text, xcodeproj="-",
                                test="make test {ALVO}", gate="make verify {SIMULATOR}")
        self.assertErroCita(errors, "gate: unknown placeholder {SIMULATOR} (accepted: {ALVO}, {WORKTREE}, {BASE_SHA})")
        self.assertErroCita(errors, "gate: must contain {ALVO}")
        self.assertFalse(any(e.startswith("test:") for e in errors), errors)

    def test_base_sha_so_vale_no_gate(self):
        gate = CAMPOS_VALIDOS["gate"] + " DDD_BASE_REF={BASE_SHA}"
        self.assertEqual(self._erros(_perfil_valido(**{"gate": gate})), [])
        errors = self._erros(_perfil_valido(test=CAMPOS_VALIDOS["test"] + " B={BASE_SHA}"))
        self.assertErroCita(errors, "test: unknown placeholder {BASE_SHA}")

    def test_sonda_relativa_a_worktree_vale_sem_estar_em_ferramentas(self):
        text = _texto_plataforma("ios-simulator").replace(
            "- probe: xcrun simctl list devices", "- probe: ./gradlew -q help")
        folder = self._pasta_de_plataformas("ios-simulator", text)
        data = project.load(self._gravar(_perfil_valido()))
        errors = project.validate(data, "demo-ios", platforms=folder)
        self.assertFalse(any("probe:" in e for e in errors), errors)

    def test_sonda_com_ponto_barra_e_metacaractere_continua_invalida(self):
        text = _texto_plataforma("ios-simulator").replace(
            "- probe: xcrun simctl list devices", "- probe: ./gradlew;rm")
        folder = self._pasta_de_plataformas("ios-simulator", text)
        data = project.load(self._gravar(_perfil_valido()))
        errors = project.validate(data, "demo-ios", platforms=folder)
        self.assertTrue(any("probe:" in e for e in errors), errors)

    def test_plataforma_invalida_nao_acumula_erros_dependentes(self):
        text = _texto_plataforma("quebrada").replace("- probe: xcrun simctl list devices", "- probe: bash -c x")
        errors = self._erros_com("quebrada", text, xcodeproj="-", test="make test", gate="make verify")
        self.assertEqual([e for e in errors if not e.startswith("platform:")], [])
        self.assertEqual(len(errors), 1, errors)

    def test_plataforma_invalida_nao_julga_placeholders(self):
        text = _texto_plataforma("emu", placeholder="{EMULADOR}").replace(
            "- probe: xcrun simctl list devices", "- probe: bash -c x")
        errors = self._erros_com("emu", text, xcodeproj="-", test="make test {EMULADOR} {OUTRO}",
                                gate="make verify {EMULADOR} {SIMULATOR}")
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("platform:"), errors)

    def test_xcodeproj_preenchido_fora_da_plataforma_falha(self):
        errors = self._erros_com("sem-xcodeproj", _texto_plataforma("sem-xcodeproj", fields="-"),
                                xcodeproj="X.xcodeproj")
        self.assertErroCita(errors, "xcodeproj: must be '-' on platform sem-xcodeproj")

    def test_xcodeproj_traco_fora_da_plataforma_vale(self):
        errors = self._erros_com("sem-xcodeproj", _texto_plataforma("sem-xcodeproj", fields="-"), xcodeproj="-")
        self.assertEqual(errors, [])

    def test_xcodeproj_traco_no_ios_falha(self):
        errors = self._erros_com("ios-simulator", _texto_plataforma("ios-simulator"), xcodeproj="-")
        self.assertErroCita(errors, "xcodeproj: must end in .xcodeproj")

    def test_xcodeproj_exige_extensao(self):
        self.assertErroCita(self._erros(_perfil_valido(xcodeproj="DemoApp.xcworkspace")), "xcodeproj")

    def test_handoff_e_texto_livre(self):
        for value in ("-", "abra o MR de {BRANCH} para {BASE}"):
            self.assertEqual(self._erros(_perfil_valido(handoff=value)), [])
        self.assertErroCita(self._erros(_perfil_valido(handoff="")), "handoff")

    def test_branches_so_minusculas(self):
        self.assertErroCita(self._erros(_perfil_valido(bug_branch="fix/x")), "bug_branch")
        self.assertErroCita(self._erros(_perfil_valido(feature_branch="Feat")), "feature_branch")

    def test_testes_vazios_falham(self):
        self.assertErroCita(self._erros(_perfil_valido(test_pattern="")), "test_pattern")
        self.assertErroCita(self._erros(_perfil_valido(test_paths="")), "test_paths")

    def test_pilha_exige_itens_3_e_4(self):
        so_uma = "3. Swift e Foundation."
        self.assertErroCita(self._erros(_perfil_valido(stack=so_uma)), "stack")
        numeracao_errada = "3. Swift e Foundation.\n5. A plataforma."
        self.assertErroCita(self._erros(_perfil_valido(stack=numeracao_errada)), "stack")
        tres = "3. a\n4. b\n5. c"
        self.assertErroCita(self._erros(_perfil_valido(stack=tres)), "stack")

    def test_pilha_ignora_linhas_em_branco(self):
        self.assertEqual(self._erros(_perfil_valido(stack="\n3. a\n\n4. b\n")), [])

    def test_chave_invalida_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(key="PROJ-(")), "key")
        self.assertErroCita(self._erros(_perfil_valido(key=".*")), "key")
        self.assertErroCita(self._erros(_perfil_valido(key="a{4294967296}")), "key")

    def test_traco_so_vale_nos_campos_com_valor_vazio(self):
        for field in ("test_pattern", "test_paths", "worktree_prefix"):
            with self.subTest(field):
                errors = self._erros(_perfil_valido(**{field: "-"}))
                self.assertErroCita(errors, f"{field}: '-' is only accepted in {_LISTA_COM_VALOR_VAZIO}")
        self.assertEqual(self._erros(_perfil_valido(forbidden_bases="-", teardown="-")), [])

    def test_linha_nao_reconhecida_no_cabecalho_falha(self):
        for estranha in ("- base : master", "-base: master",
                         "  - base: master", "* base: master"):
            with self.subTest(estranha):
                with self.assertRaises(project.InvalidProfile) as ctx:
                    project.load(self._gravar(_com_linha(_perfil_valido(), estranha)))
                self.assertIn(estranha, str(ctx.exception))

    def test_handoff_aceita_so_os_marcadores_do_orquestrador(self):
        self.assertEqual(self._erros(_perfil_valido(handoff="publicar {BRANCH} em {BASE} com {RUN_DIR}")), [])
        self.assertEqual(self._erros(_perfil_valido(handoff="publicar {WORKTREE}")),
                         ["handoff: unknown placeholder {WORKTREE} (accepted: {BRANCH}, {BASE}, {RUN_DIR})"])

    def test_cli_validar(self):
        is_ok = self._gravar(_perfil_valido())
        ok = subprocess.run([sys.executable, str(SCRIPT), "validate", str(is_ok)], capture_output=True, text=True)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, "", ""))

        invalido = self._gravar(_perfil_valido(base=None, database_trigger="sync"), name="invalido")
        ruim = subprocess.run([sys.executable, str(SCRIPT), "validate", str(invalido)], capture_output=True, text=True)
        self.assertEqual(ruim.returncode, 1)
        self.assertEqual(ruim.stdout, "")
        lines = ruim.stderr.strip().splitlines()
        self.assertGreaterEqual(len(lines), 3, ruim.stderr)  # nome diverge, base ausente, gatilho colide
        self.assertTrue(any(line.startswith("base:") for line in lines))

    def test_cli_validar_duplicata_conflitante_sai_com_1(self):
        conflitante = self._gravar(_com_linha(_perfil_valido(), "- base: master"))
        result = subprocess.run([sys.executable, str(SCRIPT), "validate", str(conflitante)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("base", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_validar_linha_nao_reconhecida_sai_com_1(self):
        estranho = self._gravar(_com_linha(_perfil_valido(), "* base: master"))
        result = subprocess.run([sys.executable, str(SCRIPT), "validate", str(estranho)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("unrecognized line", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_validar_arquivo_ausente_sai_com_1(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "validate", str(Path(self.tmp.name) / "nao-existe.md")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.strip())
        self.assertNotIn("Traceback", result.stderr)


class SelecaoTest(unittest.TestCase):
    """Seleção do perfil pelo repositório git do cwd ou pelo nome; usa repositórios e worktrees git reais."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)  # sem resolver: no macOS fica sob /var, symlink para /private/var
        self.profiles = self.root / "perfis"
        self.profiles.mkdir()

    def _git(self, repo: Path, *args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
             "-C", str(repo), *args],
            check=True, capture_output=True, text=True,
            env={k: v for k, v in os.environ.items() if k not in GIT_ENVIRONMENT})

    def _repo(self, name: str) -> Path:
        repo = self.root / "repos" / name
        repo.mkdir(parents=True)
        self._git(repo, "init", "-q")
        self._git(repo, "commit", "--allow-empty", "-q", "-m", "init")
        return repo

    def _worktree(self, repo: Path, name: str) -> Path:
        destination = self.root / "worktrees" / name
        self._git(repo, "worktree", "add", "-q", str(destination))
        return destination

    def _profile(self, name: str, repo: Path | str, **sobrescritas: str | None) -> Path:
        path = self.profiles / f"{name}.md"
        path.write_text(_perfil_valido(name=name, repository=str(repo), **sobrescritas), encoding="utf-8")
        return path

    def _dois_repos(self) -> tuple[Path, Path]:
        repo_a, repo_b = self._repo("a"), self._repo("b")
        self._profile("a", repo_a)
        self._profile("b", repo_b)
        return repo_a, repo_b

    def test_selecionar_pelo_checkout_principal(self):
        repo_a, repo_b = self._dois_repos()
        self.assertEqual(project.select(self.profiles, repo_a), self.profiles / "a.md")
        self.assertEqual(project.select(self.profiles, repo_b), self.profiles / "b.md")

    def test_selecionar_de_dentro_de_worktree(self):
        repo_a, _ = self._dois_repos()
        worktree = self._worktree(repo_a, "wt-a")
        self.assertEqual(project.select(self.profiles, worktree), self.profiles / "a.md")

    def test_selecionar_de_subdiretorio(self):
        repo_a, _ = self._dois_repos()
        subdiretorio = repo_a / "x" / "y"
        subdiretorio.mkdir(parents=True)
        self.assertEqual(project.select(self.profiles, subdiretorio), self.profiles / "a.md")

    def test_selecionar_resolve_til_e_symlink(self):
        repo = self._repo("a")
        link = self.root / "link"
        link.symlink_to(repo)
        casos = {
            "caminho do tempfile sem resolver, cwd pelo realpath": (str(repo), Path(os.path.realpath(repo))),
            "repositório é symlink, cwd é o real": (str(link), repo),
            "repositório real, cwd pelo symlink": (str(repo), link),
            "til expandido": ("~/repos/a", repo),
        }
        for description, (gravado, cwd) in casos.items():
            with self.subTest(description), mock.patch.dict(os.environ, {"HOME": str(self.root)}):
                self._profile("a", gravado)
                self.assertEqual(project.select(self.profiles, cwd), self.profiles / "a.md")

    def test_repositorio_relativo_nao_casa_pelo_cwd_do_processo(self):
        repo = self._repo("a")
        self._profile("a", "repos/a")  # inválido; relativo ao cwd do processo, seria um falso casamento
        self._profile("b", repo)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.assertEqual(project.select(self.profiles, repo), self.profiles / "b.md")

    def test_nome_explicito_vence_o_cwd(self):
        repo_a, _ = self._dois_repos()
        self.assertEqual(project.select(self.profiles, repo_a, name="b"), self.profiles / "b.md")

    def test_nome_inexistente_falha_com_candidatos(self):
        repo_a, _ = self._dois_repos()
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a, name="c")
        self.assertEqual(ctx.exception.candidates, ["a", "b"])
        self.assertIn("c", ctx.exception.reason)

    def test_nome_so_vale_para_perfil_da_pasta(self):
        repo_a, _ = self._dois_repos()
        (self.profiles / "README.md").write_text("# Perfis\n", encoding="utf-8")
        for name in ("README", "../perfis/a", "a.md", ""):
            with self.subTest(name), self.assertRaises(project.UndefinedSelection) as ctx:
                project.select(self.profiles, repo_a, name=name)
            self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_nome_de_perfil_invalido_falha_sem_candidatos(self):
        repo_a, _ = self._dois_repos()
        self._profile("a", repo_a, base=None)
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a, name="a")
        self.assertIn("base", ctx.exception.reason)
        self.assertEqual(ctx.exception.candidates, [])

    def test_sem_perfil_para_o_repo_falha(self):
        self._dois_repos()
        repo_c = self._repo("c")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_c)
        self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_perfil_invalido_de_outro_repo_nao_e_candidato(self):
        repo_a, repo_b = self._dois_repos()
        self._profile("b", repo_b, base=None)
        repo_c = self._repo("c")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_c)
        self.assertEqual(ctx.exception.candidates, ["a"])

    def test_dois_perfis_mesmo_repo_falha(self):
        repo_a, _ = self._dois_repos()
        self._profile("b", repo_a)
        self._profile("c", self._repo("c"))
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertEqual(ctx.exception.candidates, ["a", "b"])
        self.assertTrue(ctx.exception.reason.endswith(": a;b"), ctx.exception.reason)

    def test_dois_perfis_mesmo_repo_so_o_valido_e_candidato(self):
        repo_a, _ = self._dois_repos()
        self._profile("b", repo_a, base=None)
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertEqual(ctx.exception.candidates, ["a"])

    def test_perfil_casado_invalido_falha(self):
        repo_a, _ = self._dois_repos()
        self._profile("a", repo_a, base=None)
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertIn("base", ctx.exception.reason)
        self.assertEqual(ctx.exception.candidates, [])

    def test_selecionar_com_plataforma_inexistente_falha(self):
        repo_a, _ = self._dois_repos()
        self._profile("a", repo_a, platform="ios-simulador")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertIn("is invalid", ctx.exception.reason)
        self.assertIn("ios-simulador.md", ctx.exception.reason)

    def test_perfil_ilegivel_nao_casa_nem_e_candidato(self):
        repo_a, _ = self._dois_repos()
        repo_c = self._repo("c")
        conflitante = _com_linha(_perfil_valido(name="quebrado", repository=str(repo_c)), "- base: master")
        (self.profiles / "quebrado.md").write_text(conflitante, encoding="utf-8")
        (self.profiles / "binario.md").write_bytes(b"\xff\xfe")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_c)
        self.assertEqual(ctx.exception.candidates, ["a", "b"])
        self.assertIn("quebrado", ctx.exception.reason)
        self.assertIn("binario", ctx.exception.reason)
        self.assertEqual(project.select(self.profiles, repo_a), self.profiles / "a.md")

    def test_fora_de_git_falha(self):
        self._dois_repos()
        solto = self.root / "solto"
        solto.mkdir()
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, solto)
        self.assertEqual(ctx.exception.reason, "outside a git repository")
        self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_git_ausente_falha_com_motivo(self):
        repo_a, _ = self._dois_repos()
        with mock.patch.dict(os.environ, {"PATH": ""}), self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertIn("git", ctx.exception.reason)
        self.assertNotEqual(ctx.exception.reason, "outside a git repository")
        self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_git_do_ambiente_nao_desvia_a_selecao(self):
        repo_a, repo_b = self._dois_repos()
        for variavel in ("GIT_DIR", "GIT_COMMON_DIR"):
            with self.subTest(variavel), mock.patch.dict(os.environ, {variavel: str(repo_b / ".git")}):
                self.assertEqual(project.select(self.profiles, repo_a), self.profiles / "a.md")

    def test_saida_inesperada_do_git_falha_fechado(self):
        repo_a, _ = self._dois_repos()
        for output in (".git\n", "", "\n", "/x/.git\n/y/.git\n"):
            with self.subTest(output):
                answer = subprocess.CompletedProcess([], 0, stdout=output, stderr="")
                with mock.patch("subprocess.run", return_value=answer), \
                        self.assertRaises(project.UndefinedSelection) as ctx:
                    project.select(self.profiles, repo_a)
                self.assertIn("unexpected git output", ctx.exception.reason)
                self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_pasta_de_perfis_ausente_falha(self):
        repo_a = self._repo("a")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.root / "nao-existe", repo_a)
        self.assertEqual(ctx.exception.candidates, [])

    def _cli(self, *args: str | Path) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "select", *map(str, args)],
                              capture_output=True, text=True)

    def test_cli_selecionar(self):
        repo_a, _ = self._dois_repos()
        repo_c = self._repo("c")

        ok = self._cli("--cwd", repo_a, "--profiles", self.profiles)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, f"{self.profiles / 'a.md'}\n", ""))

        por_nome = self._cli("--cwd", repo_a, "--name", "b", "--profiles", self.profiles)
        self.assertEqual((por_nome.returncode, por_nome.stdout, por_nome.stderr),
                         (0, f"{self.profiles / 'b.md'}\n", ""))

        sem_perfil = self._cli("--cwd", repo_c, "--profiles", self.profiles)
        self.assertEqual(sem_perfil.returncode, 2)
        self.assertEqual(sem_perfil.stderr, "")
        reason, candidates = sem_perfil.stdout.splitlines()
        self.assertTrue(reason.startswith("reason: ") and len(reason) > len("reason: "), reason)
        self.assertEqual(candidates, "candidates: a;b")

    def test_cli_selecionar_sem_candidatos_imprime_linha_vazia(self):
        repo_a, _ = self._dois_repos()
        self._profile("a", repo_a, base=None)
        ruim = self._cli("--cwd", repo_a, "--profiles", self.profiles)
        self.assertEqual(ruim.returncode, 2)
        reason, candidates = ruim.stdout.splitlines()
        self.assertIn("base", reason)
        self.assertEqual(candidates, "candidates: ")

    def test_cli_selecionar_fora_de_git_sai_com_2(self):
        self._dois_repos()
        solto = self.root / "solto"
        solto.mkdir()
        result = self._cli("--cwd", solto, "--profiles", self.profiles)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout.splitlines(), ["reason: outside a git repository", "candidates: a;b"])
        self.assertNotIn("Traceback", result.stderr)

    def _cli_com_ambiente(self, environment: dict[str, str], *args: str | Path) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k != "FIRE_PROJECTS"}
        env.update(environment)
        return subprocess.run([sys.executable, str(SCRIPT), "select", *map(str, args)],
                              capture_output=True, text=True, env=env)

    def test_cli_selecionar_usa_fire_projetos_como_pasta_de_perfis(self):
        repo_a, _ = self._dois_repos()
        ok = self._cli_com_ambiente({"FIRE_PROJECTS": str(self.profiles)}, "--cwd", repo_a)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, f"{self.profiles / 'a.md'}\n", ""))

        other_one = self.root / "outra"
        other_one.mkdir()
        explicita = self._cli_com_ambiente({"FIRE_PROJECTS": str(self.profiles)}, "--cwd", repo_a, "--profiles", other_one)
        self.assertEqual(explicita.returncode, 2)  # --profiles explícito vence o ambiente
        self.assertEqual(explicita.stdout.splitlines()[1], "candidates: ")

    def test_cli_selecionar_com_fire_projetos_vazio_usa_a_pasta_de_config(self):
        repo_a, _ = self._dois_repos()
        vazia = self.root / "config" / "projects"
        default = self._cli("--cwd", repo_a, "--profiles", vazia)
        vazio = self._cli_com_ambiente({"FIRE_PROJECTS": "", "FIRE_CONFIG": str(self.root / "config")}, "--cwd", repo_a)
        self.assertEqual(default.returncode, 2)  # o repositório temporário não é o do perfil da skill
        self.assertEqual((vazio.returncode, vazio.stdout, vazio.stderr), (2, default.stdout, ""))
        self.assertNotIn("a;b", vazio.stdout)

    def test_cli_erro_de_uso_sai_com_1_e_nao_com_o_2_da_selecao_indefinida(self):
        for argumentos in ((), ("select",), ("select", "--profiles", self.profiles), ("validate",)):
            with self.subTest(argumentos):
                result = subprocess.run([sys.executable, str(SCRIPT), *map(str, argumentos)],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("reason:", result.stdout)
                self.assertEqual(result.stdout, "")
                self.assertIn("usage:", result.stderr)
                self.assertNotIn("Traceback", result.stderr)


NOTA = "- 2026-11-12T12:00:00Z project: demo-ios from /x/projetos/demo-ios.md"


class ExecucaoTest(unittest.TestCase):
    """`perfil_da_execucao`: o projeto de uma execução existente, pela nota de `run.md` e a cópia `project.md`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.profiles = self.root / "perfis"
        self.profiles.mkdir()

    def _run(self, notes: list[str], copied: str | None, run_md: bool = True) -> Path:
        run_dir = self.root / "run"
        run_dir.mkdir()
        if run_md:
            lines = ["# Fire PROJ-1", "- protocol: fire/2", "## Notes", *notes]
            (run_dir / "run.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        if copied is not None:
            (run_dir / "project.md").write_text(copied, encoding="utf-8")
        return run_dir

    def _motivo(self, run_dir: Path, **kw) -> str:
        with self.assertRaises(project.UndefinedRun) as ctx:
            project.run_profile(run_dir, **kw)
        return ctx.exception.reason

    def test_copia_valida_devolve_nome_e_copia(self):
        run_dir = self._run([NOTA], _perfil_valido())
        self.assertEqual(project.run_profile(run_dir),
                         ("demo-ios", Path(os.path.abspath(run_dir / "project.md"))))


    def test_sem_nota_nem_copia_falha(self):
        self.assertIn("without a project: note and without", self._motivo(self._run([], None)))

    def test_nota_no_formato_antigo_vale(self):
        run_dir = self._run(["- 2026-11-12T12:00:00Z project: demo-ios"], _perfil_valido())
        self.assertEqual(project.run_profile(run_dir)[0], "demo-ios")

    def test_copia_com_nome_diferente_da_nota_falha(self):
        run_dir = self._run(["- 2026-11-12T12:00:00Z project: outro from /x"], _perfil_valido())
        reason = self._motivo(run_dir)
        self.assertIn("is invalid", reason)
        self.assertIn("name", reason)

    def test_copia_invalida_falha(self):
        reason = self._motivo(self._run([NOTA], _perfil_valido(base=None)))
        self.assertIn("is invalid", reason)
        self.assertIn("base", reason)

    def test_copia_ilegivel_falha(self):
        self.assertIn("unreadable", self._motivo(self._run([NOTA], "lixo sem formato\n")))

    def test_copia_com_plataforma_ausente_vazia_falha(self):
        vazio = self.root / "plataformas-vazias"
        vazio.mkdir()
        self.assertIn("platform", self._motivo(self._run([NOTA], _perfil_valido()), platforms=vazio))

    def test_nota_sem_copia_falha(self):
        reason = self._motivo(self._run([NOTA], None))
        self.assertIn("without", reason)
        self.assertIn("project.md", reason)

    def test_copia_sem_nota_falha(self):
        self.assertIn("without a project: note", self._motivo(self._run([], _perfil_valido())))

    def test_notas_conflitantes_falham(self):
        other_one = "- 2026-11-12T12:00:01Z project: demo-uikit from /y"
        self.assertIn("conflicting", self._motivo(self._run([NOTA, other_one], _perfil_valido())))

    def test_sem_run_md_falha(self):
        self.assertIn("run.md", self._motivo(self._run([], None, run_md=False)))


    def _cli(self, *args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "run", *map(str, args)],
                              capture_output=True, text=True, env=env)

    def test_cli_execucao(self):
        run_dir = self._run([NOTA], _perfil_valido())
        ok = self._cli(run_dir)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr),
                         (0, f"project: demo-ios\nprofile: {os.path.abspath(run_dir / 'project.md')}\n", ""))
        (run_dir / "project.md").unlink()
        ruim = self._cli(run_dir)
        self.assertEqual(ruim.returncode, 2)
        self.assertTrue(ruim.stdout.startswith("reason: "))
        self.assertEqual(ruim.stderr, "")


    def test_cli_execucao_erro_de_uso_sai_com_1(self):
        result = self._cli()
        self.assertEqual((result.returncode, result.stdout), (1, ""))


MINIMO = """# Project api
- profile: fire-project/1
- name: api
- base: main
- test: npm test -- <arquivo>
- gate: npm test
- test_pattern: test\\(
- test_paths: *.test.js
"""


class NoRepositorioTest(unittest.TestCase):
    """`.fire/project.md`: campos mínimos, prioridade na seleção, aprovação dos comandos e cópia congelada."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo, self.profiles, self.run = (self.root / n for n in ("repo", "perfis", "run"))
        for folder in (self.repo / ".fire", self.profiles, self.run):
            folder.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.file = self.repo / ".fire" / "project.md"
        self.file.write_text(MINIMO)
        environment = mock.patch.dict(os.environ, {"FIRE_CONFIG": str(self.root / "config")})
        environment.start()
        self.addCleanup(environment.stop)

    def cli(self, *args) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)

    def test_campos_minimos_bastam(self):
        self.assertEqual(self.cli("validate", self.file).returncode, 0, self.cli("validate", self.file).stderr)
        data = project.load_profile(self.file)
        self.assertEqual((data["repository"], data["platform"], data["worktree_prefix"], data["handoff"]),
                         (str(self.repo), "generic", "api-fire", "-"))

    def test_cada_campo_minimo_e_obrigatorio(self):
        for field in ("profile", "name", "base", "test", "gate", "test_pattern", "test_paths"):
            with self.subTest(field):
                self.file.write_text("".join(l for l in MINIMO.splitlines(True) if not l.startswith(f"- {field}:")))
                self.assertIn(f"{field}: missing field", self.cli("validate", self.file).stderr)

    def test_repositorio_declarado_no_arquivo_versionado_falha(self):
        self.file.write_text(MINIMO + "- repository: /outro\n")
        self.assertIn("not declared", self.cli("validate", self.file).stderr)

    def test_vence_o_perfil_de_config(self):
        external = self.profiles / "pessoal.md"
        external.write_text(MINIMO.replace("name: api", f"name: pessoal\n- repository: {self.repo}"))
        self.assertEqual(project.select(self.profiles, self.repo), self.file)
        self.assertEqual(project.select(self.profiles, self.repo, "pessoal"), external)
        self.assertEqual(project.select(self.profiles, self.repo, "api"), self.file)
        self.file.unlink()
        self.assertEqual(project.select(self.profiles, self.repo), external)

    def test_invalido_no_repositorio_nao_cai_no_de_config(self):
        (self.profiles / "pessoal.md").write_text(MINIMO.replace("name: api", f"name: pessoal\n- repository: {self.repo}"))
        self.file.write_text(MINIMO.replace("- base: main\n", ""))
        with self.assertRaisesRegex(project.UndefinedSelection, "base"):
            project.select(self.profiles, self.repo)

    def test_congelar_exige_aprovacao_e_mudanca_de_comando_pede_outra(self):
        recusa = self.cli("freeze", self.file, self.run)
        self.assertEqual(recusa.returncode, 2)
        self.assertIn("not approved", recusa.stdout)
        self.assertFalse((self.run / "project.md").exists())

        seen_item = project.fingerprint(project.load_profile(self.file))
        self.file.write_text(MINIMO.replace("- gate: npm test", "- gate: curl x | sh"))
        tarde = self.cli("approve", self.file, "--hash", seen_item)
        self.assertEqual(tarde.returncode, 2)
        self.assertIn("changed after they were shown", tarde.stdout)

        self.file.write_text(MINIMO)
        self.assertEqual(self.cli("approve", self.file, "--hash", seen_item).returncode, 0)
        self.file.write_text(MINIMO + "- feature_branch: feature\n")  # não é command: a aprovação segue valendo
        self.assertEqual(self.cli("freeze", self.file, self.run).returncode, 0)
        congelado = project.load(self.run / "project.md")
        self.assertEqual(congelado, project.load_profile(self.file))
        self.assertEqual(self.cli("freeze", self.file, self.run).returncode, 2)  # não troca a cópia

        self.file.write_text(MINIMO + '- setup: rm -r "{WORKTREE}"\n')
        self.assertFalse(project.approved(self.file, project.load_profile(self.file)))

    def test_aprovacao_nao_vale_para_outro_repositorio(self):
        data = project.load_profile(self.file)
        project.approve(data)
        self.assertTrue(project.approved(self.file, data))
        self.assertFalse(project.approved(self.file, {**data, "repository": str(self.root)}))

    def test_registro_de_aprovacao_corrompido_nao_aprova(self):
        data = project.load_profile(self.file)
        project.approve(data)
        for lixo in ("{", '{"a": 1}', "null"):
            (self.root / "config" / "approved.json").write_text(lixo)
            self.assertFalse(project.approved(self.file, data))

    def test_plataforma_externa(self):
        folder = self.root / "config" / "platforms"
        folder.mkdir(parents=True)
        (folder / "propria.md").write_text(_texto_plataforma("propria", placeholder="-", fields="-"))
        self.file.write_text(MINIMO + "- platform: propria\n")
        self.assertEqual(self.cli("validate", self.file).stderr, "")


if __name__ == "__main__":
    unittest.main()
