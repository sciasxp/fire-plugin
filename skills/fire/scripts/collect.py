#!/usr/bin/env python3
"""Coleta a tarefa de uma origem, cria a pasta da execução e grava `ticket.md`. Só lê a origem.

Uso: python3 collect.py <origem> [<ref>] --fire-out <dir> --run-id <RUN_ID> [--cwd <repositório>] [--tipo <tipo>]
  texto           a tarefa vem pela entrada padrão; a primeira linha é o título
  arquivo <path>  Markdown ou texto; o título é o primeiro `# ` ou a primeira linha
  github <ref>    número ou URL da issue, pelo `gh`, no repositório de --cwd
  gitlab <ref>    número ou URL da issue, pelo `glab`, no repositório de --cwd

O identificador é `GH-<n>`, `GL-<n>`, a chave no começo do título (`PROJ-12 ...`) ou, sem chave, o slug do título.
`tipo` é `Bug` quando uma etiqueta da issue tem a palavra bug, ou o de --tipo; senão `-`.

Cria `<fire-out>/<ticket>/<RUN_ID>/` com `evidence/` e `ticket.md` e imprime `ticket:`, `chave:` (`sim` ou `não`),
`slug:`, `título:`, `tipo:` e `run_dir:`. O Jira não passa por aqui: quem o lê é a integração da sessão.

Sai com 0; com 2, sem criar nada, se a origem não responde, a tarefa não tem título ou a pasta já existe, e imprime
`motivo: <texto>` em stdout. Erro de uso sai com 1."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

CHAVE = re.compile(r"([A-Z][A-Z0-9]*-[0-9]+):?\s+(\S.*)")
RUN_ID = re.compile(r"\d{8}T\d{6}Z")
BUG = re.compile(r"\bbug\b", re.I)
IMAGEM = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)|<img\b[^>]*?\bsrc=[\"']([^\"']+)", re.I)
POR_PAGINA = 100


class Falha(Exception):
    pass


def slug(titulo: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")[:40].rstrip("-") or "ticket"


def _json(comando: list[str], cwd: Path):
    try:
        feito = subprocess.run(comando, cwd=cwd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as erro:
        raise Falha(f"{comando[0]}: {erro}") from erro
    if feito.returncode != 0:
        raise Falha(f"{comando[0]} saiu com {feito.returncode}: {' '.join(feito.stderr.split()) or '-'}")
    try:
        return json.loads(feito.stdout)
    except ValueError as erro:
        raise Falha(f"{comando[0]} não devolveu JSON: {erro}") from erro


def _titulo_e_corpo(texto: str) -> tuple[str, str]:
    linhas = texto.strip().splitlines()
    if not linhas:
        raise Falha("tarefa vazia")
    indice = next((i for i, linha in enumerate(linhas) if linha.startswith("# ")), 0)
    return linhas[indice].removeprefix("# ").strip(), "\n".join(linhas[:indice] + linhas[indice + 1:]).strip()


def do_texto(texto: str, fonte: str) -> dict:
    titulo, corpo = _titulo_e_corpo(texto)
    casou = CHAVE.fullmatch(titulo)
    return {"fonte": fonte, "chave": casou[1] if casou else None, "titulo": casou[2] if casou else titulo,
            "corpo": corpo, "etiquetas": [], "comentarios": [], "notas": []}


def do_github(ref: str, cwd: Path) -> dict:
    if not re.fullmatch(r"#?\d+|https://[^\s/]+/[^\s/]+/[^\s/]+/issues/\d+", ref):
        raise Falha(f"issue do GitHub ilegível: {ref!r} (número ou URL)")
    lido = _json(["gh", "issue", "view", ref.lstrip("#"), "--json", "number,title,body,labels,comments,url"], cwd)
    return {"fonte": f"github {lido['url']}", "chave": f"GH-{lido['number']}", "titulo": lido["title"],
            "corpo": lido.get("body") or "", "etiquetas": [e["name"] for e in lido.get("labels") or []],
            "comentarios": [((c.get("author") or {}).get("login") or "-", c.get("createdAt") or "-", c.get("body") or "")
                            for c in lido.get("comments") or []], "notas": []}


def do_gitlab(ref: str, cwd: Path) -> dict:
    host, projeto = [], ":id"
    if casou := re.fullmatch(r"https://[^\s?#]+?/(?:-/)?issues/(\d+)", ref):
        url = urlsplit(ref)
        host = ["--hostname", url.netloc]
        projeto, numero = quote(re.sub(r"/(?:-/)?issues/\d+$", "", url.path).strip("/"), safe=""), casou[1]
    elif re.fullmatch(r"#?\d+", ref):
        numero = ref.lstrip("#")
    else:
        raise Falha(f"issue do GitLab ilegível: {ref!r} (número ou URL)")
    caminho = f"projects/{projeto}/issues/{numero}"
    lido = _json(["glab", "api", *host, caminho], cwd)
    notas = _json(["glab", "api", *host, f"{caminho}/notes?per_page={POR_PAGINA}&sort=asc"], cwd)
    return {"fonte": f"gitlab {lido['web_url']}", "chave": f"GL-{lido['iid']}", "titulo": lido["title"],
            "corpo": lido.get("description") or "", "etiquetas": lido.get("labels") or [],
            "comentarios": [((n.get("author") or {}).get("username") or "-", n.get("created_at") or "-", n.get("body") or "")
                            for n in notas if not n.get("system")],
            "notas": [f"comentários além dos {POR_PAGINA} primeiros (indisponível)"] if len(notas) == POR_PAGINA else []}


def montar(tarefa: dict, ticket: str, titulo: str, tipo: str) -> str:
    textos = [tarefa["corpo"], *(corpo for _, _, corpo in tarefa["comentarios"])]
    imagens = [a or b for texto in textos for a, b in IMAGEM.findall(texto)]
    anexos = [*(f"{imagem} (indisponível)" for imagem in dict.fromkeys(imagens)), *tarefa["notas"]]
    comentarios = "\n\n".join(f"### {autor} em {quando}\n{corpo.strip()}" for autor, quando, corpo in tarefa["comentarios"])
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f"- fonte: {tarefa['fonte']}\n- coleta: {agora}\n- tipo: {tipo}\n# {ticket} {titulo}\n"
            f"## Descrição\n{tarefa['corpo'].strip() or '-'}\n## Comentários\n{comentarios or '-'}\n"
            f"## Anexos\n" + ("\n".join(f"- {a}" for a in anexos) or "-") + "\n")


def coletar(origem: str, ref: str | None, cwd: Path) -> dict:
    if origem == "texto":
        return do_texto(sys.stdin.read(), "texto")
    if origem == "arquivo":
        caminho = Path(ref).expanduser().resolve()
        try:
            return do_texto(caminho.read_text(encoding="utf-8"), f"arquivo {caminho}")
        except (OSError, UnicodeDecodeError) as erro:
            raise Falha(f"{caminho}: {erro}") from erro
    try:
        return (do_github if origem == "github" else do_gitlab)(ref, cwd)
    except (KeyError, TypeError, AttributeError) as erro:
        raise Falha(f"resposta de {origem} fora do formato esperado: {erro!r}") from erro


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Coleta a tarefa e cria a pasta da execução.")
    parser.add_argument("origem", choices=("texto", "arquivo", "github", "gitlab"))
    parser.add_argument("ref", nargs="?")
    parser.add_argument("--fire-out", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--cwd", type=Path, default=Path.cwd())
    parser.add_argument("--tipo")
    try:
        args = parser.parse_args(argv)
        if (args.origem == "texto") != (args.ref is None):
            parser.error("ref é obrigatória em arquivo, github e gitlab, e não existe em texto")
        if not RUN_ID.fullmatch(args.run_id):
            parser.error("--run-id deve ser YYYYMMDDTHHMMSSZ")
    except SystemExit as saida:
        return 1 if saida.code else 0
    try:
        tarefa = coletar(args.origem, args.ref, args.cwd)
        titulo = " ".join(tarefa["titulo"].split())
        if not titulo:
            raise Falha("tarefa sem título")
        nome = slug(titulo)
        ticket = tarefa["chave"] or nome
        tipo = " ".join((args.tipo or "").split()) or ("Bug" if any(BUG.search(e) for e in tarefa["etiquetas"]) else "-")
        run_dir = args.fire_out.expanduser().resolve() / ticket / args.run_id
        texto = montar(tarefa, ticket, titulo, tipo)
        run_dir.parent.mkdir(parents=True, exist_ok=True)
        run_dir.mkdir()
        (run_dir / "evidence").mkdir()
        (run_dir / "ticket.md").write_text(texto, encoding="utf-8")
    except FileExistsError as erro:
        print(f"motivo: {erro.filename} já existe; use outro RUN_ID")
        return 2
    except (Falha, OSError) as erro:
        print(f"motivo: {erro}")
        return 2
    print(f"ticket: {ticket}\nchave: {'sim' if tarefa['chave'] else 'não'}\nslug: {nome}\ntítulo: {titulo}\n"
          f"tipo: {tipo}\nrun_dir: {run_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
