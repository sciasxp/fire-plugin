"""`collect.py`: each source becomes `ticket.md` in the format `request.py` reads; a failure leaves no folder."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire/scripts"
sys.path.insert(0, str(SCRIPTS))
import collect  # noqa: E402
import assemble  # noqa: E402

RUN_ID = "20261223T120000Z"
ISSUE = {"number": 7, "title": "Corrige o prazo", "body": "Text\n![screen](https://x.test/a.png)", "url": "https://github.com/o/r/issues/7",
         "labels": [{"name": "type: bug"}],
         "comments": [{"author": {"login": "ana"}, "createdAt": "2026-12-01T00:00:00Z", "body": "Reproduzi."}]}


class CollectTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.out = self.tmp / "out"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()

    def fake(self, name: str, answers: dict[str, object], code: int = 0) -> None:
        """Executable `name` that answers by the last argument and keeps the arguments received."""
        (self.tmp / f"{name}.json").write_text(json.dumps(answers))
        target = self.bin / name
        target.write_text(f"#!{sys.executable}\nimport json,sys\nopen({str(self.tmp / 'args')!r},'a').write(json.dumps(sys.argv[1:])+'\\n')\n"
                        f"if {code}: sys.exit('no access')\n"
                        f"r=json.load(open({str(self.tmp / (name + '.json'))!r}))\nprint(json.dumps(r.get(sys.argv[-1], r.get('*'))))\n")
        target.chmod(0o755)

    def collect_task(self, *args: str, entry: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPTS / "collect.py"), *args, "--fire-out", str(self.out), "--run-id", RUN_ID,
                               "--cwd", str(self.tmp)], input=entry, capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"})

    def fields(self, result: subprocess.CompletedProcess) -> dict[str, str]:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return dict(line.split(": ", 1) for line in result.stdout.splitlines())

    def ticket(self, fields: dict[str, str]) -> str:
        self.assertTrue((Path(fields["run_dir"]) / "evidence").is_dir())
        text = (Path(fields["run_dir"]) / "ticket.md").read_text()
        # the Planner's request reads the key and the title from here
        self.assertEqual(assemble.TICKET_TITLE.search(text).groups(), (fields["ticket"], fields["title"]))
        return text

    def test_text_without_key_uses_the_slug(self):
        fields = self.fields(self.collect_task("text", "--type", "Bug", entry="Ação não salva\n\nAo tocar em salvar."))
        self.assertEqual((fields["ticket"], fields["key"], fields["slug"], fields["type"]),
                         ("acao-nao-salva", "no", "acao-nao-salva", "Bug"))
        self.assertEqual(fields["run_dir"], str(self.out / "acao-nao-salva" / RUN_ID))
        text = self.ticket(fields)
        self.assertTrue(text.startswith("- source: text\n"))
        self.assertIn("## Description\nAo tocar em salvar.\n", text)

    def test_run_id_defaults_to_the_current_time(self):
        # `--run-id $(date ...)` opens a permission prompt
        result = subprocess.run([sys.executable, str(SCRIPTS / "collect.py"), "text", "--fire-out", str(self.out)],
                                input="Novo filtro", capture_output=True, text=True)
        run_id = Path(self.fields(result)["run_dir"]).name
        started = datetime.strptime(run_id, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        self.assertLess(abs((datetime.now(timezone.utc) - started).total_seconds()), 60)

    def test_file_with_key_in_the_title(self):
        file = self.tmp / "task.md"
        file.write_text("nota\n# PROJ-12: Novo filtro\ncorpo\n")
        fields = self.fields(self.collect_task("file", str(file)))
        self.assertEqual((fields["ticket"], fields["key"], fields["title"]), ("PROJ-12", "yes", "Novo filtro"))
        self.assertIn("## Description\nnota\ncorpo\n", self.ticket(fields))

    def test_github(self):
        self.fake("gh", {"*": ISSUE})
        fields = self.fields(self.collect_task("github", "#7"))
        self.assertEqual((fields["ticket"], fields["type"]), ("GH-7", "Bug"))
        text = self.ticket(fields)
        for excerpt in ("- source: github https://github.com/o/r/issues/7\n", "### ana at 2026-12-01T00:00:00Z\nReproduzi.",
                       "- https://x.test/a.png (unavailable)"):
            self.assertIn(excerpt, text)
        self.assertEqual(json.loads((self.tmp / "args").read_text())[:3], ["issue", "view", "7"])

    def test_gitlab_by_url_ignores_system_note(self):
        base = "projects/g%2Fsub%2Fr/issues/3"
        self.fake("glab", {base: {"iid": 3, "title": "Debug lento", "description": None, "labels": ["debug"],
                                   "web_url": "https://gl.test/g/sub/r/-/issues/3"},
                            f"{base}/notes?per_page=100&sort=asc": [{"system": True, "body": "changed"},
                                                                    {"author": {"username": "bia"}, "created_at": "d", "body": "ok"}]})
        fields = self.fields(self.collect_task("gitlab", "https://gl.test/g/sub/r/-/issues/3"))
        self.assertEqual((fields["ticket"], fields["type"]), ("GL-3", "-"))  # `debug` is not the word bug
        text = self.ticket(fields)
        self.assertIn("### bia at d\nok", text)
        self.assertNotIn("changed", text)
        self.assertIn('"--hostname", "gl.test"', (self.tmp / "args").read_text())

    def test_failure_exits_2_with_reason_and_no_folder(self):
        self.fake("gh", {}, code=1)
        cases = {"source failed": ("github", "7"), "ref that becomes an option": ("github", "7 --web"),
                 "empty text": ("text",), "file missing": ("file", str(self.tmp / "does-not-exist"))}
        for name, args in cases.items():
            with self.subTest(name):
                result = self.collect_task(*args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertTrue(result.stdout.startswith("reason: "), result.stdout)
                self.assertFalse(self.out.exists())

    def test_unexpected_response_format_exits_2(self):
        self.fake("gh", {"*": {"number": 7}})
        self.assertIn("not in the expected format", self.collect_task("github", "7").stdout)

    def test_repeated_run_id_does_not_overwrite(self):
        self.fields(self.collect_task("text", entry="Task\num"))
        result = self.collect_task("text", entry="Task\ntwo")
        self.assertEqual(result.returncode, 2)
        self.assertIn("already exists", result.stdout)
        self.assertIn("um", (self.out / "task" / RUN_ID / "ticket.md").read_text())

    def test_wrong_usage_exits_1(self):
        for args in (("text", "x"), ("github",), ("jira", "PROJ-1")):
            with self.subTest(args):
                self.assertEqual(self.collect_task(*args).returncode, 1)

    def test_slug(self):
        self.assertEqual(collect.slug("日本"), "ticket")
        self.assertLessEqual(len(collect.slug("word " * 20)), 40)
        self.assertFalse(collect.slug("a" * 39 + " b").endswith("-"))


if __name__ == "__main__":
    unittest.main()
