"""scripts/publish_charts.py: the chart-ready tables built from bill records.

Run from the repository root: python -m unittest discover -s tests
"""
import csv
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import publish_charts as C  # noqa: E402


def bill(typ="House Bill", chamber="house", outcome="died", year="2025", dates=("2025-03-01",), special=None):
    r = {"type": typ, "chamber": chamber, "outcome": outcome, "session_year": year,
         "actions": [{"seq": i, "date": d} for i, d in enumerate(dates)]}
    if special:
        r["special_session"] = special
    return r


class SessionLabel(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(C.session_label("2025", None), "2025-26")
        self.assertEqual(C.session_label("2099", None), "2099-00")
        self.assertEqual(C.session_label("2023", 1), "2023-24 special")


class Counting(unittest.TestCase):
    def test_year_is_first_action_not_session_start(self):
        k = C.row_key(bill(dates=("2026-01-05", "2025-12-30")))
        self.assertEqual(k[0], "2025")
        k = C.row_key(bill(dates=("2026-02-01",)))
        self.assertEqual(k[0], "2026")
        self.assertEqual(k[1], "2025-26")

    def test_kind(self):
        self.assertEqual(C.row_key(bill("Senate Resolution", "senate"))[3], "resolution")
        self.assertEqual(C.row_key(bill("Senate Bill", "senate"))[3], "bill")

    def test_undated_left_out_and_counted(self):
        counts, undated = C.count([bill(), bill(), bill(dates=())])
        self.assertEqual(sum(counts.values()), 2)
        self.assertEqual(undated, 1)

    def test_csv_is_sorted_and_has_header(self):
        counts, _ = C.count([bill(outcome="passed"), bill(), bill(chamber="senate", typ="Senate Bill")])
        rows = list(csv.reader(io.StringIO(C.bills_by_year_csv(counts))))
        self.assertEqual(rows[0], C.HEADER)
        self.assertEqual(rows[1:], sorted(rows[1:]))
        self.assertEqual(sum(int(r[-1]) for r in rows[1:]), 3)


class Published(unittest.TestCase):
    def test_catalog_matches_csv_header(self):
        cat = json.loads((ROOT / "charts" / "catalog.json").read_text())
        for ds in cat["datasets"]:
            header = next(csv.reader(open(ROOT / "charts" / ds["file"])))
            self.assertEqual([c["name"] for c in ds["columns"]], header)
            self.assertIn(ds["measure"], header)


if __name__ == "__main__":
    unittest.main()
