#!/usr/bin/env python3
"""Monta o pedido de um papel a partir do modelo em `skills/fire/pedidos/` e dos arquivos da execução.

O modelo tem campos `{{nome}}` e blocos `{{#nome}}...{{/nome}}`, que ficam só quando a condição vale. Ao texto
preenchido, `assemble` acrescenta `pedidos/comum.md` e `pedidos/hosts/<host>.md` e grava o pedido em
`<run_dir>/pedidos/`. Quem chama é `request.py assemble`, que confere o arquivo gravado antes do envio.

No Crítico, no Revisor e no Piloto, os trechos que a skill também usa (o modelo de `contract-rN-critica.md`, o de
`review-NN.md`, a política e os tetos do auto drive, o modelo de `piloto-NN.md`) são lidos da skill a cada pedido:
trecho ausente ou repetido sai com 2."""
from __future__ import annotations

import json
import re
import os
import shlex
import subprocess
from pathlib import Path

import appearance
import final
import request
import rounds

MODELOS = Path(__file__).resolve().parent.parent / "pedidos"
BLOCO = re.compile(r"\{\{#([a-z_]+)\}\}(.*?)\{\{/\1\}\}", re.S)
CAMPO = re.compile(r"\{\{([a-z_]+)\}\}")
NOTA_TESTE_ALVO = re.compile(r"^- \S+ teste_alvo efetivo: (.+?)\s*$", re.M)
INDICE_PADRAO = "_docs/ddd/state/ontology-index.jsonl"
DOMINIO_PADRAO = "DemoAppTests/DomainInvariants"
ONTOLOGIA_MUDA = re.compile(r"^- (cria|muda|aposenta):", re.M)
ONTOLOGIA_EVIDENCIA = re.compile(r"^- (cria|muda):", re.M)
VARIANTES = {"Planejador": "retry", "Programador": "retry", "QA": "reask",  # seguimento ao mesmo worker; `gate` é pedido novo
             "Crítico": "retry", "Revisor": "retry", "Piloto": "retry"}
CRITERIO = ("relatório gravado na saída antes de responder; depois responda FIRE-DONE {saida} ou, se não der, "
            "FIRE-BLOCKED {saida} com motivo, evidência e ação necessária")

TICKET_TITULO = re.compile(r"^# (\S+) (.+?)\s*$", re.M)
CONTRATO_N = re.compile(r"contract-r(\d+)\.md")
BASE = re.compile(r"(\S+) @ ([0-9a-f]{7,40})")
CRITERIO_REASK = ("relatório com - execução, - rodada, - contrato, - commit, - veredito: PASS|FAIL|BLOCKED e uma "
                  "linha | En | resultado | evidence/r{nn}-<arquivo> | por expectativa; depois responda "
                  "FIRE-DONE {saida} ou FIRE-BLOCKED {saida}")


SKILL = MODELOS.parent / "SKILL.md"
AUTODRIVE = MODELOS.parent / "modos" / "autodrive.md"
REVISAO = MODELOS.parent / "modos" / "revisao.md"
REVIEW = final.REVIEW
GATE_PILOTO = re.compile(r"contrato|limite|decisao|review-(\d{2})")
LACUNA = re.compile(r"- (lacuna (?:aberta|resolvida)): (.*)")
DIARIO = re.compile(r"^\|\s*(\d{4}-\d\d-\d\dT[\d:]+Z)\s*\|[^|]*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|[^|]*\|\s*([^|]*?)\s*\|",
                    re.M)
CATALOGO_REVIEW = ["Corrigir uma seleção (`resposta:` com os ids, ex.: `corrigir F1 F2`)", "Aprovar sem correções"]
FALHA = "Falha (rótulo reservado do Piloto; o motivo vai em `resposta:`)"
TETOS = {"contrato": ("No máximo 3 revisões de contrato",),  # itens de `## Tetos` que afetam cada gate
         "review": ("No máximo 3 revisões de código", "No máximo uma rodada de correção só de `menor`"),
         "limite": ("Rodadas:",), "decisao": ("A regra da skill de duas tentativas",)}


class Falta(Exception):
    """Dado da execução que impede o pedido e que o Orquestrador corrige (saída 1 de `request.py assemble`)."""


def preencher(modelo: str, campos: dict[str, str], ligados: set[str]) -> str:
    texto = modelo
    while BLOCO.search(texto):  # bloco dentro de bloco
        texto = BLOCO.sub(lambda bloco: bloco[2] if bloco[1] in ligados else "", texto)

    def valor(campo: re.Match[str]) -> str:
        if campo[1] not in campos:
            raise request.Uso(f"campo sem valor: {{{{{campo[1]}}}}}")
        return campos[campo[1]]

    return re.sub(r"\n{3,}", "\n\n", CAMPO.sub(valor, texto))


def trecho(arquivo: Path, padrao: str) -> str:
    """O único trecho de `arquivo` que casa `padrao` (o grupo 1, se houver); ausente ou repetido é `Uso`."""
    achados = re.findall(padrao, arquivo.read_text(encoding="utf-8"), re.M | re.S)
    if len(achados) != 1:
        raise request.Uso(f"{arquivo.name}: {len(achados)} trechos para {padrao!r}, esperado 1")
    return achados[0]


def comando_efetivo(ex: rounds.Execucao, campo: str) -> str:
    """`teste_alvo` ou `gate_canônico` como a execução roda: o da última nota `<campo> efetivo:`, sem troca; senão o
    do perfil, com `{WORKTREE}` trocado pela worktree e o placeholder da plataforma pelo UDID de `ambiente.md` quando
    vem depois de `id=`, ou por `fire-<execução>` (o nome que o `step.py gate` usa)."""
    if campo == "gate_canônico":
        return rounds.comando_do_gate(ex)
    if efetivo := NOTA_TESTE_ALVO.findall(ex.texto):
        return efetivo[-1]
    comando, marca = ex.perfil[campo], ex.placeholder
    if marca != "-":
        partes = comando.split(marca)
        comando = partes[0]
        for parte in partes[1:]:
            if comando.endswith("id="):
                if not ex.destinos:
                    raise Falta(f"ambiente.md sem UDID para o {campo}")
                comando += sorted(ex.destinos)[0]
            else:
                comando += f"fire-{ex.id}"
            comando += parte
    return request.project.trocar_worktree(comando, ex.worktree)


def _cabecalho(run: dict[str, str], diretorio: str, saida: Path) -> dict[str, str]:
    return {"execucao": run.get("execução", ""), "fase": run.get("fase", ""), "rodada": run.get("rodada", ""),
            "contrato": run.get("contrato", ""), "diretorio": diretorio, "saida": str(saida),
            "criterio": CRITERIO.format(saida=saida)}


LIMITE_PADRAO = 5
DECISAO_LIMITE = re.compile(r'^- \S+ limite \S+(?: \[limite\])?(?: \(piloto\))?: "(.*)"$', re.M)


def limite_rodadas(texto_run: str) -> int:
    """Limite de rodadas vigente: o padrão de 5, ou o total da última decisão `limite` de `## Decisões` (o último
    número da resposta, maior que o anterior); sem número legível, soma 5 por decisão `limite`."""
    limite = LIMITE_PADRAO
    for resposta in DECISAO_LIMITE.findall(final.secao(texto_run, "Decisões")):
        numeros = [int(n) for n in re.findall(r"\d+", resposta)]
        limite = numeros[-1] if numeros and numeros[-1] > limite else limite + 5
    return limite


def _envoltorio(ex: rounds.Execucao, campos: dict[str, str], ligados: set[str]) -> None:
    if (envoltorio := ex.perfil.get("envoltorio", "-")) != "-":
        campos["envoltorio"] = envoltorio
        ligados.add("envoltorio")


def _comum(papel: str, ex: rounds.Execucao, run: dict[str, str], run_dir: Path,
           campos: dict[str, str], ligados: set[str]) -> None:
    """Literais de Programador e QA: `Trabalhe só em`, a rodada contra o limite, a autorização do papel e os
    obstáculos de rodadas anteriores."""
    _envoltorio(ex, campos, ligados)
    campos["trabalhe_so"] = request.TRABALHE_SO
    campos["rodadas"] = (f"Esta é a rodada {ex.nn} de até {limite_rodadas((run_dir / 'run.md').read_text(encoding='utf-8'))}"
                         "; passado o limite, o humano decide se o Fire continua.")
    if ex.perfil.get("autorizacao_execucao") == "contrato":
        campos["autorizacao"] = request.AUTORIZACAO[papel]
        ligados.add("autorizacao")
    if linhas := request.obstaculos(run_dir, papel, run)[0]:
        campos["obstaculos"] = "\n".join(f"- {linha}" for linha in linhas)
        ligados.add("obstaculos")


def _programador(run_dir: Path, variante: str | None) -> tuple[str, dict[str, str], set[str]]:
    ex = rounds.Execucao(run_dir, "teste_alvo", "gate_canônico")
    contrato = ex.contrato()
    arquivos = [linha.strip() for linha in final.secao(contrato, "Arquivos").splitlines()
                if linha.strip().startswith("- ")]
    if not arquivos:
        raise Falta("contrato sem ## Arquivos")
    pilha = ex.perfil.get("pilha", "").splitlines()
    if len(pilha) != 2:
        raise Falta(f"projeto.md: ## Pilha precisa de duas linhas, tem {len(pilha)}")
    sufixo = "-retry" if variante == "retry" else ""
    campos = {**_cabecalho(ex.run, ex.worktree, ex.insumos / f"round-{ex.nn}-build{sufixo}.md"),
              "implementacao": str(ex.insumos / "implementacao.md"), "ticket": str(ex.insumos / "ticket.md"),
              "arquivos": "\n".join(arquivos), "pilha": "\n".join(pilha),
              "teste_alvo": comando_efetivo(ex, "teste_alvo"), "gate": comando_efetivo(ex, "gate_canônico")}
    ligados: set[str] = set()
    conhecimento = final.secao(contrato, "Conhecimento").strip()
    if conhecimento and conhecimento != "-":
        ligados.add("conhecimento")
    if ex.perfil.get("ontologia") == "sim" and ONTOLOGIA_MUDA.search(final.secao(contrato, "Ontologia")):
        ligados.add("ontologia")
        campos["dominio_ontologia"] = dominio_da_ontologia(ex.run.get("repositório", ""), _base(ex.run)[2])
    _comum("Programador", ex, ex.run, run_dir, campos, ligados)
    return f"programador-r{ex.nn}{sufixo}", campos, ligados


def codigo_do_gate(texto_run: str, nn: str) -> str | None:
    """O código da última nota `gate rNN:` de `run.md`, ou `None` sem nota."""
    return next(iter(reversed(re.findall(rf"^- \S+ gate r{nn}: (\d+)\s*$", texto_run, re.M))), None)


def _log_do_gate(run_dir: Path, nn: str) -> Path:
    return run_dir / "evidence" / f"r{nn}-gate-orquestrador.txt"


def _correcao_rapida(run_dir: Path) -> tuple[str, dict[str, str], set[str]]:
    """Variante `gate` do Programador (`modos/revisao.md`, "Correção rápida"): um worker novo conserta o que o gate
    apontou. O log vai para `<insumos>`, porque o Programador não recebe o `run_dir`."""
    ex = rounds.Execucao(run_dir, "teste_alvo", "gate_canônico")
    if codigo_do_gate(ex.texto, ex.nn) in (None, "0"):
        raise Falta(f"gate r{ex.nn} sem falha registrada: a correção rápida parte do gate vermelho")
    k = next((k for k in (1, 2) if not (ex.insumos / f"gate-r{ex.nn}-correcao-{k}.md").exists()), None)
    if k is None:
        raise Falta(f"duas correções rápidas já feitas em r{ex.nn}: leve o caso ao gate decisao")
    log = ex.insumos / f"gate-r{ex.nn}-correcao-{k}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    request.gravar_atomico(log, _log_do_gate(run_dir, ex.nn).read_bytes())
    campos = {**_cabecalho(ex.run, ex.worktree, log.with_suffix(".md")), "tentativa": str(k), "gate_log": str(log),
              "gate": comando_efetivo(ex, "gate_canônico"), "teste_alvo": comando_efetivo(ex, "teste_alvo"),
              "implementacao": str(ex.insumos / "implementacao.md"), "trabalhe_so": request.TRABALHE_SO}
    ligados: set[str] = set()
    _envoltorio(ex, campos, ligados)
    if ex.perfil.get("autorizacao_execucao") == "contrato":
        campos["autorizacao"] = request.AUTORIZACAO["Programador"]
        ligados.add("autorizacao")
    return f"programador-r{ex.nn}-gate-{k}", campos, ligados


def _recursos(run_dir: Path) -> str:
    """Linhas de recurso de `ambiente.md`: as que vêm depois de `worktree` e antes de `teardown`."""
    arquivo, linhas, dentro = run_dir / "ambiente.md", [], False
    for linha in arquivo.read_text(encoding="utf-8").splitlines() if arquivo.is_file() else []:
        if not (casou := request.CAMPO_RUN.fullmatch(linha.strip())):
            continue
        if casou[1].strip() == "teardown":
            break
        if dentro:
            linhas.append(linha.strip())
        dentro = dentro or casou[1].strip() == "worktree"
    return "\n".join(linhas) or "-"


def _qa(run_dir: Path, variante: str | None) -> tuple[str, dict[str, str], set[str]]:
    ex = rounds.Execucao(run_dir, "teste_alvo")
    commit = rounds.head(ex.worktree)
    if not commit:
        raise Falta(f"HEAD ilegível em {ex.worktree}")
    if not re.search(rf"^- \S+ build r{ex.nn}: rounds\.py 0\s*$", ex.texto, re.M):
        raise Falta(f"build r{ex.nn} sem nota: rode step.py build")
    sufixo = "-reask" if variante == "reask" else ""
    saida = run_dir / f"round-{ex.nn}-qa{sufixo}.md"
    campos = {**_cabecalho(ex.run, ex.worktree, saida), "commit": commit,
              "contrato_caminho": str(run_dir / ex.run["contrato"]), "recursos": _recursos(run_dir),
              "run_dir": str(run_dir), "prefixo": f"evidence/r{ex.nn}-",
              "teste_alvo": comando_efetivo(ex, "teste_alvo")}
    if variante == "reask":
        campos["criterio"] = CRITERIO_REASK.format(nn=ex.nn, saida=saida)
    ligados = {"commit"}
    if ex.perfil.get("ontologia") == "sim" and ONTOLOGIA_EVIDENCIA.search(final.secao(ex.contrato(), "Ontologia")):
        ligados.add("ontologia")
    try:
        appearance.tabela(ex.contrato())
        ligados.add("aparencia")
    except appearance.Uso:
        pass
    _comum("QA", ex, ex.run, run_dir, campos, ligados)
    return f"qa-r{ex.nn}{sufixo}", campos, ligados


def _perfil(run_dir: Path) -> dict[str, str]:
    projeto = run_dir / "projeto.md"
    if not projeto.is_file():
        raise request.Uso(f"projeto.md ausente: {projeto}")
    return request.project.carregar(projeto)


def _campos_da_ontologia(repo: str, sha: str, campos: tuple[str, ...]) -> list[str] | None:
    """Os campos de texto do `ontologia.json` em `<sha>`, ou `None` em base sem o arquivo. `ontologia.json` que existe e
    não dá um dos campos é erro, não motivo para cair no caminho padrão. Lê só pelo SHA, nunca pelo checkout."""
    arvore = subprocess.run(["git", "-C", repo, "ls-tree", "--name-only", sha, "--", "ontologia.json"],
                            capture_output=True, text=True)
    if arvore.returncode:  # SHA ausente ou repositório inválido não é "base sem ontologia"
        raise Falta(f"base {sha} ilegível em {repo or '(repositório vazio)'}: {arvore.stderr.strip()}")
    if not arvore.stdout.strip():
        return None
    lido = subprocess.run(["git", "-C", repo, "show", f"{sha}:ontologia.json"], capture_output=True)
    if lido.returncode:
        raise Falta(f"ontologia.json ilegível em {sha}: {lido.stderr.decode(errors='replace').strip()}")
    try:
        dados = json.loads(lido.stdout)  # bytes: UTF-8 inválido também é ValueError
    except ValueError:
        dados = None
    valores = []
    for campo in campos:
        valor = dados.get(campo) if isinstance(dados, dict) else None
        if not isinstance(valor, str) or not valor.strip():
            raise Falta(f"ontologia.json em {sha} sem o campo `{campo}` (texto com o caminho), com JSON inválido ou fora de UTF-8")
        valores.append(valor.strip())
    return valores


def indice_da_ontologia(repo: str, sha: str) -> str:
    """O caminho do índice da ontologia na base; em base sem `ontologia.json`, o caminho padrão (o arquivo ausente na
    base vira nota no contrato)."""
    lido = _campos_da_ontologia(repo, sha, ("indice",))
    return lido[0] if lido else INDICE_PADRAO


def dominio_da_ontologia(repo: str, sha: str) -> str:
    """A pasta das regras na base, `<testes>/<dominio>` do `ontologia.json`; sem o arquivo, a pasta padrão."""
    lido = _campos_da_ontologia(repo, sha, ("testes", "dominio"))
    return "/".join(lido) if lido else DOMINIO_PADRAO


def _ontologia(perfil_dados: dict[str, str], run: dict[str, str], sha: str, campos: dict[str, str],
               ligados: set[str]) -> None:
    """Só com `ontologia: sim` no perfil o pedido fala de ontologia."""
    if perfil_dados.get("ontologia") != "sim":
        return
    repo = run.get("repositório", "")
    campos.update(indice_ontologia=indice_da_ontologia(repo, sha), dominio_ontologia=dominio_da_ontologia(repo, sha))
    ligados.add("ontologia")


def _planejador(run_dir: Path, variante: str | None) -> tuple[str, dict[str, str], set[str]]:
    run, texto = request.ler_run(run_dir)
    numero = CONTRATO_N.fullmatch(run.get("contrato", ""))
    base = BASE.fullmatch(run.get("base", ""))
    ticket = run_dir / "ticket.md"
    titulo = TICKET_TITULO.search(ticket.read_text(encoding="utf-8")) if ticket.is_file() else None
    if not numero or not base or not titulo:
        raise Falta("run.md precisa de contrato: contract-rN.md e base: <branch> @ <SHA>, e ticket.md da linha "
                    "# <TICKET> <título>")
    perfil_dados, n = _perfil(run_dir), int(numero[1])
    campos = {**_cabecalho(run, str(run_dir), run_dir / run["contrato"]), "chave": titulo[1], "n": str(n),
              "ticket": str(ticket), "repositorio": run.get("repositório", ""), "base": base[1], "sha": base[2],
              "gatilho_banco": perfil_dados.get("gatilho_banco", "banco")}
    ligados: set[str] = set()
    _ontologia(perfil_dados, run, base[2], campos, ligados)
    if (caminhos := perfil_dados.get("conhecimento", "-")) != "-":
        campos["conhecimento"] = " ".join(shlex.quote(c) for c in caminhos.split(";"))
        ligados.add("conhecimento")
    if (comando := perfil_dados.get("conhecimento_comando", "-")) != "-":
        campos["conhecimento_comando"] = f'{comando} {shlex.quote(f"{titulo[1]} {titulo[2]}")}'
        ligados.add("conhecimento_comando")
    if "ontologia" in ligados and re.search(r"^- \S+ ontologia: indisponível na base", texto, re.M):
        ligados.add("ontologia_indisponivel")
    if n > 1:
        campos["contrato_anterior"] = str(run_dir / f"contract-r{n - 1}.md")
        ligados.add("revisao")
    else:
        ligados.add("primeira")  # a consulta repete o título da tarefa: só a r1 a faz
    sufixo = "-retry" if variante == "retry" else ""
    return f"planejador-r{n}{sufixo}", campos, ligados


def _sonda(run_dir: Path, variante: str | None) -> tuple[str, dict[str, str], set[str]]:
    ex = rounds.Execucao(run_dir, aceita_00=True)
    plataforma = ex.perfil.get("plataforma", "")
    sonda = request.project.carregar(request.project.arquivo_da_plataforma(plataforma)).get("sonda") if plataforma else None
    if not sonda:
        raise Falta(f"plataforma sem sonda: {plataforma or '-'}")
    campos = {**_cabecalho(ex.run, ex.worktree, run_dir / "sonda.md"), "skill": str(Path(__file__).resolve().parent.parent),
              "worktree": ex.worktree, "insumos": str(ex.insumos), "run_dir": str(run_dir), "sonda": sonda}
    return "sonda", campos, set()


def _base(run: dict[str, str]) -> re.Match[str]:
    if not (base := BASE.fullmatch(run.get("base", ""))):
        raise Falta("run.md precisa de base: <branch> @ <SHA>")
    return base


def _testes_alterados(worktree: str, caminhos: str, intervalo: str) -> list[str]:
    """Arquivos de teste que já existiam no início do intervalo e mudaram ou sumiram; o renomeado conta como apagado."""
    feito = rounds.git(worktree, "diff", "--name-status", "-z", "--no-renames", "--diff-filter=MD", intervalo, "--", caminhos)
    if feito.returncode != 0:
        raise Falta(f"git diff falhou no intervalo {intervalo}: {feito.stderr.strip()}")
    partes = feito.stdout.split("\0")
    return [f"`{nome}`" + (" (apagado)" if estado == "D" else "") for estado, nome in zip(partes[::2], partes[1::2])]


def _design(run_dir: Path, campos: dict[str, str], ligados: set[str]) -> None:
    if (run_dir / "design").is_dir():
        campos["design"] = str(run_dir / "design")
        ligados.add("design")


def _critico(run_dir: Path, variante: str | None) -> tuple[str, dict[str, str], set[str]]:
    run, _ = request.ler_run(run_dir)
    if not (numero := CONTRATO_N.fullmatch(run.get("contrato", ""))):
        raise Falta("run.md precisa de contrato: contract-rN.md")
    n, sha, sufixo = numero[1], _base(run)[2], "-retry" if variante else ""
    modelo = trecho(SKILL, r"^`contract-rN-critica\.md`:\s*\n+```markdown\n(.*?)```").strip()
    campos = {**_cabecalho(run, str(run_dir), run_dir / f"contract-r{n}-critica{sufixo}.md"),
              "ticket": str(run_dir / "ticket.md"), "contrato_caminho": str(run_dir / run["contrato"]),
              "repositorio": run.get("repositório", ""), "sha": sha,
              "modelo": modelo.replace("contract-rN", f"contract-r{n}").replace("<RUN_ID>", run.get("execução", "")),
              "regras": trecho(SKILL, r"^(`veredito` é `PRONTO`[^\n]*)$")}
    ligados: set[str] = set()
    _ontologia(_perfil(run_dir), run, sha, campos, ligados)
    _design(run_dir, campos, ligados)
    return f"critico-r{n}{sufixo}", campos, ligados


def _revisor(run_dir: Path, variante: str | None) -> tuple[str, dict[str, str], set[str]]:
    run, texto = request.ler_run(run_dir)
    pedida = request.REVISAO_PEDIDA.search(run.get("próxima ação", ""))
    commit = run.get("último commit validado", "")
    if not pedida or not commit:
        raise Falta("run.md precisa de último commit validado e da próxima ação aguardar Revisor review-NN (completa) "
                    "ou (correção review-MM), da etapa 1 de modos/revisao.md")
    nn, mm, sufixo = pedida[1], pedida[2], "-retry" if variante else ""
    rodada_nn = run.get("rodada", "")
    if codigo_do_gate(texto, rodada_nn) != "0":
        raise Falta(f"gate r{rodada_nn} sem código 0: rode step.py gate")
    log = _log_do_gate(run_dir, rodada_nn)
    if not log.is_file() or not log.read_bytes().startswith(f"commit: {commit}\n".encode()):
        raise Falta(f"log do gate r{rodada_nn} não é do último commit validado: rode step.py gate")
    artefatos = sorted(p for p in log.parent.glob(f"r{rodada_nn}-gate-*") if p != log)
    modelo = trecho(REVISAO, r"^## Modelo\n.*?```markdown\n(.*?)```").strip()
    modelo = (modelo.replace("# Revisão NN", f"# Revisão {nn}").replace("- revisão: NN", f"- revisão: {nn}")
              .replace("<RUN_ID>", run.get("execução", "")).replace("<sha completo revisado>", commit))
    campos = {**_cabecalho(run, run.get("worktree", ""), run_dir / f"review-{nn}{sufixo}.md"), "commit": commit,
              "contrato_caminho": str(run_dir / run.get("contrato", "")), "ticket": str(run_dir / "ticket.md"),
              "gate_log": str(log), "artefatos": ", ".join(f"`{p}`" for p in artefatos) or "-"}
    ligados = {"commit"}
    if correcoes := re.findall(rf"^- \S+ correção rápida r{rodada_nn}: (\S+)\s*$", texto, re.M):
        campos["correcoes"] = ", ".join(f"`{c}`" for c in correcoes)
        causas = sorted(run_dir.glob(f"gate-r{rodada_nn}-correcao-*.md"))
        campos["causas"] = ", ".join(f"`{p}`" for p in causas) or "-"
        ligados.add("correcao_rapida")
    if mm:
        anterior, resposta, selecionados = final.selecao_da_revisao(run_dir, texto, mm)
        if not anterior or resposta is None:
            raise Falta(f"revisão de correção sem review-{mm}.md ou sem a linha ajuste review-{mm} em ## Decisões")
        relatorio, achados = anterior.read_text(encoding="utf-8"), [a[0] for a in selecionados]
        if not achados:
            raise Falta(f"ajuste review-{mm} não seleciona achado de {anterior.name}: {resposta!r}")
        campos.update(mm=mm, intervalo=f"{final.campos(relatorio).get('commit', '')}..{commit}",
                      achados="| Id | Severidade | Local | Achado | Sugestão |\n|---|---|---|---|---|\n" + "\n".join(achados))
        modelo = modelo.replace("review-MM", f"review-{mm}")
        ligados.add("correcao")
    else:
        campos["intervalo"] = f"{_base(run)[2]}..{commit}"
        modelo = re.sub(r"^- escopo: [^\n]*\n", "", modelo, flags=re.M)
        ligados.add("completa")
    campos["modelo"] = modelo
    perfil = _perfil(run_dir)
    if alterados := _testes_alterados(run.get("worktree", ""), perfil["testes_caminhos"], campos["intervalo"]):
        campos["testes_alterados"] = ", ".join(alterados)
        ligados.add("testes_alterados")
    if perfil.get("autorizacao_execucao") == "contrato":
        ligados.add("autorizacao_revisor")
    _design(run_dir, campos, ligados)
    return f"revisor-{nn}{sufixo}", campos, ligados


def contadores(run_dir: Path, texto_run: str) -> tuple[str, str]:
    """Os contadores dos Tetos de `modos/autodrive.md` desde a última linha `ajuste final` de `## Decisões` (ou desde o
    início): revisões de contrato e de código pelas linhas `relatorio` de `piloto.md` (uma por número), aumentos de
    limite pelas linhas `gate` com `Aumentar` e gates `planejador` pelas notas `planejador: pedido de novo (mecânico)`."""
    desde = max(re.findall(r"^- (\S+) ajuste final\b", final.secao(texto_run, "Decisões"), re.M), default="")
    diario = run_dir / "piloto.md"
    linhas = [c for c in DIARIO.findall(diario.read_text(encoding="utf-8") if diario.is_file() else "") if c[0] > desde]
    contratos = sorted({int(n) for iso, evento, _, ref in linhas if evento == "relatorio"
                        for n in re.findall(r"^contract-r(\d+)\.md$", ref)})
    revisoes = sorted({c[1] for iso, evento, _, ref in linhas if evento == "relatorio" and (c := REVIEW.fullmatch(ref))})
    aumentos = sum(1 for _, evento, decisao, _ in linhas if evento == "gate" and decisao.startswith("Aumentar"))
    planejador = sum(1 for iso in re.findall(r"^- (\S+) planejador: pedido de novo \(mecânico\)", texto_run, re.M)
                     if iso > desde)

    def lista(nomes: list[str]) -> str:
        return f"{len(nomes)}" + (f" ({', '.join(nomes)})" if nomes else "")
    return desde or "início do run", (f"revisões de contrato: {lista([f'contract-r{n}' for n in contratos])}; "
                                      f"revisões de código: {lista([f'review-{n}' for n in revisoes])}; "
                                      f"aumentos de limite: {aumentos}; gates `planejador`: {planejador}")


def _piloto(run_dir: Path, variante: str | None, gate: str) -> tuple[str, dict[str, str], set[str]]:
    if not (casou := GATE_PILOTO.fullmatch(gate)):
        raise request.Uso(f"gate fora do Piloto: {gate!r} (contrato, limite, decisao ou review-NN)")
    run, texto = request.ler_run(run_dir)
    nn, tipo = request.proximo_piloto(run_dir), "review" if casou[1] else gate
    contrato = run_dir / run.get("contrato", "")
    arquivos = [run_dir / "run.md", contrato]
    qas = final.mais_recente(run_dir, "round", request.RELATORIOS["QA"])
    if gate == "contrato":
        if contrato.is_file() and (sensiveis := rounds.sensiveis(rounds.Execucao(run_dir, aceita_00=True))):
            raise Falta(f"contrato altera caminho sensível ({', '.join(sensiveis)}): o gate contrato é do humano "
                        "(modos/autodrive.md, \"Contrato sensível\")")
        arquivos += [run_dir / "ticket.md"] + [c for c in (run_dir / f"{contrato.stem}-critica{s}.md"
                                                            for s in ("-retry", "")) if c.is_file()][:1]
    elif casou[1]:
        if not (revisao := final.mais_recente(run_dir, "review", REVIEW).get(casou[1])):
            raise Falta(f"{gate}.md ausente: o gate {gate} abre depois do relatório aceito")
        arquivos.append(revisao)
    elif gate == "limite":
        arquivos += [qas[k] for k in sorted(qas, key=int)[-2:]]
    elif relatorio := qas.get(run.get("rodada", "")) or final.mais_recente(
            run_dir, "round", request.RELATORIOS["Programador"]).get(run.get("rodada", "")):
        arquivos.append(relatorio)
    gate_vermelho = gate == "decisao" and codigo_do_gate(texto, run.get("rodada", "")) not in (None, "0")
    if gate_vermelho:
        arquivos += [_log_do_gate(run_dir, run["rodada"]),
                     *sorted(request.pasta_insumos(run, texto).glob(f"gate-r{run['rodada']}-correcao-*.md"))]
    if casou[1]:
        opcoes = list(CATALOGO_REVIEW)
    else:
        opcoes = [o.strip() for o in trecho(SKILL, rf"^\| `{gate}` \|[^|\n]*\|([^|\n]*)\|").split(";")
                  if o.strip() != "Encerrar"]
    if gate == "limite":
        if not (limite := re.search(r"limite de (\d+) rodadas atingido", run.get("próxima ação", ""))):
            raise Falta("run.md sem próxima ação: limite de L rodadas atingido")
        opcoes = [o.replace("\\<L+5\\>", str(int(limite[1]) + 5)) for o in opcoes]
    notas_qa = re.findall(rf"^- \S+ qa r{run.get('rodada')}: rounds\.py\b([^\n]*)", texto, re.M)
    if gate == "decisao" and (gate_vermelho or not (notas_qa and "PASS formal" in notas_qa[-1])):
        opcoes = [o for o in opcoes if not o.startswith("Registrar errata")]  # só com `PASS` formal (etapa 5, passo 4)
    tetos = [item for item in final.secao(AUTODRIVE.read_text(encoding="utf-8"), "Tetos").splitlines()
             if item.startswith(tuple(f"- {prefixo}" for prefixo in TETOS[tipo]))]
    if len(tetos) != len(TETOS[tipo]):
        raise request.Uso(f"autodrive.md: itens de ## Tetos do gate {gate} não encontrados")
    desde, contagem = contadores(run_dir, texto)
    modelo = trecho(AUTODRIVE, r"^- (Modelo de `piloto-NN\.md`\.[^\n]*\n\n  ```markdown\n.*?\n  ```)$")
    campos = {**_cabecalho(run, str(run_dir), run_dir / f"piloto-{nn}.md"), "gate": gate,
              "arquivos": "\n".join(f"- `{a}`" for a in arquivos), "catalogo": "; ".join(opcoes + [FALHA]),
              "premissas": "\n".join(final.premissas(run_dir)) or "nenhuma",
              "politica": trecho(AUTODRIVE, r"^## Política por gate\n\n([^\n]+)$"),
              "linha": trecho(AUTODRIVE, rf"^(\| `{'review-NN' if casou[1] else gate}` \|[^\n]*)$"),
              "tetos": "\n".join(tetos), "desde": desde, "contadores": contagem,
              "modelo": re.sub(r"^  ", "", modelo, flags=re.M)}
    ligados: set[str] = set()
    if gate == "contrato" and contrato.is_file():
        lacunas = [f"- {numero}: {c[1]}: {c[2].split(' (leitura adotada', 1)[0]}"
                   for numero, linha in enumerate(contrato.read_text(encoding="utf-8").splitlines(), 1)
                   if (c := LACUNA.fullmatch(linha.strip()))]
        if lacunas:
            campos.update(lacunas="\n".join(lacunas), total_lacunas=str(len(lacunas)))
            ligados.add("lacunas")
    return f"piloto-{nn}", campos, ligados


CONTEXTOS = {"Planejador": _planejador, "Sonda": _sonda, "Programador": _programador, "QA": _qa,
             "Crítico": _critico, "Revisor": _revisor, "Piloto": _piloto}


def montar(run_dir: Path, papel: str, variante: str | None = None, nota: str | None = None,
           gate: str | None = None) -> Path:
    """Grava `<run_dir>/pedidos/<papel>-rNN[-variante].md` e devolve o caminho; rodar de novo regrava."""
    if papel not in CONTEXTOS:
        raise request.Uso(f"papel fora do escopo do montar: {papel!r} (só {', '.join(CONTEXTOS)})")
    correcao = (papel, variante) == ("Programador", "gate")
    if variante and not correcao and VARIANTES.get(papel) != variante:
        raise request.Uso(f"variante {variante} não vale para {papel}")
    if (gate is None) == (papel == "Piloto"):
        raise request.Uso("o Piloto exige --gate contrato|limite|decisao|review-NN" if gate is None
                         else "--gate só vale para o Piloto")
    run, _ = request.ler_run(run_dir)
    host = run.get("host", "")
    literais_host = MODELOS / "hosts" / f"{host}.md"
    if not host or not literais_host.is_file():
        raise request.Uso(f"host sem literais: {host or '-'}")
    nome, campos, ligados = (_correcao_rapida(run_dir) if correcao else _piloto(run_dir, variante, gate) if gate
                             else CONTEXTOS[papel](run_dir, variante))
    if nota and nota.strip():
        campos["nota"] = nota.strip()
        ligados.add("nota")
    elif variante and not correcao:
        raise Falta("nota obrigatória no seguimento: diga ao worker o que corrigir")
    elif "revisao" in ligados:
        raise Falta("nota obrigatória na revisão do contrato: a resposta do humano, os achados ou as condições que falharam")
    if variante and not correcao:  # seguimento ao mesmo worker: cabeçalho, nota e literais do papel, sem o resto do modelo
        campos["papel"] = papel
        if papel in request.COM_WORKTREE:
            ligados.add("trabalhe")
    modelo = MODELOS / ("correcao-rapida.md" if correcao else "seguimento.md" if variante else f"{papel.lower().replace('í', 'i')}.md")
    texto = preencher(modelo.read_text(encoding="utf-8"), campos, ligados).rstrip()
    # o shell dos comandos do worker é o da sessão
    shell = {"zsh"} if os.path.basename(os.environ.get("SHELL", "")) == "zsh" else set()
    for extra in (MODELOS / "comum.md", literais_host):
        if conteudo := preencher(extra.read_text(encoding="utf-8"), {}, shell).strip():
            texto += f"\n\n{conteudo}"
    arquivo = run_dir / "pedidos" / f"{nome}.md"
    arquivo.parent.mkdir(exist_ok=True)
    request.gravar_atomico(arquivo, (texto + "\n").encode("utf-8"))
    return arquivo
