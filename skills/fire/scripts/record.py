#!/usr/bin/env python3
"""Acrescenta decisões e eventos do Fire com hora UTC e recuperação por chave.

`anotar <run_dir> <texto> [--once]` acrescenta `- <ISO> <texto>` a `## Notas` de run.md (com `--once`, texto já
presente imprime `já registrada`). Aceita `--gate G` entre os valores de `--decision`: `--decision TIPO REF --gate G RESPOSTA` vale como
`--decision TIPO REF RESPOSTA --gate G`."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time


CONTROLE = ".registro.json"
DECISOES = "## Decisões".encode()
TIPOS = {"aprovação", "recusa", "ajuste", "limite"}
GATES = ("contrato", "limite", "decisao", "planejador", "colisao", "ajuste")
ETAPAS = {"coleta", "contrato", "worktree", "build", "qa", "revisao", "final"}
EVENTOS = {"inicio-etapa", "gate", "relatorio", "falha", "pausa", "fim"}
ISO = re.compile(rb"(?:^- |^\| )(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z) ", re.M)
TABELA = "| ISO | etapa | evento | decisão | detalhe | ref |\n|---|---|---|---|---|---|\n".encode()


def agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def novo_iso(anterior: str) -> str:
    while (iso := agora()) == anterior:
        time.sleep(0.05)
    if iso < anterior:
        raise ValueError(f"relógio UTC anterior ao último registro ({anterior})")
    return iso


def linha(valor: str) -> str:
    valor = valor.strip()
    if not valor or re.search(r"[\x00-\x1f\x7f\x85\u2028\u2029]", valor):
        raise ValueError("cada campo precisa conter uma única linha; use - para vazio")
    return valor


def anotar(run_dir: Path, texto: str, *, unica: bool = False) -> str | None:
    texto = linha(texto)
    with (run_dir / ".registro.lock").open("a") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        caminho = run_dir / "run.md"
        run = caminho.read_text(encoding="utf-8")
        titulo = re.search(r"^## Notas\r?$", run, re.M)
        if titulo:
            proximo = re.search(r"^## ", run[titulo.end():], re.M)
            fim = titulo.end() + proximo.start() if proximo else len(run)
            secao = run[titulo.end():fim]
            if unica and any(m.group(1) == texto for m in re.finditer(
                    r"^- \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z (.*?)\r?$", secao, re.M)):
                return None
            nova = f"- {agora()} {texto}"
            corpo = secao.rstrip()
            novo = run[:titulo.end()] + corpo + "\n" + nova + (secao[len(corpo):] or "\n") + run[fim:]
        else:
            nova = f"- {agora()} {texto}"
            decisoes = re.search(r"^" + DECISOES.decode() + r"\r?$", run, re.M)
            if decisoes:
                novo = run[:decisoes.start()] + f"## Notas\n{nova}\n\n" + run[decisoes.start():]
            else:
                novo = run.rstrip("\n") + f"\n\n## Notas\n{nova}\n"
        temporario = run_dir / "run.md.tmp"
        with temporario.open("w", encoding="utf-8") as arquivo:
            arquivo.write(novo)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        os.replace(temporario, caminho)
    return nova


def modelo(run_dir: Path, decisao: list[str] | None, gate: str | None,
           diario: list[str] | None) -> dict[str, str]:
    linhas = {}
    piloto = False
    if diario:
        etapa, evento, opcao, detalhe, ref = (linha(valor) for valor in diario)
        if etapa not in ETAPAS or evento not in EVENTOS:
            raise ValueError("etapa ou evento fora do modelo do diário")
        if evento == "fim" and (etapa != "final" or not decisao or decisao[1] != "final"):
            raise ValueError("final | fim precisa da decisão final correspondente")
        if evento == "gate":
            if not re.fullmatch(r"piloto-\d+\.md", ref) or not (run_dir / ref).is_file():
                raise ValueError("gate do Piloto precisa do arquivo piloto-NN.md")
            piloto = opcao != "Falha"
            if piloto != bool(decisao):
                raise ValueError("grave o gate e a decisão do Piloto juntos; Falha só vai ao diário")
        celulas = [valor.replace("|", "&#124;") for valor in (etapa, evento, opcao, detalhe, ref)]
        linhas["piloto.md"] = " | " + " | ".join(celulas) + " |"
    if decisao:
        tipo, ref, resposta = (linha(valor) for valor in decisao)
        com_gate = re.fullmatch(r"contract-r\d+|ticket [A-Za-z0-9][A-Za-z0-9._-]*", ref)
        if tipo not in TIPOS or not (com_gate or re.fullmatch(r"review-\d{2}|execucao|final", ref)):
            raise ValueError("tipo ou referência fora do modelo de decisões")
        if bool(com_gate) != bool(gate):
            raise ValueError("use --gate somente para contract-rN e ticket <TICKET>")
        if ref in {"execucao", "final"} and piloto:
            raise ValueError("autor humano exigido para decisão final ou autorização de execução")
        if ref == "final" and (not diario or diario[:2] != ["final", "fim"]):
            raise ValueError("grave a decisão final junto com final | fim")
        marca = f" [{gate}]" if gate else ""
        autor = " (piloto)" if piloto else ""
        linhas["run.md"] = f' {tipo} {ref}{marca}{autor}: "{resposta}"'
    elif gate:
        raise ValueError("--gate exige --decision")
    if not linhas:
        raise ValueError("informe --decision, --journal ou ambas")
    # A decisão vem antes do evento pareado.
    return {nome: linhas[nome] for nome in ("run.md", "piloto.md") if nome in linhas}


def ler_diario(run_dir: Path) -> bytes:
    try:
        return (run_dir / "piloto.md").read_bytes()
    except FileNotFoundError:
        return b""


def inicio_decisoes(dados: bytes) -> int:
    titulo = re.search(rb"^" + DECISOES + rb"\r?$", dados, re.M)
    if not titulo or re.search(rb"^## ", dados[titulo.end():], re.M):
        raise ValueError("## Decisões precisa ser a última seção de run.md")
    return titulo.end()


def cabecalho_diario(run: bytes) -> bytes:
    ticket = re.search(rb"^- ticket: ([A-Za-z0-9][A-Za-z0-9._-]*)\r?$", run, re.M)
    execucao = re.search(rb"^- " + "execução".encode() + rb": (\d{8}T\d{6}Z)\r?$", run, re.M)
    if not ticket or not execucao:
        raise ValueError("run.md precisa de ticket e execução para iniciar piloto.md")
    return b"# Piloto " + ticket[1] + b" " + execucao[1] + b"\n\n" + TABELA


def preparar(run: bytes, diario: bytes, linhas: dict[str, str], iso: str) -> list[dict]:
    anexos = []
    for nome, texto in linhas.items():
        if nome == "run.md":
            dados = run[inicio_decisoes(run):]
            prefixo = b"" if dados.endswith(b"\n") else b"\n"
            linha_nova = b"- " + iso.encode() + texto.encode() + b"\n"
        else:
            dados = diario
            prefixo = cabecalho_diario(run) if not dados else b"" if dados.endswith(b"\n") else b"\n"
            if dados and (not dados.startswith(b"# Piloto ") or not dados.splitlines()[-1].strip().startswith(b"|")):
                raise ValueError("piloto.md precisa terminar na tabela do diário")
            linha_nova = b"| " + iso.encode() + texto.encode() + b"\n"
        anexos.append({"arquivo": nome, "offset": len(dados), "sha": hashlib.sha256(dados).hexdigest(),
                       "texto": (prefixo + linha_nova).decode()})
    return anexos


def anexar(run_dir: Path, anexo: dict) -> None:
    nome = anexo["arquivo"]
    if nome not in {"run.md", "piloto.md"}:
        raise ValueError("arquivo inesperado no registro pendente")
    caminho = run_dir / nome
    with caminho.open("r+b" if nome == "run.md" else "a+b") as arquivo:
        arquivo.seek(0)
        dados = arquivo.read()
        if nome == "run.md":
            dados = dados[inicio_decisoes(dados):]
        offset = anexo["offset"]
        prefixo, escrito = dados[:offset], dados[offset:]
        texto = anexo["texto"].encode()
        if len(prefixo) != offset or hashlib.sha256(prefixo).hexdigest() != anexo["sha"] or not texto.startswith(escrito):
            raise ValueError(f"{nome} mudou desde o início do registro; confira o diário")
        if escrito != texto:
            arquivo.seek(0, os.SEEK_END)
            arquivo.write(texto[len(escrito):])
            arquivo.flush()
        os.fsync(arquivo.fileno())


def salvar(run_dir: Path, estado: dict) -> None:
    temporario = run_dir / f"{CONTROLE}.tmp"
    with temporario.open("w", encoding="utf-8") as arquivo:
        json.dump(estado, arquivo, ensure_ascii=False)
        arquivo.flush()
        os.fsync(arquivo.fileno())
    os.replace(temporario, run_dir / CONTROLE)


def concluir_pendente(run_dir: Path, estado: dict) -> str | None:
    pendente = estado["pendente"]
    if not pendente:
        return None
    for anexo in pendente["anexos"]:
        anexar(run_dir, anexo)
    chave = pendente["chave"]
    estado["concluídos"][chave] = {campo: pendente[campo] for campo in ("iso", "linhas")}
    estado["pendente"] = None
    salvar(run_dir, estado)
    return chave


def registrar(run_dir: Path, chave: str | None = None, linhas: dict[str, str] | None = None) -> dict:
    with (run_dir / ".registro.lock").open("a") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        try:
            estado = json.loads((run_dir / CONTROLE).read_text(encoding="utf-8"))
        except FileNotFoundError:
            estado = {"pendente": None, "concluídos": {}}
        recuperado = concluir_pendente(run_dir, estado)
        if chave is None:
            return {"resultado": "recuperado", "chave": recuperado} if recuperado else {"resultado": "sem pendências"}
        anterior = estado["concluídos"].get(chave)
        if anterior:
            if anterior["linhas"] != linhas:
                raise ValueError(f"chave {chave} já usada com outro conteúdo")
            return {"resultado": "já gravado", "chave": chave, "iso": anterior["iso"]}
        run = (run_dir / "run.md").read_bytes()
        diario = ler_diario(run_dir)
        ultimo_iso = max(ISO.findall(run[inicio_decisoes(run):]) + ISO.findall(diario), default=b"").decode()
        iso = novo_iso(ultimo_iso)
        estado["pendente"] = {"chave": chave, "iso": iso, "linhas": linhas,
                              "anexos": preparar(run, diario, linhas, iso)}
        salvar(run_dir, estado)
        concluir_pendente(run_dir, estado)
        return {"resultado": "gravado", "chave": chave, "iso": iso}


def normalizar(argv: list[str]) -> list[str]:
    """`--decision TIPO REF --gate G RESPOSTA` vira `--decision TIPO REF RESPOSTA --gate G`; o resto fica igual."""
    for i, item in enumerate(argv):
        if item == "--decision" and argv[i + 3:i + 4] == ["--gate"] and len(argv) > i + 5 \
                and not argv[i + 5].startswith("--"):
            return argv[:i + 3] + [argv[i + 5], "--gate", argv[i + 4]] + argv[i + 6:]
    return argv


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)
    gravar = comandos.add_parser("write")
    retomar = comandos.add_parser("resume")
    nota = comandos.add_parser("note", help="acrescenta uma linha datada a `## Notas` de run.md")
    for comando in (gravar, retomar, nota):
        comando.add_argument("run_dir", type=Path)
    nota.add_argument("texto")
    nota.add_argument("--once", action="store_true", help="não repete uma nota de texto igual")
    gravar.add_argument("chave", help="identificador estável da ocorrência")
    gravar.add_argument("--decision", nargs=3, metavar=("TIPO", "REF", "RESPOSTA"))
    gravar.add_argument("--gate", choices=GATES)
    gravar.add_argument("--journal", nargs=5, metavar=("ETAPA", "EVENTO", "OPÇÃO", "DETALHE", "REF"))
    args = parser.parse_args(normalizar(argv))
    try:
        if args.comando == "note":
            gravada = anotar(args.run_dir, args.texto, unica=args.once)
            print(gravada if gravada is not None else "já registrada")
            return 0
        if args.comando == "resume":
            resultado = registrar(args.run_dir)
        else:
            chave = linha(args.chave)
            linhas = modelo(args.run_dir, args.decision, args.gate, args.journal)
            resultado = registrar(args.run_dir, chave, linhas)
    except (OSError, ValueError) as erro:
        print(f"registro: {erro}", file=sys.stderr)
        return 2
    print(json.dumps(resultado, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
