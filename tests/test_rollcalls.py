"""harvester/rollcalls.py: parsing palegis floor and committee roll-call pages.

Run from the repository root: python -m unittest discover -s tests
The fixtures are palegis pages saved gzipped, as the harvester caches them.
"""
import collections
import gzip
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harvester"))
import rollcalls as R  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "rollcalls"


def page(name):
    with gzip.open(FIX / f"{name}.html.gz", "rt", encoding="utf-8") as fh:
        return fh.read()


class FloorTest(unittest.TestCase):
    def test_house_final_passage(self):
        g = R.parse_floor(page("house-floor-416"), "house", "2025", 416)
        self.assertEqual(g["bill"], "hb1364")
        self.assertEqual(g["rc"]["date"], "2025-06-17")
        self.assertEqual(g["rc"]["motion"], "FINAL PASSAGE")
        self.assertEqual(len(g["voters"]), 203)
        votes = collections.Counter(v["vote"] for v in g["voters"])
        self.assertEqual((votes["Yea"], votes["Nay"]), (107, 96))
        abney = g["voters"][0]
        self.assertEqual((abney["bio_id"], abney["name"], abney["party"], abney["district"]),
                         ("1933", "Aerion Abney", "D", "19"))

    def test_senate_vote_on_a_house_bill(self):
        g = R.parse_floor(page("senate-floor-300"), "senate", "2025", 300)
        self.assertEqual(g["bill"], "hb1651")
        self.assertEqual(len(g["voters"]), 50)
        self.assertEqual(collections.Counter(v["vote"] for v in g["voters"])["No Vote"], 3)
        self.assertTrue(all(v["vote"] in R.VOTE for v in g["voters"]))


class CommitteeTest(unittest.TestCase):
    def test_committee_vote(self):
        g = R.parse_committee(page("house-cmte38-241"), "house", "2025", 38, 241)
        self.assertEqual(g["bill"], "hb1085")
        self.assertEqual(g["rc"]["date"], "2025-04-07")
        self.assertEqual(g["rc"]["motion"], "Report Bill As Committed (passed)")
        self.assertEqual(len(g["voters"]), 26)
        self.assertEqual(collections.Counter(v["party"] for v in g["voters"]), {"D": 14, "R": 12})
        self.assertTrue(all(v["vote"] == "Yea" for v in g["voters"]))


class HelpersTest(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(R.date_of("Tuesday Jun 17, 2025"), "2025-06-17")
        self.assertEqual(R.date_of("April 7, 2025"), "2025-04-07")
        self.assertIsNone(R.date_of("1:19 PM"))

    def test_bill_ids(self):
        self.assertEqual(R.bill_of('<a href="/legislation/bills/2025/hb1364">', "2025"), "hb1364")
        self.assertEqual(R.bill_of('<a href="/legislation/bills/2023/hb1?sessInd=1">', "2023"), "hb1-ss1")
        self.assertIsNone(R.bill_of('<a href="/legislation/bills/2023/hb1">', "2025"))


if __name__ == "__main__":
    unittest.main()
