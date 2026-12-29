from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from model import PLANS, PROJECTS, binding, canonical, defaults, plan, verify
from serve import Ledger, create


def proposal(case):
    b = PROJECTS[case]["test_blobs"]
    return {"id": "check-01", "expected": binding(case),
            "work": b["candidate"]["utf8"], "proof": b["evidence"]["utf8"]}


class Planning(unittest.TestCase):
    def test_change_acceptance(self):
        inputs = defaults(PLANS["G1"])
        a = plan("G1", deepcopy(inputs))
        self.assertEqual(a["winners"], ["Birch"])
        self.assertEqual([r["total_usd"] for r in a["rows"]], ["12.50", "10.00"])
        inputs["options"][1]["percent"] = "48"
        b = plan("G1", inputs)
        self.assertEqual(b["winners"], ["Aster"])
        self.assertEqual(a["rows"][0], b["rows"][0])
        self.assertEqual(b["rows"][1]["exact_total_usd"], "50/3")
        self.assertEqual(b["rows"][1]["total_usd"], "16.67")
        verify(b)
        b["rows"][0]["total_usd"] = "2"
        with self.assertRaises(ValueError):
            verify(b)

    def test_cost_and_hours(self):
        inputs = defaults(PLANS["G2"])
        for rate, winner, costs in [("18", ["Quill"], ["204.00", "268.00"]),
                                    ("48", ["Slate"], ["444.00", "348.00"]),
                                    ("30", ["Quill", "Slate"], ["300.00", "300.00"])]:
            inputs["rate"] = rate
            result = plan("G2", inputs)
            self.assertEqual(result["winners"], winner)
            self.assertEqual([x["total_usd"] for x in result["rows"]], costs)
            self.assertEqual([x["review_minutes"] for x in result["rows"]], ["480.00", "160.00"])

    def test_missing_invalid_and_zero(self):
        inputs = defaults(PLANS["G1"])
        for bad in (None, 1, False, "", "-1", "101", "1e1", "15.000", "=3"):
            inputs["options"][0]["percent"] = bad
            with self.assertRaises(ValueError):
                plan("G1", inputs)
        inputs["options"][0]["percent"] = "0"
        self.assertEqual(plan("G1", inputs)["winners"], ["Birch"])
        inputs["options"][1]["percent"] = "0"
        self.assertFalse(plan("G1", inputs)["winners"])

    def test_no_rounding_before_ranking(self):
        inputs = {"rate": "0.01", "jobs": "1",
                  "options": [{"fee": "0", "minutes": str(t), "percent": "100"} for t in [1, 2]]}
        result = plan("G1", inputs)
        self.assertEqual([r["total_usd"] for r in result["rows"]], ["0.00", "0.00"])
        self.assertEqual(result["winners"], ["Aster"])


class Handoff(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.db = Ledger(self.folder)

    def start(self, case, initial="predecessor"):
        return self.db.action({"op": "start", "case": case, "initial": initial})["workspace"]

    def test_bound_retries_and_isolated_copies(self):
        for case, alternate, field in [("G3", "other_tree", "work"), ("G4", "other_evidence", "proof")]:
            key = self.start(case)
            blobs = PROJECTS[case]["test_blobs"]
            request = proposal(case)
            wrong = {**request, field: blobs[alternate]["utf8"]}
            held = self.db.current(key, wrong)
            self.assertEqual(held["status"], "HOLD")
            self.assertEqual(held["before"], held["after"])
            self.assertIsNone(self.db.current(key)["saved"])
            applied = self.db.current(key, request)
            self.assertEqual(applied["status"], "APPLIED")
            self.assertEqual(applied["after"]["work.txt"], blobs["candidate"])
            self.assertEqual(applied["after"]["owner_note"], blobs["owner_note"])
            self.db = Ledger(self.folder)
            retry = self.db.current(key, request)
            self.assertEqual(retry["status"], "NO_CHANGE")
            self.assertEqual(self.db.current(key, wrong)["status"], "HOLD")
            stale = self.db.current(key, {**wrong, "id": "fresh"})
            self.assertIn("Stale predecessor", stale["reason"])
            for r in (held, applied, retry, stale):
                self.assertEqual(verify(r), r)
            self.assertEqual(self.db.current(key)["saved"], applied)
            self.assertIsNone(self.db.current(self.start(case))["saved"])
            retry["previous"]["proof"] = "changed"
            with self.assertRaises(ValueError):
                verify(retry)
        newer = self.start("G4", "newer")
        result = self.db.current(newer, proposal("G4"))
        self.assertEqual(result["status"], "HOLD")
        self.assertEqual(result["after"]["work.txt"], PROJECTS["G4"]["test_blobs"]["newer"])

    def test_independent_pins(self):
        key = self.start("G3")
        for pin in binding("G3"):
            req = proposal("G3")
            req["expected"][pin] = "a" * 64
            self.assertEqual(self.db.current(key, req)["status"], "HOLD")
        self.assertIsNone(self.db.current(key)["saved"])

    def test_competing_updates(self):
        key = self.start("G4")
        with ThreadPoolExecutor(4) as pool:
            statuses = list(pool.map(lambda _: self.db.current(key, proposal("G4"))["status"], range(4)))
        self.assertCountEqual(statuses, ["APPLIED", "NO_CHANGE", "NO_CHANGE", "NO_CHANGE"])

    def test_loopback(self):
        with create(0, self.folder) as server:
            th = Thread(target=server.serve_forever, daemon=True)
            th.start()
            host = f"127.0.0.1:{server.server_port}"
            def status(body, **headers):
                client = HTTPConnection(host, timeout=3)
                client.request("POST", "/action", body, {"Content-Type": "application/json", **headers})
                response = client.getresponse()
                response.read()
                client.close()
                return response.status
            try:
                body = canonical({"op": "start", "case": "G3", "initial": "predecessor"})
                origin = "http://" + host
                self.assertEqual(status(body), 403)
                self.assertEqual(status(body, Origin="https://example.invalid"), 403)
                self.assertEqual(status(body, Host="localhost", Origin=origin), 403)
                self.assertEqual(status(body, Origin=origin), 200)
                self.assertEqual(status(body, Origin=origin, **{"Content-Type": "text/plain"}), 415)
                for bad in ('{"op":"start","op":"start"}', '[]', body[:-1] + ',"extra":1}', 'NaN'):
                    self.assertEqual(status(bad, Origin=origin), 400)
            finally:
                server.shutdown()
                th.join()


if __name__ == "__main__":
    unittest.main()
