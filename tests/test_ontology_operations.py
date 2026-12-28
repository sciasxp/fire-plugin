"""The acceptance and the audit tell apart creating, changing and retiring the same ID."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import audit, golden, synth  # noqa: E402


class OntologyMarkerTest(unittest.TestCase):
    """The ontology counts by the SHA of the base, by the marker `ontologia.json`; the layout before the migration does not count."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.git("init", "-q")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                              check=True, capture_output=True, text=True, env=self.env).stdout.strip()

    def make_commit(self) -> str:
        (self.repo / "README.md").write_text("x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        return self.git("rev-parse", "HEAD")

    def test_ontology_marker(self):
        for installed, expected in ((True, "ontologia.json"), (False, "")):
            with self.subTest(installed=installed):
                self.setUp()
                if installed:
                    synth._install_ontology(self.repo, fingerprints=True)
                self.assertEqual(audit.ontology_marker(str(self.repo), self.make_commit()), expected)

    def test_marker_only_counts_at_the_base_sha_never_in_the_checkout(self):
        base = self.make_commit()
        synth._install_ontology(self.repo, fingerprints=True)
        self.assertEqual(audit.ontology_marker(str(self.repo), base), "")

    def test_base_with_only_the_old_marker_counts_as_without_ontology(self):
        old = self.repo / "flows" / "_quality" / "ontology-tools.py"
        old.parent.mkdir(parents=True)
        old.write_text("# old engine\n")
        (self.repo / "Makefile").write_text("ontology-diff:\n\t@true\n")
        base = self.make_commit()
        self.assertEqual(audit.ontology_marker(str(self.repo), base), "")
        self.assertFalse(golden._ontology_in_base(str(self.repo), base))

    def test_ontology_in_base_requires_ontology_diff_in_the_makefile(self):
        synth._install_ontology(self.repo, fingerprints=True)
        self.assertTrue(golden._ontology_in_base(str(self.repo), self.make_commit()))
        (self.repo / "Makefile").write_text("verify:\n\t@true\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "without a target")
        self.assertFalse(golden._ontology_in_base(str(self.repo), "HEAD"))

    def test_audit_runs_the_diff_on_the_new_base(self):
        synth._install_ontology(self.repo, fingerprints=True)
        base = self.make_commit()
        contract = self.repo / "contract-r1.md"
        contract.write_text("## Ontology\n-\n## Knowledge\n-\n")
        run = {"base": f"main @ {base}", "repository": str(self.repo), "worktree": str(self.repo),
               "contract": contract.name}
        with mock.patch.object(subprocess, "run", wraps=subprocess.run) as calls:
            self.assertEqual(audit._audit_ontology(self.repo, run), [])
        self.assertTrue(any(c.args[0][:3] == ["make", "-s", "ontology-diff"] for c in calls.call_args_list))


class OntologyOperationsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.contract = self.root / "contract-r1.md"
        self.run = SimpleNamespace(f={"base": "main @ " + "a" * 40, "repository": str(self.root)}, notes=[])
        self.audit_run = {**self.run.f, "worktree": str(self.root), "contract": self.contract.name}

    def check(self, declarations, diff):
        self.contract.write_text("## Ontology\n" + declarations + "\n## Knowledge\n-\n")
        response = subprocess.CompletedProcess([], 0, json.dumps({"fingerprints_in_base": True, **diff}), "")
        with mock.patch.object(golden, "_ontology_in_base", return_value=True), \
                mock.patch.object(subprocess, "run", return_value=response):
            return (golden._ontology_defect(self.run, self.root, self.contract, "01"),
                    audit._audit_ontology(self.root, self.audit_run))

    def test_different_operation_with_the_same_id_is_rejected_on_acceptance_and_audit(self):
        for declared in ("creates", "changes", "retires"):
            for delivered in ("created", "changed", "retired", "terms_changed"):
                expected_key = {"creates": "created", "changes": "changed", "retires": "retired"}[declared]
                if delivered == expected_key:
                    continue
                with self.subTest(declared=declared, delivered=delivered):
                    defect, findings = self.check(f"- {declared}: term_Unidade", {delivered: ["term_Unidade"]})
                    self.assertTrue(defect)
                    self.assertIn(delivered, defect)
                    self.assertEqual([f.id for f in findings], ["M17"])

    def test_term_delivered_with_the_wrong_operation_is_rejected(self):
        for operation in ("created", "changed", "retired"):
            with self.subTest(operation=operation):
                defect, findings = self.check("- terms: Unidade", {operation: ["term_Unidade"]})
                self.assertTrue(defect)
                self.assertEqual([f.id for f in findings], ["M17"])

    def test_every_matching_operation_and_multiple_terms_are_accepted(self):
        defect, findings = self.check(
            "- creates: rule_new\n- changes: rule_current\n- retires: rule_old\n- terms: Unidade, Loja",
            {"created": ["rule_new"], "changed": ["rule_current"], "retired": ["rule_old"],
             "terms_changed": ["term_Unidade", "term_Loja"]})
        self.assertEqual((defect, findings), ("", []))

    def test_empty_ontology_only_accepts_an_empty_diff(self):
        self.assertEqual(self.check("-", {}), ("", []))
        defect, findings = self.check("-", {"created": ["rule_extra"]})
        self.assertIn("rule_extra", defect)
        self.assertEqual([f.id for f in findings], ["M17"])
