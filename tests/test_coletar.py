"""`collect.py`: cada origem vira `ticket.md` no formato que o `request.py` lê; falha não deixa pasta."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire/scripts"
sys.path.insert(0, str(SCRIPTS))
import collect  # noqa: E402
import assemble  # noqa: E402

RUN_ID = "20261223T120000Z"
ISSUE = {"number": 7, "title": "Corrige o prazo", "body": "Texto\n![tela](https://x.test/a.png)", "url": "https://github.com/o/r/issues/7",
         "labels": [{"name": "type: bug"}],
         "comments": [{"author": {"login": "ana"}, "createdAt": "2026-12-01T00:00:00Z", "body": "Reproduzi."}]}


class ColetarTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.out = self.tmp / "out"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()

    def falso(self, nome: str, respostas: dict[str, object], codigo: int = 0) -> None:
        """Executável `nome` que responde pelo último argumento e guarda os argumentos recebidos."""
        (self.tmp / f"{nome}.json").write_text(json.dumps(respostas))
        alvo = self.bin / nome
        alvo.write_text(f"#!{sys.executable}\nimport json,sys\nopen({str(self.tmp / 'args')!r},'a').write(json.dumps(sys.argv[1:])+'\\n')\n"
                        f"if {codigo}: sys.exit('sem acesso')\n"
                        f"r=json.load(open({str(self.tmp / (nome + '.json'))!r}))\nprint(json.dumps(r.get(sys.argv[-1], r.get('*'))))\n")
        alvo.chmod(0o755)

    def coletar(self, *args: str, entrada: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPTS / "collect.py"), *args, "--fire-out", str(self.out), "--run-id", RUN_ID,
                               "--cwd", str(self.tmp)], input=entrada, capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"})

    def campos(self, feito: subprocess.CompletedProcess) -> dict[str, str]:
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
        return dict(linha.split(": ", 1) for linha in feito.stdout.splitlines())

    def ticket(self, campos: dict[str, str]) -> str:
        self.assertTrue((Path(campos["run_dir"]) / "evidence").is_dir())
        texto = (Path(campos["run_dir"]) / "ticket.md").read_text()
        # o pedido do Planejador lê a chave e o título daqui
        self.assertEqual(assemble.TICKET_TITULO.search(texto).groups(), (campos["ticket"], campos["título"]))
        return texto

    def test_texto_sem_chave_usa_o_slug(self):
        campos = self.campos(self.coletar("texto", "--tipo", "Bug", entrada="Ação não salva\n\nAo tocar em salvar."))
        self.assertEqual((campos["ticket"], campos["chave"], campos["slug"], campos["tipo"]),
                         ("acao-nao-salva", "não", "acao-nao-salva", "Bug"))
        self.assertEqual(campos["run_dir"], str(self.out / "acao-nao-salva" / RUN_ID))
        texto = self.ticket(campos)
        self.assertTrue(texto.startswith("- fonte: texto\n"))
        self.assertIn("## Descrição\nAo tocar em salvar.\n", texto)

    def test_arquivo_com_chave_no_titulo(self):
        arquivo = self.tmp / "tarefa.md"
        arquivo.write_text("nota\n# PROJ-12: Novo filtro\ncorpo\n")
        campos = self.campos(self.coletar("arquivo", str(arquivo)))
        self.assertEqual((campos["ticket"], campos["chave"], campos["título"]), ("PROJ-12", "sim", "Novo filtro"))
        self.assertIn("## Descrição\nnota\ncorpo\n", self.ticket(campos))

    def test_github(self):
        self.falso("gh", {"*": ISSUE})
        campos = self.campos(self.coletar("github", "#7"))
        self.assertEqual((campos["ticket"], campos["tipo"]), ("GH-7", "Bug"))
        texto = self.ticket(campos)
        for trecho in ("- fonte: github https://github.com/o/r/issues/7\n", "### ana em 2026-12-01T00:00:00Z\nReproduzi.",
                       "- https://x.test/a.png (indisponível)"):
            self.assertIn(trecho, texto)
        self.assertEqual(json.loads((self.tmp / "args").read_text())[:3], ["issue", "view", "7"])

    def test_gitlab_por_url_ignora_nota_do_sistema(self):
        base = "projects/g%2Fsub%2Fr/issues/3"
        self.falso("glab", {base: {"iid": 3, "title": "Debug lento", "description": None, "labels": ["debug"],
                                   "web_url": "https://gl.test/g/sub/r/-/issues/3"},
                            f"{base}/notes?per_page=100&sort=asc": [{"system": True, "body": "mudou"},
                                                                    {"author": {"username": "bia"}, "created_at": "d", "body": "ok"}]})
        campos = self.campos(self.coletar("gitlab", "https://gl.test/g/sub/r/-/issues/3"))
        self.assertEqual((campos["ticket"], campos["tipo"]), ("GL-3", "-"))  # `debug` não é a palavra bug
        texto = self.ticket(campos)
        self.assertIn("### bia em d\nok", texto)
        self.assertNotIn("mudou", texto)
        self.assertIn('"--hostname", "gl.test"', (self.tmp / "args").read_text())

    def test_falha_sai_2_com_motivo_e_sem_pasta(self):
        self.falso("gh", {}, codigo=1)
        casos = {"origem falhou": ("github", "7"), "ref que vira opção": ("github", "7 --web"),
                 "texto vazio": ("texto",), "arquivo ausente": ("arquivo", str(self.tmp / "nao-existe"))}
        for nome, args in casos.items():
            with self.subTest(nome):
                feito = self.coletar(*args)
                self.assertEqual(feito.returncode, 2, feito.stderr)
                self.assertTrue(feito.stdout.startswith("motivo: "), feito.stdout)
                self.assertFalse(self.out.exists())

    def test_resposta_fora_do_formato_sai_2(self):
        self.falso("gh", {"*": {"number": 7}})
        self.assertIn("fora do formato esperado", self.coletar("github", "7").stdout)

    def test_run_id_repetido_nao_sobrescreve(self):
        self.campos(self.coletar("texto", entrada="Tarefa\num"))
        feito = self.coletar("texto", entrada="Tarefa\ndois")
        self.assertEqual(feito.returncode, 2)
        self.assertIn("já existe", feito.stdout)
        self.assertIn("um", (self.out / "tarefa" / RUN_ID / "ticket.md").read_text())

    def test_uso_errado_sai_1(self):
        for args in (("texto", "x"), ("github",), ("jira", "PROJ-1")):
            with self.subTest(args):
                self.assertEqual(self.coletar(*args).returncode, 1)

    def test_slug(self):
        self.assertEqual(collect.slug("日本"), "ticket")
        self.assertLessEqual(len(collect.slug("palavra " * 20)), 40)
        self.assertFalse(collect.slug("a" * 39 + " b").endswith("-"))


if __name__ == "__main__":
    unittest.main()
