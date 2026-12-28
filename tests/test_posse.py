"""Prova de posse do teardown no harness dourado (`modos/teardown.md`, passo 2), inclusive o envio por pilha."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import golden  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo: Path, nome: str, texto: str) -> str:
    (repo / nome).write_text(texto)
    git(repo, "add", nome)
    git(repo, "commit", "-qm", nome)
    return git(repo, "rev-parse", "HEAD")


class PosseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        raiz = Path(tmp.name)
        origem, self.repo = raiz / "origem.git", raiz / "repo"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origem)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        for chave, valor in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(self.repo, "config", chave, valor)
        git(self.repo, "remote", "add", "origin", str(origem))
        commit(self.repo, "f", "a\nb\nc\n")
        git(self.repo, "switch", "-qc", "epic")
        self.base = commit(self.repo, "e", "epic\n")
        git(self.repo, "switch", "-qc", "feat/PROJ-2-x")
        commit(self.repo, "f", "a\nB\nc\n")
        self.validado = commit(self.repo, "g", "novo\n")
        # Pilha do ticket anterior, publicada a partir de main.
        git(self.repo, "switch", "-qc", "develop-proj-1", "main")
        self.partida = commit(self.repo, "o", "anterior\n")
        git(self.repo, "switch", "-qc", "develop-proj-2")
        git(self.repo, "cherry-pick", f"{self.base}..{self.validado}")
        self.publicado = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "push", "-q", "origin", "develop-proj-1", "develop-proj-2")
        self.run_dir = raiz / "run"
        self.run_dir.mkdir()

    def run_fire(self, *notas: str) -> golden.Run:
        run = golden.Run(self.run_dir, "PROJ-2", {
            "repository": str(self.repo), "branch": "feat/PROJ-2-x",
            "last validated commit": self.validado, "base": f"epic @ {self.base}"})
        run.notes = list(notas)
        return run

    def test_sem_nota_a_feat_fora_do_remoto_recusa(self):
        self.assertEqual(golden._remote_contains(self.run_fire()), (False, "branch ausente no remoto"))

    def test_nota_de_publicacao_com_mesmo_patch_prova(self):
        nota = f"- 2026-11-23T20:18:52Z publication: develop-proj-2 {self.partida}..{self.publicado}"
        self.assertEqual(golden._remote_contains(self.run_fire(nota)), (True, self.publicado))

    def test_patch_diferente_recusa(self):
        git(self.repo, "switch", "-q", "develop-proj-2")
        extra = commit(self.repo, "g", "novo\nextra\n")
        git(self.repo, "push", "-q", "origin", "develop-proj-2")
        nota = f"- 2026-11-23T20:18:52Z publication: develop-proj-2 {self.partida}..{extra}"
        self.assertEqual(golden._remote_contains(self.run_fire(nota)), (False, "patch publicado diferente do validado"))

    def test_publicado_fora_da_branch_publicada_recusa(self):
        nota = f"- 2026-11-23T20:18:52Z publication: develop-proj-1 {self.partida}..{self.publicado}"
        self.assertEqual(golden._remote_contains(self.run_fire(nota)), (False, "SHA publicado não está no remoto"))

    def test_correcao_na_pilha_repete_a_partida_da_origem(self):
        # A correção acumula commits novos na feat e na pilha; só a partida da origem compara a entrega inteira.
        anterior = self.publicado
        git(self.repo, "switch", "-q", "feat/PROJ-2-x")
        self.validado = commit(self.repo, "h", "correcao\n")
        git(self.repo, "switch", "-q", "develop-proj-2")
        git(self.repo, "cherry-pick", self.validado)
        publicado = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "push", "-q", "origin", "develop-proj-2")
        inteira = f"- 2026-11-24T10:00:00Z publication: develop-proj-2 {self.partida}..{publicado}"
        so_delta = f"- 2026-11-24T10:00:00Z publication: develop-proj-2 {anterior}..{publicado}"
        self.assertEqual(golden._remote_contains(self.run_fire(inteira)), (True, publicado))
        self.assertEqual(golden._remote_contains(self.run_fire(so_delta)), (False, "patch publicado diferente do validado"))

    def test_intervalo_vazio_recusa(self):
        nota = f"- 2026-11-23T20:18:52Z publication: develop-proj-2 {self.publicado}..{self.publicado}"
        self.assertEqual(golden._remote_contains(self.run_fire(nota)), (False, "patch publicado diferente do validado"))


if __name__ == "__main__":
    unittest.main()
