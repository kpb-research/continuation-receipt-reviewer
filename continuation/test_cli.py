import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent

class PublicCLI(unittest.TestCase):
    def test_proposal_and_rejections(self):
        with tempfile.TemporaryDirectory() as d:
            idx = Path(d) / "index.json"
            rec = Path(d) / "receipt.json"
            seed = (ROOT / "lanes.json").read_bytes()
            idx.write_bytes(seed)
            data = json.loads(seed)
            old = data["outcome-a"]["record"]
            b = json.loads((ROOT / "demo-builder.json").read_text())
            r = json.loads((ROOT / "demo-review.json").read_text())

            def run(row, pred, lane="outcome-a"):
                rec.write_text(json.dumps(row))
                before = idx.read_bytes()
                p = subprocess.run([sys.executable, "-ISB", str(ROOT / "update.py"), "--index", str(idx),
                                    lane, "--expected", pred, "--receipt", str(rec)], capture_output=True)
                self.assertEqual(idx.read_bytes(), before)
                return p

            p = run(b, old["receipt"])
            self.assertEqual(p.returncode, 0)
            after = json.loads(p.stdout)
            self.assertEqual(after["outcome-a"]["record"], b)
            self.assertEqual(after["review-b"], data["review-b"])
            self.assertEqual(after["planned-c"], data["planned-c"])
            p = run(old, "STALE")
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b"NO_CHANGE\n"))

            def hold(row, pred, marker):
                p = run(row, pred)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(p.stdout, b"")
                self.assertIn(marker, p.stderr.decode())

            hold(b, "WRONG", "stale predecessor")
            hold(dict(old, next="altered"), old["receipt"], "same receipt changed")
            hold(r, old["receipt"], "builder check")
            for u in ["https://github.com.evil.test/repo", "https://github.com/repo?token=FAKE", "https://github.com/repo#fake"]:
                hold(dict(b, evidence=u), old["receipt"], "clean approved")
            for action in ["", "x"*321, "one\nsecond"]:
                hold(dict(b, next=action), old["receipt"], "one short next")
            p = run(b, "NONE", "planned-c")
            self.assertEqual(p.returncode, 0)
            self.assertEqual(json.loads(p.stdout)["planned-c"]["record"], b)
            idx.write_text(json.dumps(after))
            hold(dict(r, tree="f"*40), b["receipt"], "same candidate")
            p = run(r, b["receipt"])
            self.assertEqual(p.returncode, 0)
            self.assertEqual(json.loads(p.stdout)["outcome-a"]["record"], r)

if __name__ == "__main__":
    unittest.main()
