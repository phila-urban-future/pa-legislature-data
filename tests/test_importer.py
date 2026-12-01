"""scripts/import_palegis.py and plan_load.py: whole-session loading.

Run from the repository root: python -m unittest discover -s tests
"""
import collections
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import import_palegis as I  # noqa: E402
import plan_load as P  # noqa: E402


def bill_xml(body, typ, number, title="An Act.", desc="House Bill", sess="0", year="2025"):
    return (f'<bill id="{year}{sess}{body}{typ}{number}"><sessionYear>{year}</sessionYear><session>{sess}</session>'
            f'<body>{body}</body><type description="{desc}">{typ}</type><number>{number}</number>'
            f'<shortTitle>{title}</shortTitle><sponsors/><printersNumberHistory/><actionHistory/></bill>')


def write(d, name, bills, total=None):
    path = Path(d) / name
    total = len(bills) if total is None else total
    path.write_text(f'<historyExport totalDocuments="{total}"><session year="2025" session="0">'
                    + "".join(bills) + "</session></historyExport>")
    return str(path)


class Roster(tempfile.TemporaryDirectory):
    def __init__(self, people=()):
        super().__init__()
        for i, (name, last, chamber, district, party, bio) in enumerate(people):
            d = Path(self.name) / "records" / str(i)
            d.mkdir(parents=True)
            (d / f"{i}.toml").write_text(
                f'full_name = "{name}"\nlast_name = "{last}"\nchamber = "{chamber}"\ndistrict = "{district}"\n'
                f'party = "{party}"\npalegis_bio_url = "https://x/bio/{bio}/y"\n')
        (Path(self.name) / "records").mkdir(exist_ok=True)

    def __enter__(self):
        return self

    @property
    def path(self):
        return str(Path(self.name) / "records")


class LoadHistory(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.roster = Roster()
        self.members = I.Members(self.roster.path)

    def tearDown(self):
        self.d.cleanup()
        self.roster.cleanup()

    def test_every_bill_is_loaded_in_all_mode_and_a_list_filters(self):
        f = write(self.d.name, "a.xml", [bill_xml("H", "B", "0001"), bill_xml("S", "B", "0002", desc="Senate Bill")])
        self.assertEqual(sorted(k[1] for k in I.load_history([f], None, self.members)), ["hb1", "sb2"])
        self.assertEqual(list(I.load_history([f], {("2025", "hb1")}, self.members)), [("2025", "hb1")])

    def test_a_count_that_disagrees_with_the_file_stops_the_load(self):
        f = write(self.d.name, "a.xml", [bill_xml("H", "B", "0001")], total=2)
        with self.assertRaises(SystemExit):
            I.load_history([f], None, self.members)

    def test_a_bill_listed_twice_stops_the_load(self):
        f = write(self.d.name, "a.xml", [bill_xml("H", "B", "0001"), bill_xml("H", "B", "0001")])
        with self.assertRaises(SystemExit):
            I.load_history([f], None, self.members)

    def test_administrative_documents_are_skipped_and_counted_not_silent(self):
        f = write(self.d.name, "a.xml", [bill_xml("H", "B", "0001"),
                                         bill_xml("H", "D", "0001", desc="House Discharge Resolution")])
        skipped = collections.Counter()
        bills = I.load_history([f], None, self.members, skipped)
        self.assertEqual(list(bills), [("2025", "hb1")])
        self.assertEqual(dict(skipped), {"House Discharge Resolution": 1})

    def test_special_sessions_keep_their_suffix(self):
        f = write(self.d.name, "a.xml", [bill_xml("H", "B", "0001", sess="1")])
        self.assertEqual(list(I.load_history([f], None, self.members)), [("2025", "hb1-ss1")])


class MemberIdentity(unittest.TestCase):
    def test_a_member_is_named_from_the_full_name_when_roll_calls_are_read_first(self):
        with Roster([("Brett Miller", "Miller", "house", "41", "R", "1")]) as r:
            m = I.Members(r.path)
            a = m.resolve("house", "42", "Dan Miller", "D", "2025", bio_id="1679")
            b = m.resolve("house", "42", "D. MILLER", "D", "2019")
            self.assertEqual((a, b), ("miller_dan", "miller_dan"))

    def test_a_current_member_is_not_matched_to_an_older_one_by_surname_alone(self):
        with Roster([("Milou Mackenzie", "Mackenzie", "house", "131", "R", "2")]) as r:
            m = I.Members(r.path)
            now = m.resolve("house", "131", "M. MACKENZIE", "R", "2025")
            then = m.resolve("house", "134", "MACKENZIE", "R", "2019")
            self.assertNotEqual(now, then)

    def test_two_districts_under_one_map_are_reported(self):
        with Roster() as r:
            m = I.Members(r.path)
            m.resolve("house", "10", "SMITH", "R", "2017")
            m.people["smith"]["terms"][("house", "2019")] = {"chamber": "house", "session_year": "2019", "district": "99"}
            self.assertEqual(m.suspects(), [("smith", "house", "2011", ["10", "99"])])

    def test_a_move_across_the_2022_map_is_not_reported(self):
        with Roster() as r:
            m = I.Members(r.path)
            m.resolve("house", "10", "SMITH", "R", "2019")
            m.people["smith"]["terms"][("house", "2025")] = {"chamber": "house", "session_year": "2025", "district": "99"}
            self.assertEqual(m.suspects(), [])


class PlanLoad(unittest.TestCase):
    def test_a_sheet_with_no_input_is_left_as_committed_and_recorded(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as out:
            Path(src, "bills.ndjson").write_text(json.dumps({"bill_id": "hb1", "session_year": "2025"}) + "\n")
            Path(src, "members.ndjson").write_text("")
            cwd = os.getcwd()
            os.chdir(ROOT)
            try:
                P.main(src, out)
            finally:
                os.chdir(cwd)
            self.assertEqual(Path(out, "sheets.txt").read_text().split(), ["members", "bills"])
            self.assertFalse(Path(out, "districts.delete").exists())


class ScopedPlan(unittest.TestCase):
    def test_loading_one_session_neither_writes_nor_deletes_the_others(self):
        recs = [{"bill_id": "hb1", "session_year": "2025"}, {"bill_id": "hb1", "session_year": "2023"}]
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as out:
            Path(src, "bills.ndjson").write_text("".join(json.dumps(r) + "\n" for r in recs))
            Path(src, "members.ndjson").write_text("")
            cwd = os.getcwd()
            os.chdir(ROOT)
            try:
                P.main(src, out, "2025")
            finally:
                os.chdir(cwd)
            self.assertEqual(sorted(p.name for p in Path(out, "bills").iterdir()), ["2025.ndjson"])
            stale = Path(out, "bills.delete").read_text().split()
            self.assertEqual([x for x in stale if not x.startswith("2025/")], [])


class LoaderShell(unittest.TestCase):
    """load.sh writes to the store, so it is not run here. These read it for the two rules a load depends on."""

    def test_a_load_never_deletes_a_member_and_reads_only_the_planned_sheets(self):
        text = (ROOT / "scripts" / "load.sh").read_text()
        self.assertIn('[ "$sheet" = members ] && lim=0', text)
        self.assertIn('sheets=$(cat "$plan/sheets.txt")', text)
        self.assertIn('"${PARTITIONS:-}"', text)

    def test_roll_calls_are_read_before_the_bill_files(self):
        text = (ROOT / "scripts" / "import_palegis.py").read_text()
        self.assertLess(text.index("rc_sources = ("), text.index("bills = load_history("),
                        "member ids come from the first name seen: full names first")


if __name__ == "__main__":
    unittest.main()
