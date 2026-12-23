"""Nenhum arquivo do repositório cita termo da lista particular de quem mantém o plugin.

A lista fica fora do repositório, para não publicar os próprios termos: uma expressão regular por linha em
`FIRE_TERMOS_INTERNOS` (padrão `~/.config/fire-plugin/termos-internos.txt`). Sem o arquivo, o teste é pulado."""
from __future__ import annotations

import os
import re
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
LISTA = Path(os.environ.get("FIRE_TERMOS_INTERNOS") or Path.home() / ".config/fire-plugin/termos-internos.txt")


class TermosInternosTest(unittest.TestCase):
    @unittest.skipUnless(LISTA.is_file(), f"sem a lista de termos em {LISTA}")
    def test_nenhum_arquivo_cita_termo_interno(self):
        termos = [t for t in LISTA.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]
        self.assertTrue(termos, f"lista vazia: {LISTA}")
        padrao = re.compile("|".join(f"(?:{t})" for t in termos), re.I)
        saida = subprocess.run(["git", "-C", str(RAIZ), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                               capture_output=True, check=True).stdout.decode()
        arquivos = [nome for nome in saida.split("\0") if nome and (RAIZ / nome).is_file()]
        self.assertTrue(arquivos)
        achados = []
        for nome in arquivos:
            texto = (RAIZ / nome).read_text(encoding="utf-8", errors="replace")
            for n, linha in enumerate([nome, *texto.splitlines()]):
                if achado := padrao.search(linha):
                    achados.append(f"{nome}:{n}: {achado[0]}")
        self.assertEqual(achados, [])


if __name__ == "__main__":
    unittest.main()
