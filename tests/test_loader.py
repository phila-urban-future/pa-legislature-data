"""scripts/load.py: the parts that decide what a load may touch.

Needs the gitsheets package (requirements.txt); a missing package is an error, not a skip.
Run from the repository root: python -m unittest discover -s tests
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import load as L  # noqa: E402


RECS = [{"bill_id": "hb1", "session_year": "2025"}, {"bill_id": "hb1", "session_year": "2023"}]
HAVE = {"2025/hb1": "a", "2025/hb2": "b", "2023/hb1": "c", "2021/hb9": "d"}


class Scope(unittest.TestCase):
    def test_one_session_loads_and_deletes_only_within_itself(self):
        recs, have = L.scope("bills", RECS, HAVE, {"2025"})
        self.assertEqual([r["session_year"] for r in recs], ["2025"])
        self.assertEqual(sorted(have), ["2025/hb1", "2025/hb2"])

    def test_no_partitions_means_everything(self):
        self.assertEqual(L.scope("bills", RECS, HAVE, set()), (RECS, HAVE))

    def test_memos_and_leadership_are_scoped_like_bills(self):
        recs = [{"session_year": "2025"}, {"session_year": "2027"}]
        have = {"2025/a": "x", "2027/house/b": "y"}
        for sheet in ("memos", "leadership"):
            self.assertEqual(L.scope(sheet, recs, have, {"2027"}),
                             ([{"session_year": "2027"}], {"2027/house/b": "y"}))

    def test_other_sheets_are_never_scoped(self):
        members = [{"member_id": "a"}]
        self.assertEqual(L.scope("members", members, {"a": "x"}, {"2025"}), (members, {"a": "x"}))

    def test_members_are_add_only_and_absent_ones_are_kept_not_an_error(self):
        self.assertEqual(L.deletions("members", ["a", "b", "c"], 0), ([], None))

    def test_other_sheets_stop_past_the_limit_and_otherwise_delete(self):
        self.assertEqual(L.deletions("bills", ["a"], 25), (["a"], None))
        gone, problem = L.deletions("bills", ["a", "b"], 1)
        self.assertEqual(gone, ["a", "b"])
        self.assertIn("2 records", problem)

    def test_only_this_repositorys_sheets_are_loaded(self):
        self.assertEqual(L.SHEETS, ["members", "bills", "districts", "committees", "memos", "leadership"])


if __name__ == "__main__":
    unittest.main()
