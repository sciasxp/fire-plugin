#!/usr/bin/env python3
"""Resumo do gate `final` do auto drive, montado dos artefatos da execução.

Uso: python3 final.py <run_dir> [--recommended-on-failure OPÇÃO]
     python3 final.py <run_dir> --premises

Imprime o bloco que antecede a pergunta do gate `final` (`modos/autodrive.md`): revisões de
contrato, rodadas, achados por revisão com a ação do Piloto, `menor` pendentes e adiados,
observações do QA, premissas desmentidas, último commit validado, branch, worktree e
recomendação. O diário informa o resultado e o motivo. Em falha, a recomendação depende do motivo.
Com --premises, imprime só as linhas `premissa desmentida:` dos relatórios vigentes de build
(`## Limitações`) e de QA (`## Observações`), uma por linha com o arquivo, ou `nenhuma`.

Sai com 0 e o bloco no stdout; com 2, uso errado ou `run.md` ilegível, com o motivo no stderr."""
from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterator
from pathlib import Path

CAMPO = re.compile(r"- ([^:]+): (.*)")
PREMISSA = re.compile(r"-\s*premissa desmentida:\s*(.+)")
LINHA_TABELA = re.compile(r"\|\s*(F\d+)\s*\|\s*([^|]*?)\s*\|(.*)\|")
REVIEW = re.compile(r"review-(\d+)(-retry)?\.md")
OPCOES_FALHA = ("Corrigir", "Rever o contrato", "Encerrar")
# Motivo de `pendente` (`modos/autodrive.md`): a palavra-chave, sozinha ou seguida de `:` ou `(` com a explicação.
MOTIVO_PENDENTE = re.compile(r"(teto|documental|reescreve histórico)\s*(?:$|[:(])")


def motivo_pendente(acao: str, motivo: str) -> str | None:
    """`teto`, `documental` ou `reescreve histórico` do achado `pendente`; None em outra ação ou motivo."""
    casou = MOTIVO_PENDENTE.match(motivo) if acao == "pendente" else None
    return casou[1] if casou else None


def campos(texto: str) -> dict[str, str]:
    """Campos `- nome: valor` do cabeçalho do relatório (até a primeira seção)."""
    achados: dict[str, str] = {}
    for linha in texto.split("\n## ", 1)[0].splitlines():
        if casou := CAMPO.fullmatch(linha.strip()):
            achados.setdefault(casou[1].strip(), casou[2].strip())
    return achados


def secao(texto: str, titulo: str) -> str:
    partes = re.split(rf"^## {re.escape(titulo)}\s*$", texto, maxsplit=1, flags=re.M)
    return partes[1].split("\n## ", 1)[0] if len(partes) == 2 else ""


def mais_recente(run_dir: Path, base: str, numero: re.Pattern[str]) -> dict[str, Path]:
    """Por número, o arquivo vigente: o novo pedido (`-retry`, `-reask`) vale mais que o nome-base."""
    vigentes: dict[str, Path] = {}
    for arquivo in sorted(run_dir.glob(f"{base}-*.md")):
        if casou := numero.fullmatch(arquivo.name):
            chave = casou[1]
            if chave not in vigentes or casou[2]:
                vigentes[chave] = arquivo
    return vigentes


def selecao_da_revisao(run_dir: Path, run: str, mm: str) -> tuple[Path | None, str | None, list[re.Match[str]]]:
    """O `review-MM` vigente (o `-retry` vale mais), a última resposta `ajuste review-MM` de `## Decisões` de `run`
    e as linhas de achado que ela seleciona: pelos ids citados e, com a palavra "bloqueantes" (plural), todos eles."""
    arquivo = mais_recente(run_dir, "review", REVIEW).get(mm)
    respostas = re.findall(rf"^- \S+ ajuste review-{mm}\b[^:\n]*: \"(.*)\"\s*$", secao(run, "Decisões"), re.M)
    resposta = respostas[-1] if respostas else None
    if arquivo is None or resposta is None:
        return arquivo, resposta, []
    ids, bloqueantes = set(re.findall(r"\bF\d+\b", resposta)), bool(re.search(r"\bbloqueantes\b", resposta, re.I))
    return arquivo, resposta, [a for linha in arquivo.read_text(encoding="utf-8").splitlines()
                               if (a := LINHA_TABELA.fullmatch(linha.strip()))
                               and (a[1] in ids or bloqueantes and a[2] == "bloqueante")]


def achados_da_revisao(texto: str) -> list[tuple[str, str, str]]:
    """`(Id, Severidade, Local)` de cada linha da tabela de achados."""
    return [(casou[1], casou[2], casou[3].split("|", 1)[0].strip())
            for linha in texto.splitlines() if (casou := LINHA_TABELA.fullmatch(linha.strip()))]


def acoes_do_piloto(run_dir: Path) -> dict[str, dict[str, tuple[str, str | None]]]:
    """Por gate (`review-NN`), `Id -> ('ação (motivo)', motivo do pendente)` do `piloto-NN.md` mais recente do gate."""
    por_gate: dict[str, dict[str, tuple[str, str | None]]] = {}
    for arquivo in sorted(run_dir.glob("piloto-*.md")):
        texto = arquivo.read_text(encoding="utf-8")
        gate = campos(texto).get("gate", "")
        if not gate.startswith("review-"):
            continue
        linhas: dict[str, tuple[str, str | None]] = {}
        for ident, _, acao, motivo in linhas_tabela(secao(texto, "Achados"), 4):
            if re.fullmatch(r"F\d+", ident):
                linhas[ident] = f"{acao} ({motivo})", motivo_pendente(acao, motivo)
        por_gate[gate] = linhas
    return por_gate


def linhas_tabela(texto: str, tamanho: int) -> Iterator[list[str]]:
    for linha in texto.splitlines():
        if linha.strip().startswith("|"):
            colunas = [c.strip().strip("`*").strip() for c in linha.strip().strip("|").split("|")]
            if len(colunas) == tamanho:
                yield colunas


def pendentes_do_contrato(run_dir: Path, texto_run: str, contrato: str,
                          diario: list[list[str]]) -> tuple[list[str], list[str]]:
    """`(pendentes, adiados)` do gate `contrato` que aprovou o contrato vigente: `teto` é pendente; `documental`
    (o `menor` de ontologia) é adiado, como no `review-NN`."""
    ref = contrato.removesuffix(".md")
    if not re.fullmatch(r"contract-r\d+", ref):
        return [], []
    aprovacoes = set(re.findall(
        rf"^- (\S+) aprovação {ref}(?: \[contrato\])? \(piloto\):", secao(texto_run, "Decisões"), re.M
    ))
    for iso, etapa, evento, decisao, _, arquivo in reversed(diario):
        if (etapa, evento, decisao) != ("contrato", "gate", "Aprovar") or iso not in aprovacoes:
            continue
        if not re.fullmatch(r"piloto-\d+\.md", arquivo):
            continue
        resposta = (run_dir / arquivo).read_text(encoding="utf-8")
        if campos(resposta).get("gate") != "contrato":
            continue
        por_motivo: dict[str, list[str]] = {"teto": [], "documental": []}
        for ident, severidade, acao, motivo in linhas_tabela(secao(resposta, "Achados"), 4):
            if severidade == "menor" and motivo_pendente(acao, motivo) in por_motivo:
                por_motivo[motivo_pendente(acao, motivo)].append(f"{ident} de {ref} (menor): pendente ({motivo})")
        return por_motivo["teto"], por_motivo["documental"]
    return [], []


def premissas(run_dir: Path) -> list[str]:
    """`<arquivo>: premissa desmentida: <texto>` dos relatórios vigentes, por rodada, build antes de QA."""
    builds = mais_recente(run_dir, "round", re.compile(r"round-(\d+)-build(-retry)?\.md"))
    qas = mais_recente(run_dir, "round", re.compile(r"round-(\d+)-qa(-reask)?\.md"))
    linhas: list[str] = []
    for rodada in sorted(set(builds) | set(qas), key=int):
        for relatorios, titulo in ((builds, "Limitações"), (qas, "Observações")):
            if rodada not in relatorios:
                continue
            arquivo = relatorios[rodada]
            for linha in secao(arquivo.read_text(encoding="utf-8"), titulo).splitlines():
                if (casou := PREMISSA.fullmatch(linha.strip())) and not casou[1].startswith("<"):
                    linhas.append(f"{arquivo.name}: premissa desmentida: {casou[1].strip()}")
    return linhas


def montar(run_dir: Path, recomendada_na_falha: str | None = None) -> str:
    texto_run = (run_dir / "run.md").read_text(encoding="utf-8")
    run = campos(texto_run)
    try:
        texto_diario = (run_dir / "piloto.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        texto_diario = ""
    diario = list(linhas_tabela(texto_diario, 6))
    evento_final, decisao_final, motivo_final = next(
        ((evento, decisao, detalhe) for _, etapa, evento, decisao, detalhe, _ in reversed(diario)
         if etapa == "final" and evento in {"inicio-etapa", "falha", "fim"}),
        ("", "", ""),
    )
    contratos = sorted((p.name for p in run_dir.glob("contract-r*.md") if re.fullmatch(r"contract-r\d+\.md", p.name)),
                       key=lambda nome: int(nome[len("contract-r"):-len(".md")]))
    builds = mais_recente(run_dir, "round", re.compile(r"round-(\d+)-build(-retry)?\.md"))
    revisoes = mais_recente(run_dir, "review", re.compile(r"review-(\d+)(-retry)?\.md"))
    qas = mais_recente(run_dir, "round", re.compile(r"round-(\d+)-qa(-reask)?\.md"))
    pilotos = acoes_do_piloto(run_dir)

    saida = [
        f"- revisões de contrato: {len(contratos)} ({', '.join(contratos) or '-'}); vigente {run.get('contrato', '-')}",
        f"- rodadas: {len(builds)}",
    ]
    corrigidos: list[str] = []
    pendentes, adiados = pendentes_do_contrato(run_dir, texto_run, run.get("contrato", ""), diario)
    historicos: list[str] = []
    recusados: list[str] = []
    ordem = sorted(revisoes.items())
    textos = {numero: arquivo.read_text(encoding="utf-8") for numero, arquivo in ordem}
    for indice, (numero, _) in enumerate(ordem):
        gate = f"review-{numero}"
        texto = textos[numero]
        veredito = campos(texto).get("veredito", "-")
        achados = achados_da_revisao(texto)
        saida.append(f"- {gate}: {veredito}; {len(achados)} achado(s)")
        # A prova de ausência vem da primeira revisão completa seguinte (ela lê o intervalo inteiro desde a base):
        # achado que ela não repete (mesmo Id e Local) foi corrigido, qualquer que tenha sido a ação do Piloto, salvo `recusar`.
        # A revisão de correção (`- escopo: correção ...`) só julga os achados selecionados: a imediatamente seguinte
        # só prova o achado com ação `corrigir`. Achado que uma revisão seguinte repete (mesmo Id e Local) não foi
        # resolvido e segue pela aparição mais recente: a anterior não é listada.
        for ident, severidade, local in achados:
            rotulo = f"{ident} de {gate} ({severidade})"
            acao, pendente = pilotos.get(gate, {}).get(ident, (None, None))
            # O pendente de histórico só sai reescrevendo histórico: a revisão seguinte não o prova corrigido.
            resolvido = not (acao or "").startswith("recusar") and pendente != "reescreve histórico"
            prova = None
            repetido = False
            for seguinte in (n for n, _ in ordem[indice + 1:]):
                if (ident, local) in {(i, loc) for i, _, loc in achados_da_revisao(textos[seguinte])}:
                    repetido = True
                    break
                de_correcao = campos(textos[seguinte]).get("escopo", "").startswith("correção")
                if de_correcao and not (seguinte == ordem[indice + 1][0] and (acao or "").startswith("corrigir")):
                    continue
                prova = seguinte
                break
            if repetido:
                continue
            if prova and resolvido:
                corrigidos.append(f"{rotulo}: {acao or 'sem Piloto (teto)'}; ausente em review-{prova}")
            elif acao is None:
                if severidade == "menor" and (not evento_final or decisao_final == "menor adiado"):
                    adiados.append(f"{rotulo}: sem Piloto (teto)")
                else:
                    pendentes.append(f"{rotulo}: sem Piloto (teto)")
            elif acao.startswith("corrigir"):
                corrigidos.append(f"{rotulo}: {acao}")
            elif acao.startswith("recusar"):
                recusados.append(f"{rotulo}: {acao}")
            elif pendente == "documental":
                adiados.append(f"{rotulo}: {acao}")
            elif pendente == "reescreve histórico":
                historicos.append(f"{rotulo}: {acao}")
            else:
                pendentes.append(f"{rotulo}: {acao}")
    for titulo, itens in (("achados corrigidos", corrigidos), ("achados recusados", recusados),
                          ("`menor` pendentes", pendentes), ("`menor` adiados", adiados),
                          ("pendentes de histórico", historicos)):
        saida.append(f"- {titulo}: " + ("; ".join(itens) if itens else "nenhum"))

    if qas:
        ultimo = qas[max(qas, key=int)]
        observacoes = [linha.strip() for linha in secao(ultimo.read_text(encoding="utf-8"), "Observações").splitlines()
                       if linha.strip().startswith("- ") and not PREMISSA.fullmatch(linha.strip())]
        saida.append(f"- observações do QA ({ultimo.name}):")
        saida.extend(f"  {linha}" for linha in observacoes or ["- nenhuma"])
    else:
        saida.append("- observações do QA: sem relatório de QA")
    desmentidas = premissas(run_dir)
    saida.append("- premissas desmentidas:" + ("" if desmentidas else " nenhuma"))
    saida.extend(f"  - {linha}" for linha in desmentidas)
    saida += [
        f"- último commit validado: {run.get('último commit validado', '-')}",
        f"- branch: {run.get('branch', '-')}",
        f"- worktree: {run.get('worktree', '-')}",
    ]
    recomendada = "nenhuma"
    if evento_final == "inicio-etapa":
        recomendada = "Corrigir" if pendentes else "Enviar para review"
        saida.append("- resultado: sucesso")
    elif evento_final == "falha":
        if motivo_final not in ("", "-") and recomendada_na_falha:
            recomendada = recomendada_na_falha
        saida.append(f"- resultado: falha ({motivo_final})")
    saida.append(f"- recomendada: {recomendada}")
    return "\n".join(saida)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--recommended-on-failure", choices=OPCOES_FALHA)
    parser.add_argument("--premises", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.premises:
            print("\n".join(premissas(args.run_dir)) or "nenhuma")
        else:
            print(montar(args.run_dir, args.recommended_on_failure))
    except (OSError, UnicodeDecodeError) as erro:
        arquivo = Path(erro.filename).name if getattr(erro, "filename", None) else "artefato"
        print(f"{arquivo} ilegível: {erro}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
