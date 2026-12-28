"""No file of the repository cites a term from the private list of whoever maintains the plugin.

The list stays outside the repository, so the terms themselves are not published: one regular expression per line in
`FIRE_TERMOS_INTERNOS` (default `~/.config/fire-plugin/termos-internos.txt`). Without the file, the test is skipped."""
from __future__ import annotations

import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
LIST = Path(os.environ.get("FIRE_TERMOS_INTERNOS") or Path.home() / ".config/fire-plugin/termos-internos.txt")


class InternalTermsTest(unittest.TestCase):
    @unittest.skipUnless(LIST.is_file(), f"without the list of terms in {LIST}")
    def test_no_file_cites_an_internal_term(self):
        terms = [t for t in LIST.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]
        self.assertTrue(terms, f"empty list: {LIST}")
        default = re.compile("|".join(f"(?:{t})" for t in terms), re.I)
        output = subprocess.run(["git", "-C", str(ROOT_DIR), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                               capture_output=True, check=True).stdout.decode()
        files = [name for name in output.split("\0") if name and (ROOT_DIR / name).is_file()]
        self.assertTrue(files)
        findings = []
        for name in files:
            text = (ROOT_DIR / name).read_text(encoding="utf-8", errors="replace")
            for n, line in enumerate([name, *text.splitlines()]):
                if finding := default.search(line):
                    findings.append(f"{name}:{n}: {finding[0]}")
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
