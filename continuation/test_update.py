import copy
import json
import unittest
from pathlib import Path
from update import propose, validate

class TestIndex(unittest.TestCase):
    def setUp(self):
        self.table = json.loads(Path(__file__).with_name("lanes.json").read_text())
        self.lane = "outcome-a"
        self.old = self.table[self.lane]["record"]
        self.new = dict(self.old, receipt="NEXT", stage="BUILDER_CHECKED")
    def test_every_seed_is_valid_and_replays_without_mutating(self):
        before = copy.deepcopy(self.table)
        for lane, entry in self.table.items():
            row = entry["record"]
            if row is None:
                continue
            with self.subTest(lane=lane):
                validate(row)
                self.assertIsNone(propose(self.table, lane, row["receipt"], row))
        self.assertEqual(self.table, before)
    def test_accept_without_mutating(self):
        before = copy.deepcopy(self.table)
        self.assertEqual(propose(self.table,self.lane,self.old["receipt"],self.new)["record"],self.new)
        self.assertEqual(self.table,before)
    def test_stale_predecessor(self):
        with self.assertRaisesRegex(ValueError,"stale"):
            propose(self.table,self.lane,"OLD",self.new)
    def test_replay(self):
        self.assertIsNone(propose(self.table,self.lane,"OLD",self.old))
    def test_changed_receipt(self):
        with self.assertRaisesRegex(ValueError,"same receipt"):
            propose(self.table,self.lane,self.old["receipt"],dict(self.old,next="changed"))
    def test_invalid_locator(self):
        for url in ["https://drive.google.com.evil.test/file", "https://drive.google.com/file?token=x"]:
            with self.assertRaises(ValueError):
                validate(dict(self.new,evidence=url))
    def test_kimi_same_candidate(self):
        kimi = dict(self.new,receipt="FINISH",stage="KIMI_CHECKED")
        with self.assertRaisesRegex(ValueError,"builder check"):
            propose(self.table,self.lane,self.old["receipt"],kimi)
        self.table[self.lane]["record"] = self.new
        with self.assertRaisesRegex(ValueError,"same candidate"):
            propose(self.table,self.lane,"NEXT",dict(kimi,head="a"*40))
        self.assertEqual(propose(self.table,self.lane,"NEXT",kimi)["record"],kimi)

if __name__ == "__main__":
    unittest.main()
