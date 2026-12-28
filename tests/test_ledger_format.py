"""Ledger with safe append."""
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import ledger  # noqa: E402

class LedgerTest(unittest.TestCase):
    def test_concurrent_append_keeps_every_line(self):
        p = Path(tempfile.mkdtemp()) / "ledger.jsonl"
        threads = [threading.Thread(target=lambda i=i: [ledger.record_to(p, "x", i=i, j=j) for j in range(50)])
                   for i in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(ledger.read(p)), 400)

    def test_read_of_missing_file_is_empty(self):
        self.assertEqual(ledger.read(Path("/does/not/exist.jsonl")), [])
    def test_read_discards_truncated_last_line(self):
        p = Path(tempfile.mkdtemp()) / "ledger.jsonl"
        ledger.record_to(p, "a")
        ledger.record_to(p, "b")
        with open(p, "a", encoding="utf-8") as fh:
            fh.write('{"t": 1.0, "kind": "c", "x": "half')
        self.assertEqual([e["kind"] for e in ledger.read(p)], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
