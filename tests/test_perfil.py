"""Perfil de projeto do Fire: carga e validação de `projetos/<nome>.md`."""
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
import perfil  # noqa: E402

SCRIPT = SCRIPTS / "perfil.py"

# variáveis que fazem o git responder por outro repositório que não o de `-C`
GIT_DO_AMBIENTE = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

CAMPOS_VALIDOS = {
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
    "teste_alvo": "make <alvo> SIMULATOR_DEVICE={SIMULADOR}",
    "gate_canônico": "make verify SIMULATOR_DEVICE={SIMULADOR}",
    "testes_padrão": "func test[A-Za-z0-9_]*",
    "testes_caminhos": "*Tests*",
    "gatilho_banco": "realm",
    "handoff": "envio-externo",
    "teardown_extra": 'make -C "{WORKTREE}" sim-gate-delete',
}
_LISTA_COM_VALOR_VAZIO = (
    "bases_proibidas, teardown_extra, xcodeproj, preparo_worktree, autorizacao_execucao, handoff_pilha, "
    "caminhos_sensíveis e vermelho")
PILHA_VALIDA = (
    "3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).\n"
    "4. A plataforma: modificador SwiftUI ou UIKit, Codable, restrição do banco, comportamento nativo do sistema."
)


_PLATAFORMA_VALIDA = """# Plataforma {id}

- plataforma: fire-plataforma/1
- id: {id}
- ferramentas: xcodebuild;xcrun
- sonda: xcrun simctl list devices
- placeholder: {placeholder}
- campos_do_perfil: {campos}

## Preflight

Confirme as ferramentas.

## Recursos

Reserve o que a execução usa.

## Teardown

Remova só o que a execução criou.
"""


def _texto_plataforma(id: str, placeholder: str = "{SIMULADOR}", campos: str = "xcodeproj") -> str:
    """Plataforma de fixture; o padrão é o contrato do ios-simulator."""
    return _PLATAFORMA_VALIDA.format(id=id, placeholder=placeholder, campos=campos)


def _perfil_valido(pilha: str = PILHA_VALIDA, **sobrescritas: str | None) -> str:
    """Texto do perfil do demo-ios; `campo=None` remove o campo, `campo="x"` troca o valor."""
    campos = {**CAMPOS_VALIDOS, **sobrescritas}
    linhas = [f"- {nome}: {valor}" for nome, valor in campos.items() if valor is not None]
    return "# Projeto demo-ios\n" + "\n".join(linhas) + "\n\n## Pilha\n" + pilha + "\n"


def _com_linha(texto: str, linha: str) -> str:
    """Insere `linha` ao fim dos campos, antes da seção `## Pilha`."""
    return texto.replace("\n\n## Pilha", f"\n{linha}\n\n## Pilha")


class PerfilTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _gravar(self, texto: str, nome: str = "demo-ios") -> Path:
        caminho = Path(self.tmp.name) / f"{nome}.md"
        caminho.write_text(texto, encoding="utf-8")
        return caminho

    def _erros(self, texto: str, nome: str = "demo-ios") -> list[str]:
        return perfil.validar(perfil.carregar(self._gravar(texto, nome)), nome)

    def assertErroCita(self, erros: list[str], trecho: str):
        self.assertTrue(any(trecho in erro for erro in erros), f"nenhum erro cita {trecho!r}: {erros}")

    def test_perfil_valido_nao_tem_erros(self):
        self.assertEqual(self._erros(_perfil_valido()), [])

    def test_carregar_devolve_os_18_campos_e_a_pilha(self):
        dados = perfil.carregar(self._gravar(_perfil_valido()))
        self.assertEqual(len(perfil.CAMPOS), 18)
        self.assertEqual({k: dados[k] for k in perfil.CAMPOS}, CAMPOS_VALIDOS)
        self.assertEqual(dados["pilha"], PILHA_VALIDA)
        self.assertEqual(set(dados), {*perfil.CAMPOS, "pilha"})

    def test_crase_envolvendo_o_valor_inteiro_e_removida_e_asteriscos_sao_literais(self):
        texto = _perfil_valido(branch_bug="`fix`", testes_caminhos="*Tests*")
        dados = perfil.carregar(self._gravar(texto))
        self.assertEqual(dados["branch_bug"], "fix")
        self.assertEqual(dados["testes_caminhos"], "*Tests*")
        self.assertEqual(perfil.validar(dados, "demo-ios"), [])

    def test_crase_no_meio_do_valor_e_preservada(self):
        dados = perfil.carregar(self._gravar(_perfil_valido(testes_padrão="`a` e `b`")))
        self.assertEqual(dados["testes_padrão"], "`a` e `b`")

    def test_campo_desconhecido_falha(self):
        erros = self._erros(_com_linha(_perfil_valido(), "- base_padrao: main"))
        self.assertErroCita(erros, "base_padrao")

    def test_secao_desconhecida_falha(self):
        erros = self._erros(_perfil_valido() + "\n## Outra\nalgo\n")
        self.assertErroCita(erros, "Outra")

    def test_campo_ausente_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(handoff=None)), "handoff")

    def test_pilha_ausente_falha(self):
        texto = _perfil_valido().split("\n## Pilha")[0]
        self.assertErroCita(self._erros(texto), "pilha")

    def test_duplicata_conflitante_falha(self):
        conflitante = _com_linha(_perfil_valido(), "- base_padrão: master")
        with self.assertRaises(perfil.PerfilInvalido):
            perfil.carregar(self._gravar(conflitante))

    def test_duplicata_igual_vale_uma_vez(self):
        igual = _com_linha(_perfil_valido(), "- base_padrão: main")
        self.assertEqual(self._erros(igual), [])

    def test_nome_difere_do_arquivo_falha(self):
        erros = self._erros(_perfil_valido(), nome="outro-nome")
        self.assertErroCita(erros, "nome")

    def test_nome_com_maiuscula_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(nome="iOS"), nome="iOS"), "nome")

    def test_perfil_com_versao_diferente_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(perfil="fire-projeto/2")), "perfil")

    def test_repositorio_relativo_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(repositório="Projetos/demo-ios")), "repositório")

    def test_repositorio_absoluto_passa(self):
        self.assertEqual(self._erros(_perfil_valido(repositório="/srv/demo-ios")), [])

    def test_placeholders(self):
        self.assertErroCita(self._erros(_perfil_valido(gate_canônico="make verify")), "gate_canônico")
        self.assertErroCita(self._erros(_perfil_valido(teste_alvo="make test")), "teste_alvo")
        self.assertErroCita(self._erros(_perfil_valido(teardown_extra="make x")), "teardown_extra")
        self.assertErroCita(self._erros(_perfil_valido(handoff="{OUTRO}")), "{OUTRO}")
        self.assertErroCita(
            self._erros(_perfil_valido(gate_canônico="make verify {SIMULADOR} {OUTRO}")), "{OUTRO}")
        self.assertEqual(self._erros(_perfil_valido(teardown_extra="-")), [])

    def test_quantificador_de_regex_nao_e_placeholder(self):
        self.assertEqual(self._erros(_perfil_valido(chave="PROJ-[0-9]{3}")), [])

    def test_base_padrao_invalida_falha(self):
        for invalida in ("-", "origin/..", "feat x"):
            with self.subTest(invalida):
                erros = self._erros(_perfil_valido(base_padrão=invalida, bases_proibidas="-"))
                self.assertErroCita(erros, "base_padrão")

    def test_base_proibida_igual_a_padrao_falha(self):
        erros = self._erros(_perfil_valido(bases_proibidas="develop;main"))
        self.assertErroCita(erros, "bases_proibidas")

    def test_bases_proibidas_aceita_traco_e_lista(self):
        self.assertEqual(self._erros(_perfil_valido(bases_proibidas="-")), [])
        self.assertEqual(self._erros(_perfil_valido(bases_proibidas="develop;release")), [])

    def test_bases_proibidas_com_espaco_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(bases_proibidas="develop; release")), "bases_proibidas")

    def test_gatilho_banco_nao_colide_com_gatilho_fixo(self):
        for fixo in ("sync", "segurança", "multi-módulo", "ontologia", "humano"):
            with self.subTest(fixo):
                self.assertErroCita(self._erros(_perfil_valido(gatilho_banco=fixo)), "gatilho_banco")

    def test_gatilho_banco_so_minusculas(self):
        self.assertErroCita(self._erros(_perfil_valido(gatilho_banco="Realm")), "gatilho_banco")

    def test_plataforma_fora_do_formato_falha(self):
        for valor in ("Android", "../projetos/x", "ios simulator"):
            with self.subTest(plataforma=valor):
                erros = self._erros(_perfil_valido(plataforma=valor))
                self.assertTrue(any(e.startswith("plataforma:") for e in erros), erros)

    def test_plataforma_inexistente_falha(self):
        erros = self._erros(_perfil_valido(plataforma="ios-simulador"))
        self.assertTrue(any(e.startswith("plataforma:") and "ios-simulador.md" in e for e in erros), erros)

    def _pasta_de_plataformas(self, nome: str, texto: str) -> Path:
        pasta = Path(self.tmp.name) / "plataformas"
        pasta.mkdir(exist_ok=True)
        (pasta / f"{nome}.md").write_text(texto, encoding="utf-8")
        return pasta

    def test_plataforma_invalida_falha(self):
        pasta = self._pasta_de_plataformas("ios-simulator", _texto_plataforma("ios-simulator").replace(
            "- sonda: xcrun simctl list devices", "- sonda: bash -c x"))
        dados = perfil.carregar(self._gravar(_perfil_valido()))
        erros = perfil.validar(dados, "demo-ios", plataformas=pasta)
        self.assertTrue(any(e.startswith("plataforma:") and "inválida" in e and "sonda:" in e for e in erros), erros)

    def test_plataforma_ilegivel_vira_plataforma_invalida(self):
        pasta = self._pasta_de_plataformas("ios-simulator", "linha solta\n")
        dados = perfil.carregar(self._gravar(_perfil_valido()))
        erros = perfil.validar(dados, "demo-ios", plataformas=pasta)
        self.assertTrue(any(e.startswith("plataforma:") and "inválida" in e for e in erros), erros)

    def test_plataforma_valida_em_outra_pasta_passa(self):
        pasta = self._pasta_de_plataformas("nova", _texto_plataforma("nova"))
        dados = perfil.carregar(self._gravar(_perfil_valido(plataforma="nova")))
        self.assertEqual(perfil.validar(dados, "demo-ios", plataformas=pasta), [])

    def _erros_com(self, plataforma: str, texto_plataforma: str, **campos: str | None) -> list[str]:
        """Erros de um perfil que aponta para `plataforma`, definida por `texto_plataforma` numa pasta própria."""
        pasta = self._pasta_de_plataformas(plataforma, texto_plataforma)
        dados = perfil.carregar(self._gravar(_perfil_valido(plataforma=plataforma, **campos)))
        return perfil.validar(dados, "demo-ios", plataformas=pasta)

    def test_campos_opcionais_ausentes_valem(self):
        self.assertEqual(perfil.CAMPOS_OPCIONAIS, ("preparo_worktree", "autorizacao_execucao", "handoff_pilha",
                                                    "caminhos_sensíveis", "vermelho"))
        self.assertTrue(set(perfil.CAMPOS_OPCIONAIS).isdisjoint(CAMPOS_VALIDOS))
        self.assertEqual(self._erros(_perfil_valido()), [])

    def test_campos_opcionais_aceitam_traco(self):
        self.assertEqual(self._erros(_perfil_valido(preparo_worktree="-", autorizacao_execucao="-")), [])

    def test_preparo_com_worktree_vale(self):
        self.assertEqual(self._erros(_perfil_valido(preparo_worktree='echo x > "{WORKTREE}/local.properties"')), [])

    def test_preparo_sem_worktree_falha(self):
        erros = self._erros(_perfil_valido(preparo_worktree="echo x"))
        self.assertEqual(erros, ["preparo_worktree: deve ser '-' ou conter {WORKTREE}"])

    def test_preparo_vazio_falha(self):
        erros = self._erros(_perfil_valido(preparo_worktree=""))
        self.assertEqual(erros, ["preparo_worktree: deve ser '-' ou conter {WORKTREE}"])

    def test_autorizacao_valor_invalido_falha(self):
        erros = self._erros(_perfil_valido(autorizacao_execucao="sim"))
        self.assertEqual(erros, ["autorizacao_execucao: deve ser '-' ou contrato"])

    def test_autorizacao_contrato_valida(self):
        self.assertEqual(self._erros(_perfil_valido(autorizacao_execucao="contrato")), [])

    def test_handoff_pilha_aceita_prefixo_ou_traco(self):
        for valor in ("-", "develop-pilha"):
            with self.subTest(valor):
                self.assertEqual(self._erros(_perfil_valido(handoff_pilha=valor)), [])

    def test_handoff_pilha_invalido_falha(self):
        regra = "handoff_pilha: deve ser '-' ou prefixo [a-z0-9-]+ com handoff: envio-externo"
        for campos in ({"handoff_pilha": "develop/pilha"}, {"handoff_pilha": ""},
                       {"handoff_pilha": "develop-pilha", "handoff": "nenhum"}):
            with self.subTest(**campos):
                self.assertEqual(self._erros(_perfil_valido(**campos)), [regra])

    def test_caminhos_sensiveis_aceita_globs_ou_traco(self):
        for valor in ("-", ".gitlab-ci.yml", "App/New Login/*;*.entitlements"):
            with self.subTest(valor):
                self.assertEqual(self._erros(_perfil_valido(**{"caminhos_sensíveis": valor})), [])

    def test_caminhos_sensiveis_invalido_falha(self):
        regra = "caminhos_sensíveis: deve ser '-' ou globs relativos ao repositório separados por ';'"
        for valor in ("", "a;;b", "/abs/*", "a; b", "a;-"):
            with self.subTest(valor):
                self.assertEqual(self._erros(_perfil_valido(**{"caminhos_sensíveis": valor})), [regra])

    def test_vermelho_aceita_traco_ou_verificar(self):
        for valor in ("-", "verificar"):
            with self.subTest(valor):
                self.assertEqual(self._erros(_perfil_valido(vermelho=valor)), [])
        for valor in ("sim", "Verificar", ""):
            with self.subTest(valor):
                self.assertEqual(self._erros(_perfil_valido(vermelho=valor)), ["vermelho: deve ser '-' ou verificar"])

    def test_placeholder_desconhecido_vale_tambem_nos_campos_opcionais(self):
        erros = self._erros(_perfil_valido(preparo_worktree='x "{WORKTREE}" {OUTRO}'))
        self.assertErroCita(erros, "preparo_worktree: placeholder desconhecido {OUTRO}")

    def test_preparo_nao_aceita_o_placeholder_da_plataforma(self):
        erros = self._erros(_perfil_valido(preparo_worktree='echo {SIMULADOR} > "{WORKTREE}/x"'))
        self.assertEqual(
            erros, ["preparo_worktree: placeholder desconhecido {SIMULADOR} (aceitos: {WORKTREE})"])

    def test_preparo_aceita_expansao_de_shell_com_chaves(self):
        preparo = 'printf x > "{WORKTREE}/a" && echo "${ANDROID_HOME}"'
        self.assertEqual(self._erros(_perfil_valido(preparo_worktree=preparo)), [])

    def test_plataforma_sem_placeholder_rejeita_simulador(self):
        erros = self._erros_com("sem-marcador", _texto_plataforma("sem-marcador", placeholder="-", campos="-"),
                                xcodeproj="-", teste_alvo="make test", gate_canônico="make verify {SIMULADOR}")
        self.assertErroCita(erros, "gate_canônico: placeholder desconhecido {SIMULADOR}")

    def test_plataforma_sem_placeholder_aceita_gate_sem_marcador(self):
        erros = self._erros_com("sem-marcador", _texto_plataforma("sem-marcador", placeholder="-", campos="-"),
                                xcodeproj="-", teste_alvo="make test", gate_canônico="make verify")
        self.assertEqual(erros, [])

    def test_plataforma_sem_placeholder_nao_aceita_gate_vazio(self):
        erros = self._erros_com("sem-marcador", _texto_plataforma("sem-marcador", placeholder="-", campos="-"),
                                xcodeproj="-", teste_alvo="make test", gate_canônico="")
        self.assertErroCita(erros, "gate_canônico: não pode ser vazio")

    def test_plataforma_com_outro_placeholder_exige_o_dela(self):
        texto = _texto_plataforma("outro", placeholder="{ALVO}", campos="-")
        erros = self._erros_com("outro", texto, xcodeproj="-",
                                teste_alvo="make test {ALVO}", gate_canônico="make verify {SIMULADOR}")
        self.assertErroCita(erros, "gate_canônico: placeholder desconhecido {SIMULADOR} (aceitos: {ALVO}, {WORKTREE}, {BASE_SHA})")
        self.assertErroCita(erros, "gate_canônico: deve conter {ALVO}")
        self.assertFalse(any(e.startswith("teste_alvo:") for e in erros), erros)

    def test_base_sha_so_vale_no_gate(self):
        gate = CAMPOS_VALIDOS["gate_canônico"] + " DDD_BASE_REF={BASE_SHA}"
        self.assertEqual(self._erros(_perfil_valido(**{"gate_canônico": gate})), [])
        erros = self._erros(_perfil_valido(teste_alvo=CAMPOS_VALIDOS["teste_alvo"] + " B={BASE_SHA}"))
        self.assertErroCita(erros, "teste_alvo: placeholder desconhecido {BASE_SHA}")

    def test_sonda_relativa_a_worktree_vale_sem_estar_em_ferramentas(self):
        texto = _texto_plataforma("ios-simulator").replace(
            "- sonda: xcrun simctl list devices", "- sonda: ./gradlew -q help")
        pasta = self._pasta_de_plataformas("ios-simulator", texto)
        dados = perfil.carregar(self._gravar(_perfil_valido()))
        erros = perfil.validar(dados, "demo-ios", plataformas=pasta)
        self.assertFalse(any("sonda:" in e for e in erros), erros)

    def test_sonda_com_ponto_barra_e_metacaractere_continua_invalida(self):
        texto = _texto_plataforma("ios-simulator").replace(
            "- sonda: xcrun simctl list devices", "- sonda: ./gradlew;rm")
        pasta = self._pasta_de_plataformas("ios-simulator", texto)
        dados = perfil.carregar(self._gravar(_perfil_valido()))
        erros = perfil.validar(dados, "demo-ios", plataformas=pasta)
        self.assertTrue(any("sonda:" in e for e in erros), erros)

    def test_plataforma_invalida_nao_acumula_erros_dependentes(self):
        texto = _texto_plataforma("quebrada").replace("- sonda: xcrun simctl list devices", "- sonda: bash -c x")
        erros = self._erros_com("quebrada", texto, xcodeproj="-", teste_alvo="make test", gate_canônico="make verify")
        self.assertEqual([e for e in erros if not e.startswith("plataforma:")], [])
        self.assertEqual(len(erros), 1, erros)

    def test_plataforma_invalida_nao_julga_placeholders(self):
        texto = _texto_plataforma("emu", placeholder="{EMULADOR}").replace(
            "- sonda: xcrun simctl list devices", "- sonda: bash -c x")
        erros = self._erros_com("emu", texto, xcodeproj="-", teste_alvo="make test {EMULADOR} {OUTRO}",
                                gate_canônico="make verify {EMULADOR} {SIMULADOR}")
        self.assertEqual(len(erros), 1, erros)
        self.assertTrue(erros[0].startswith("plataforma:"), erros)

    def test_xcodeproj_preenchido_fora_da_plataforma_falha(self):
        erros = self._erros_com("sem-xcodeproj", _texto_plataforma("sem-xcodeproj", campos="-"),
                                xcodeproj="X.xcodeproj")
        self.assertErroCita(erros, "xcodeproj: deve ser '-' na plataforma sem-xcodeproj")

    def test_xcodeproj_traco_fora_da_plataforma_vale(self):
        erros = self._erros_com("sem-xcodeproj", _texto_plataforma("sem-xcodeproj", campos="-"), xcodeproj="-")
        self.assertEqual(erros, [])

    def test_xcodeproj_traco_no_ios_falha(self):
        erros = self._erros_com("ios-simulator", _texto_plataforma("ios-simulator"), xcodeproj="-")
        self.assertErroCita(erros, "xcodeproj: deve terminar em .xcodeproj")

    def test_xcodeproj_exige_extensao(self):
        self.assertErroCita(self._erros(_perfil_valido(xcodeproj="DemoApp.xcworkspace")), "xcodeproj")

    def test_handoff_aceita_so_os_dois_valores(self):
        self.assertEqual(self._erros(_perfil_valido(handoff="nenhum")), [])
        self.assertErroCita(self._erros(_perfil_valido(handoff="qualquer")), "handoff")

    def test_branches_so_minusculas(self):
        self.assertErroCita(self._erros(_perfil_valido(branch_bug="fix/x")), "branch_bug")
        self.assertErroCita(self._erros(_perfil_valido(branch_outros="Feat")), "branch_outros")

    def test_testes_vazios_falham(self):
        self.assertErroCita(self._erros(_perfil_valido(testes_padrão="")), "testes_padrão")
        self.assertErroCita(self._erros(_perfil_valido(testes_caminhos="")), "testes_caminhos")

    def test_pilha_exige_itens_3_e_4(self):
        so_uma = "3. Swift e Foundation."
        self.assertErroCita(self._erros(_perfil_valido(pilha=so_uma)), "pilha")
        numeracao_errada = "3. Swift e Foundation.\n5. A plataforma."
        self.assertErroCita(self._erros(_perfil_valido(pilha=numeracao_errada)), "pilha")
        tres = "3. a\n4. b\n5. c"
        self.assertErroCita(self._erros(_perfil_valido(pilha=tres)), "pilha")

    def test_pilha_ignora_linhas_em_branco(self):
        self.assertEqual(self._erros(_perfil_valido(pilha="\n3. a\n\n4. b\n")), [])

    def test_chave_invalida_falha(self):
        self.assertErroCita(self._erros(_perfil_valido(chave="PROJ-(")), "chave")
        self.assertErroCita(self._erros(_perfil_valido(chave=".*")), "chave")
        self.assertErroCita(self._erros(_perfil_valido(chave="a{4294967296}")), "chave")

    def test_traco_so_vale_nos_campos_com_valor_vazio(self):
        for campo in ("testes_padrão", "testes_caminhos", "prefixo_worktree", "chave"):
            with self.subTest(campo):
                erros = self._erros(_perfil_valido(**{campo: "-"}))
                self.assertErroCita(erros, f"{campo}: '-' só é aceito em {_LISTA_COM_VALOR_VAZIO}")
        self.assertEqual(perfil.COM_VALOR_VAZIO, (
            "bases_proibidas", "teardown_extra", "xcodeproj", "preparo_worktree", "autorizacao_execucao",
            "handoff_pilha", "caminhos_sensíveis", "vermelho"))
        self.assertEqual(self._erros(_perfil_valido(bases_proibidas="-", teardown_extra="-")), [])

    def test_linha_nao_reconhecida_no_cabecalho_falha(self):
        for estranha in ("- base_padrão : master", "-base_padrão: master",
                         "  - base_padrão: master", "* base_padrão: master"):
            with self.subTest(estranha):
                with self.assertRaises(perfil.PerfilInvalido) as ctx:
                    perfil.carregar(self._gravar(_com_linha(_perfil_valido(), estranha)))
                self.assertIn(estranha, str(ctx.exception))

    def test_cli_validar(self):
        valido = self._gravar(_perfil_valido())
        ok = subprocess.run([sys.executable, str(SCRIPT), "validar", str(valido)], capture_output=True, text=True)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, "", ""))

        invalido = self._gravar(_perfil_valido(handoff=None, gatilho_banco="sync"), nome="invalido")
        ruim = subprocess.run([sys.executable, str(SCRIPT), "validar", str(invalido)], capture_output=True, text=True)
        self.assertEqual(ruim.returncode, 1)
        self.assertEqual(ruim.stdout, "")
        linhas = ruim.stderr.strip().splitlines()
        self.assertGreaterEqual(len(linhas), 3, ruim.stderr)  # nome diverge, handoff ausente, gatilho colide
        self.assertTrue(any("handoff" in linha for linha in linhas))

    def test_cli_validar_duplicata_conflitante_sai_com_1(self):
        conflitante = self._gravar(_com_linha(_perfil_valido(), "- base_padrão: master"))
        result = subprocess.run([sys.executable, str(SCRIPT), "validar", str(conflitante)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("base_padrão", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_validar_linha_nao_reconhecida_sai_com_1(self):
        estranho = self._gravar(_com_linha(_perfil_valido(), "* base_padrão: master"))
        result = subprocess.run([sys.executable, str(SCRIPT), "validar", str(estranho)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("linha não reconhecida", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_validar_arquivo_ausente_sai_com_1(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "validar", str(Path(self.tmp.name) / "nao-existe.md")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.strip())
        self.assertNotIn("Traceback", result.stderr)


class SelecaoTest(unittest.TestCase):
    """Seleção do perfil pelo repositório git do cwd ou pelo nome; usa repositórios e worktrees git reais."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name)  # sem resolver: no macOS fica sob /var, symlink para /private/var
        self.perfis = self.raiz / "perfis"
        self.perfis.mkdir()

    def _git(self, repo: Path, *args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
             "-C", str(repo), *args],
            check=True, capture_output=True, text=True,
            env={k: v for k, v in os.environ.items() if k not in GIT_DO_AMBIENTE})

    def _repo(self, nome: str) -> Path:
        repo = self.raiz / "repos" / nome
        repo.mkdir(parents=True)
        self._git(repo, "init", "-q")
        self._git(repo, "commit", "--allow-empty", "-q", "-m", "init")
        return repo

    def _worktree(self, repo: Path, nome: str) -> Path:
        destino = self.raiz / "worktrees" / nome
        self._git(repo, "worktree", "add", "-q", str(destino))
        return destino

    def _perfil(self, nome: str, repo: Path | str, **sobrescritas: str | None) -> Path:
        caminho = self.perfis / f"{nome}.md"
        caminho.write_text(_perfil_valido(nome=nome, repositório=str(repo), **sobrescritas), encoding="utf-8")
        return caminho

    def _dois_repos(self) -> tuple[Path, Path]:
        repo_a, repo_b = self._repo("a"), self._repo("b")
        self._perfil("a", repo_a)
        self._perfil("b", repo_b)
        return repo_a, repo_b

    def test_selecionar_pelo_checkout_principal(self):
        repo_a, repo_b = self._dois_repos()
        self.assertEqual(perfil.selecionar(self.perfis, repo_a), self.perfis / "a.md")
        self.assertEqual(perfil.selecionar(self.perfis, repo_b), self.perfis / "b.md")

    def test_selecionar_de_dentro_de_worktree(self):
        repo_a, _ = self._dois_repos()
        worktree = self._worktree(repo_a, "wt-a")
        self.assertEqual(perfil.selecionar(self.perfis, worktree), self.perfis / "a.md")

    def test_selecionar_de_subdiretorio(self):
        repo_a, _ = self._dois_repos()
        subdiretorio = repo_a / "x" / "y"
        subdiretorio.mkdir(parents=True)
        self.assertEqual(perfil.selecionar(self.perfis, subdiretorio), self.perfis / "a.md")

    def test_selecionar_resolve_til_e_symlink(self):
        repo = self._repo("a")
        link = self.raiz / "link"
        link.symlink_to(repo)
        casos = {
            "caminho do tempfile sem resolver, cwd pelo realpath": (str(repo), Path(os.path.realpath(repo))),
            "repositório é symlink, cwd é o real": (str(link), repo),
            "repositório real, cwd pelo symlink": (str(repo), link),
            "til expandido": ("~/repos/a", repo),
        }
        for descricao, (gravado, cwd) in casos.items():
            with self.subTest(descricao), mock.patch.dict(os.environ, {"HOME": str(self.raiz)}):
                self._perfil("a", gravado)
                self.assertEqual(perfil.selecionar(self.perfis, cwd), self.perfis / "a.md")

    def test_repositorio_relativo_nao_casa_pelo_cwd_do_processo(self):
        repo = self._repo("a")
        self._perfil("a", "repos/a")  # inválido; relativo ao cwd do processo, seria um falso casamento
        self._perfil("b", repo)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.raiz)
        self.assertEqual(perfil.selecionar(self.perfis, repo), self.perfis / "b.md")

    def test_nome_explicito_vence_o_cwd(self):
        repo_a, _ = self._dois_repos()
        self.assertEqual(perfil.selecionar(self.perfis, repo_a, nome="b"), self.perfis / "b.md")

    def test_nome_inexistente_falha_com_candidatos(self):
        repo_a, _ = self._dois_repos()
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_a, nome="c")
        self.assertEqual(ctx.exception.candidatos, ["a", "b"])
        self.assertIn("c", ctx.exception.motivo)

    def test_nome_so_vale_para_perfil_da_pasta(self):
        repo_a, _ = self._dois_repos()
        (self.perfis / "README.md").write_text("# Perfis\n", encoding="utf-8")
        for nome in ("README", "../perfis/a", "a.md", ""):
            with self.subTest(nome), self.assertRaises(perfil.SelecaoIndefinida) as ctx:
                perfil.selecionar(self.perfis, repo_a, nome=nome)
            self.assertEqual(ctx.exception.candidatos, ["a", "b"])

    def test_nome_de_perfil_invalido_falha_sem_candidatos(self):
        repo_a, _ = self._dois_repos()
        self._perfil("a", repo_a, handoff=None)
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_a, nome="a")
        self.assertIn("handoff", ctx.exception.motivo)
        self.assertEqual(ctx.exception.candidatos, [])

    def test_sem_perfil_para_o_repo_falha(self):
        self._dois_repos()
        repo_c = self._repo("c")
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_c)
        self.assertEqual(ctx.exception.candidatos, ["a", "b"])

    def test_perfil_invalido_de_outro_repo_nao_e_candidato(self):
        repo_a, repo_b = self._dois_repos()
        self._perfil("b", repo_b, handoff=None)
        repo_c = self._repo("c")
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_c)
        self.assertEqual(ctx.exception.candidatos, ["a"])

    def test_dois_perfis_mesmo_repo_falha(self):
        repo_a, _ = self._dois_repos()
        self._perfil("b", repo_a)
        self._perfil("c", self._repo("c"))
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_a)
        self.assertEqual(ctx.exception.candidatos, ["a", "b"])
        self.assertTrue(ctx.exception.motivo.endswith(": a;b"), ctx.exception.motivo)

    def test_dois_perfis_mesmo_repo_so_o_valido_e_candidato(self):
        repo_a, _ = self._dois_repos()
        self._perfil("b", repo_a, handoff=None)
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_a)
        self.assertEqual(ctx.exception.candidatos, ["a"])

    def test_perfil_casado_invalido_falha(self):
        repo_a, _ = self._dois_repos()
        self._perfil("a", repo_a, handoff=None)
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_a)
        self.assertIn("handoff", ctx.exception.motivo)
        self.assertEqual(ctx.exception.candidatos, [])

    def test_selecionar_com_plataforma_inexistente_falha(self):
        repo_a, _ = self._dois_repos()
        self._perfil("a", repo_a, plataforma="ios-simulador")
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_a)
        self.assertIn("inválido", ctx.exception.motivo)
        self.assertIn("ios-simulador.md", ctx.exception.motivo)

    def test_perfil_ilegivel_nao_casa_nem_e_candidato(self):
        repo_a, _ = self._dois_repos()
        repo_c = self._repo("c")
        conflitante = _com_linha(_perfil_valido(nome="quebrado", repositório=str(repo_c)), "- base_padrão: master")
        (self.perfis / "quebrado.md").write_text(conflitante, encoding="utf-8")
        (self.perfis / "binario.md").write_bytes(b"\xff\xfe")
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_c)
        self.assertEqual(ctx.exception.candidatos, ["a", "b"])
        self.assertIn("quebrado", ctx.exception.motivo)
        self.assertIn("binario", ctx.exception.motivo)
        self.assertEqual(perfil.selecionar(self.perfis, repo_a), self.perfis / "a.md")

    def test_fora_de_git_falha(self):
        self._dois_repos()
        solto = self.raiz / "solto"
        solto.mkdir()
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, solto)
        self.assertEqual(ctx.exception.motivo, "fora de repositório git")
        self.assertEqual(ctx.exception.candidatos, ["a", "b"])

    def test_git_ausente_falha_com_motivo(self):
        repo_a, _ = self._dois_repos()
        with mock.patch.dict(os.environ, {"PATH": ""}), self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.perfis, repo_a)
        self.assertIn("git", ctx.exception.motivo)
        self.assertNotEqual(ctx.exception.motivo, "fora de repositório git")
        self.assertEqual(ctx.exception.candidatos, ["a", "b"])

    def test_git_do_ambiente_nao_desvia_a_selecao(self):
        repo_a, repo_b = self._dois_repos()
        for variavel in ("GIT_DIR", "GIT_COMMON_DIR"):
            with self.subTest(variavel), mock.patch.dict(os.environ, {variavel: str(repo_b / ".git")}):
                self.assertEqual(perfil.selecionar(self.perfis, repo_a), self.perfis / "a.md")

    def test_saida_inesperada_do_git_falha_fechado(self):
        repo_a, _ = self._dois_repos()
        for saida in (".git\n", "", "\n", "/x/.git\n/y/.git\n"):
            with self.subTest(saida):
                resposta = subprocess.CompletedProcess([], 0, stdout=saida, stderr="")
                with mock.patch("subprocess.run", return_value=resposta), \
                        self.assertRaises(perfil.SelecaoIndefinida) as ctx:
                    perfil.selecionar(self.perfis, repo_a)
                self.assertIn("saída inesperada do git", ctx.exception.motivo)
                self.assertEqual(ctx.exception.candidatos, ["a", "b"])

    def test_pasta_de_perfis_ausente_falha(self):
        repo_a = self._repo("a")
        with self.assertRaises(perfil.SelecaoIndefinida) as ctx:
            perfil.selecionar(self.raiz / "nao-existe", repo_a)
        self.assertEqual(ctx.exception.candidatos, [])

    def _cli(self, *args: str | Path) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "selecionar", *map(str, args)],
                              capture_output=True, text=True)

    def test_cli_selecionar(self):
        repo_a, _ = self._dois_repos()
        repo_c = self._repo("c")

        ok = self._cli("--cwd", repo_a, "--perfis", self.perfis)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, f"{self.perfis / 'a.md'}\n", ""))

        por_nome = self._cli("--cwd", repo_a, "--nome", "b", "--perfis", self.perfis)
        self.assertEqual((por_nome.returncode, por_nome.stdout, por_nome.stderr),
                         (0, f"{self.perfis / 'b.md'}\n", ""))

        sem_perfil = self._cli("--cwd", repo_c, "--perfis", self.perfis)
        self.assertEqual(sem_perfil.returncode, 2)
        self.assertEqual(sem_perfil.stderr, "")
        motivo, candidatos = sem_perfil.stdout.splitlines()
        self.assertTrue(motivo.startswith("motivo: ") and len(motivo) > len("motivo: "), motivo)
        self.assertEqual(candidatos, "candidatos: a;b")

    def test_cli_selecionar_sem_candidatos_imprime_linha_vazia(self):
        repo_a, _ = self._dois_repos()
        self._perfil("a", repo_a, handoff=None)
        ruim = self._cli("--cwd", repo_a, "--perfis", self.perfis)
        self.assertEqual(ruim.returncode, 2)
        motivo, candidatos = ruim.stdout.splitlines()
        self.assertIn("handoff", motivo)
        self.assertEqual(candidatos, "candidatos: ")

    def test_cli_selecionar_fora_de_git_sai_com_2(self):
        self._dois_repos()
        solto = self.raiz / "solto"
        solto.mkdir()
        result = self._cli("--cwd", solto, "--perfis", self.perfis)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout.splitlines(), ["motivo: fora de repositório git", "candidatos: a;b"])
        self.assertNotIn("Traceback", result.stderr)

    def _cli_com_ambiente(self, ambiente: dict[str, str], *args: str | Path) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k != "FIRE_PROJETOS"}
        env.update(ambiente)
        return subprocess.run([sys.executable, str(SCRIPT), "selecionar", *map(str, args)],
                              capture_output=True, text=True, env=env)

    def test_cli_selecionar_usa_fire_projetos_como_pasta_de_perfis(self):
        repo_a, _ = self._dois_repos()
        ok = self._cli_com_ambiente({"FIRE_PROJETOS": str(self.perfis)}, "--cwd", repo_a)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, f"{self.perfis / 'a.md'}\n", ""))

        outra = self.raiz / "outra"
        outra.mkdir()
        explicita = self._cli_com_ambiente({"FIRE_PROJETOS": str(self.perfis)}, "--cwd", repo_a, "--perfis", outra)
        self.assertEqual(explicita.returncode, 2)  # --perfis explícito vence o ambiente
        self.assertEqual(explicita.stdout.splitlines()[1], "candidatos: ")

    def test_cli_selecionar_com_fire_projetos_vazio_usa_a_pasta_da_skill(self):
        repo_a, _ = self._dois_repos()
        padrao = self._cli("--cwd", repo_a, "--perfis", SCRIPTS.parent / "projetos")
        vazio = self._cli_com_ambiente({"FIRE_PROJETOS": ""}, "--cwd", repo_a)
        self.assertEqual(padrao.returncode, 2)  # o repositório temporário não é o do perfil da skill
        self.assertEqual((vazio.returncode, vazio.stdout, vazio.stderr), (2, padrao.stdout, ""))
        self.assertNotIn("a;b", vazio.stdout)

    def test_cli_erro_de_uso_sai_com_1_e_nao_com_o_2_da_selecao_indefinida(self):
        for argumentos in ((), ("selecionar",), ("selecionar", "--perfis", self.perfis), ("validar",)):
            with self.subTest(argumentos):
                result = subprocess.run([sys.executable, str(SCRIPT), *map(str, argumentos)],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("motivo:", result.stdout)
                self.assertEqual(result.stdout, "")
                self.assertIn("usage:", result.stderr)
                self.assertNotIn("Traceback", result.stderr)


NOTA = "- 2026-11-12T12:00:00Z projeto: demo-ios de /x/projetos/demo-ios.md"


class ExecucaoTest(unittest.TestCase):
    """`perfil_da_execucao`: o projeto de uma execução existente, pela nota de `run.md` e a cópia `projeto.md`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name)
        self.perfis = self.raiz / "perfis"
        self.perfis.mkdir()

    def _execucao(self, notas: list[str], copia: str | None, run_md: bool = True) -> Path:
        run_dir = self.raiz / "run"
        run_dir.mkdir()
        if run_md:
            linhas = ["# Fire PROJ-1", "- protocolo: fire-multiharness/1", "## Notas", *notas]
            (run_dir / "run.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")
        if copia is not None:
            (run_dir / "projeto.md").write_text(copia, encoding="utf-8")
        return run_dir

    def _motivo(self, run_dir: Path, **kw) -> str:
        with self.assertRaises(perfil.ExecucaoIndefinida) as ctx:
            perfil.perfil_da_execucao(run_dir, self.perfis, **kw)
        return ctx.exception.motivo

    def test_copia_valida_devolve_nome_e_copia(self):
        run_dir = self._execucao([NOTA], _perfil_valido())
        self.assertEqual(perfil.perfil_da_execucao(run_dir, self.perfis),
                         ("demo-ios", Path(os.path.abspath(run_dir / "projeto.md"))))

    def test_copia_congelada_antiga_continua_valida(self):
        atual = (perfil.PLATAFORMAS.parent / "projetos" / "demo-ios.md").read_text(encoding="utf-8")
        self.assertNotIn("preparo_worktree", atual)
        self.assertNotIn("autorizacao_execucao", atual)
        run_dir = self._execucao([NOTA], atual)
        self.assertEqual(perfil.perfil_da_execucao(run_dir, self.perfis),
                         ("demo-ios", Path(os.path.abspath(run_dir / "projeto.md"))))

    def test_nota_no_formato_antigo_vale(self):
        run_dir = self._execucao(["- 2026-11-12T12:00:00Z projeto: demo-ios"], _perfil_valido())
        self.assertEqual(perfil.perfil_da_execucao(run_dir, self.perfis)[0], "demo-ios")

    def test_copia_com_nome_diferente_da_nota_falha(self):
        run_dir = self._execucao(["- 2026-11-12T12:00:00Z projeto: outro de /x"], _perfil_valido())
        motivo = self._motivo(run_dir)
        self.assertIn("inválido", motivo)
        self.assertIn("nome", motivo)

    def test_copia_invalida_falha(self):
        motivo = self._motivo(self._execucao([NOTA], _perfil_valido(handoff=None)))
        self.assertIn("inválido", motivo)
        self.assertIn("handoff", motivo)

    def test_copia_ilegivel_falha(self):
        self.assertIn("ilegível", self._motivo(self._execucao([NOTA], "lixo sem formato\n")))

    def test_copia_com_plataforma_ausente_vazia_falha(self):
        vazio = self.raiz / "plataformas-vazias"
        vazio.mkdir()
        self.assertIn("plataforma", self._motivo(self._execucao([NOTA], _perfil_valido()), plataformas=vazio))

    def test_nota_sem_copia_falha(self):
        motivo = self._motivo(self._execucao([NOTA], None))
        self.assertIn("sem", motivo)
        self.assertIn("projeto.md", motivo)

    def test_copia_sem_nota_falha(self):
        self.assertIn("sem nota projeto:", self._motivo(self._execucao([], _perfil_valido())))

    def test_notas_conflitantes_falham(self):
        outra = "- 2026-11-12T12:00:01Z projeto: demo-uikit de /y"
        self.assertIn("conflitantes", self._motivo(self._execucao([NOTA, outra], _perfil_valido())))

    def test_sem_run_md_falha(self):
        self.assertIn("run.md", self._motivo(self._execucao([], None, run_md=False)))

    def test_legado_usa_demo_ios_da_pasta_de_perfis(self):
        (self.perfis / "demo-ios.md").write_text(_perfil_valido(), encoding="utf-8")
        run_dir = self._execucao([], None)
        self.assertEqual(perfil.perfil_da_execucao(run_dir, self.perfis),
                         ("demo-ios", Path(os.path.abspath(self.perfis / "demo-ios.md"))))

    def test_legado_sem_perfil_falha(self):
        motivo = self._motivo(self._execucao([], None))
        self.assertIn("perfil legado", motivo)
        self.assertIn("não existe", motivo)

    def test_legado_invalido_falha(self):
        (self.perfis / "demo-ios.md").write_text(_perfil_valido(handoff=None), encoding="utf-8")
        self.assertIn("inválido", self._motivo(self._execucao([], None)))

    def test_nota_de_qualificacao_nao_e_nota_de_projeto(self):
        (self.perfis / "demo-ios.md").write_text(_perfil_valido(), encoding="utf-8")
        run_dir = self._execucao(["- 2026-11-12T12:00:00Z qualificação de projeto: demo-uikit"], None)
        self.assertEqual(perfil.perfil_da_execucao(run_dir, self.perfis)[0], "demo-ios")

    def _cli(self, *args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "execucao", *map(str, args)],
                              capture_output=True, text=True, env=env)

    def test_cli_execucao(self):
        run_dir = self._execucao([NOTA], _perfil_valido())
        ok = self._cli(run_dir, "--perfis", self.perfis)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr),
                         (0, f"projeto: demo-ios\nperfil: {os.path.abspath(run_dir / 'projeto.md')}\n", ""))
        (run_dir / "projeto.md").unlink()
        ruim = self._cli(run_dir, "--perfis", self.perfis)
        self.assertEqual(ruim.returncode, 2)
        self.assertTrue(ruim.stdout.startswith("motivo: "))
        self.assertEqual(ruim.stderr, "")

    def test_cli_execucao_legado_usa_fire_projetos(self):
        outra = self.raiz / "outra"
        outra.mkdir()
        (outra / "demo-ios.md").write_text(_perfil_valido(), encoding="utf-8")
        run_dir = self._execucao([], None)
        env = {**os.environ, "FIRE_PROJETOS": str(outra)}
        result = self._cli(run_dir, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"perfil: {os.path.abspath(outra / 'demo-ios.md')}\n", result.stdout)

    def test_cli_execucao_erro_de_uso_sai_com_1(self):
        result = self._cli()
        self.assertEqual((result.returncode, result.stdout), (1, ""))


if __name__ == "__main__":
    unittest.main()
