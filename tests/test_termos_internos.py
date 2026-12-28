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
        default = re.compile("|".join(f"(?:{t})" for t in termos), re.I)
        output = subprocess.run(["git", "-C", str(RAIZ), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                               capture_output=True, check=True).stdout.decode()
        files = [name for name in output.split("\0") if name and (RAIZ / name).is_file()]
        self.assertTrue(files)
        findings = []
        for name in files:
            text = (RAIZ / name).read_text(encoding="utf-8", errors="replace")
            for n, line in enumerate([name, *text.splitlines()]):
                if finding := default.search(line):
                    findings.append(f"{name}:{n}: {finding[0]}")
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
