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


def committed_members(people):
    """A temporary committed members sheet. people: (member_id, full_name, chamber, district, party, bio)."""
    d = tempfile.TemporaryDirectory()
    for mid, name, chamber, district, party, bio in people:
        Path(d.name, f"{mid}.toml").write_text(
            f'member_id = "{mid}"\nfull_name = "{name}"\npalegis_names = ["{name}"]\nnote = "outside the roster"\n'
            + (f'palegis_bio_id = "{bio}"\n' if bio else "")
            + f'\n[[terms]]\nchamber = "{chamber}"\ndistrict = "{district}"\nparty = "{party}"\nsession_year = "2025"\n')
    return d


class CommittedIdsWin(unittest.TestCase):
    def test_a_committed_id_is_reused_whatever_order_people_are_met_in(self):
        with Roster() as r, committed_members([("killion", "Killion", "house", "168", "R", "")]) as c:
            for order in (("senate", "house"), ("house", "senate")):
                m = I.Members(r.path, c)
                got = {ch: m.resolve(ch, "9" if ch == "senate" else "168", "KILLION", "R", "2025") for ch in order}
                self.assertEqual(got["house"], "killion", order)
                self.assertNotEqual(got["senate"], "killion", order)

    def test_two_committed_people_who_could_be_this_one_stop_the_load(self):
        with Roster() as r, committed_members([("lewis_a", "A. Lewis", "house", "1", "D", ""),
                                               ("lewis_b", "B. Lewis", "house", "1", "D", "")]) as c:
            m = I.Members(r.path, c)
            with self.assertRaises(SystemExit):
                m.resolve("house", "1", "LEWIS", "D", "2025")

    def test_a_new_person_never_takes_a_committed_id(self):
        with Roster() as r, committed_members([("smith", "Smith", "house", "5", "R", "")]) as c:
            m = I.Members(r.path, c)
            self.assertNotEqual(m.resolve("house", "77", "SMITH", "D", "2025"), "smith")


class Names(unittest.TestCase):
    def test_an_initial_glued_to_the_surname_is_two_words(self):
        self.assertEqual(I.name_parts("J.HARRIS"), ("j", "harris"))
        self.assertEqual(I.name_parts("M. MACKENZIE"), ("m", "mackenzie"))

    def test_a_glued_initial_matches_the_roster_member(self):
        with Roster([("Jordan Harris", "Harris", "house", "186", "D", "7")]) as r:
            m = I.Members(r.path)
            self.assertEqual(m.resolve("house", "186", "J.HARRIS", "D", "2023"), "harris")


def sponsored_bill(names):
    sp = "".join(f'<sponsor sequenceNumber="{i + 1:02d}" party="D" body="H" districtNumber="{i + 10}">{n}</sponsor>'
                 for i, n in enumerate(names))
    return (bill_xml("H", "B", "0001").replace("<sponsors/>", f"<sponsors>{sp}</sponsors>"))


class Sponsors(unittest.TestCase):
    def build(self, names):
        with tempfile.TemporaryDirectory() as d, Roster() as r:
            f = write(d, "a.xml", [sponsored_bill(names)])
            return list(I.load_history([f], None, I.Members(r.path)).values())[0]

    def test_a_withdrawn_prime_sponsor_is_not_a_member_and_leaves_no_prime(self):
        rec = self.build(["PRIME SPONSOR WITHDREW", "NELSON"])
        self.assertNotIn("prime_sponsor", rec)
        self.assertEqual([s["role"] for s in rec["sponsors"]], ["co"])

    def test_sponsors_withdrawn_is_not_a_member(self):
        rec = self.build(["NELSON", "SPONSORS WITHDRAWN"])
        self.assertEqual(len(rec["sponsors"]), 1)
        self.assertEqual(rec["prime_sponsor"], rec["sponsors"][0]["member_id"])


def rc(chamber="house", kind="committee", tally="22-15", votes=None, **kw):
    return {"chamber": chamber, "kind": kind, "tally": tally, "votes": votes or {"a": "Ayes", "b": "Nays"}, **kw}


class RollCalls(unittest.TestCase):
    def test_the_same_vote_from_two_sources_is_kept_once(self):
        bills = {("2025", "hb1"): {}}
        I.attach_roll_calls(bills, [{("2025", "hb1"): [rc(committee_code="62", rc_number=751)]},
                                    {("2025", "hb1"): [rc(date="2025-06-16", motion="Re-report")]}])
        self.assertEqual(len(bills[("2025", "hb1")]["roll_calls"]), 1)

    def test_a_roll_call_number_repeated_in_another_session_or_bill_is_kept(self):
        a, b = ("2023", "hb1"), ("2025", "hb1")
        bills = {a: {}, b: {}}
        I.attach_roll_calls(bills, [{a: [rc(kind="floor", rc_number=13, votes={"a": "Ayes"})],
                                     b: [rc(kind="floor", rc_number=13, votes={"b": "Nays"})]}])
        self.assertEqual((len(bills[a]["roll_calls"]), len(bills[b]["roll_calls"])), (1, 1))

    def test_different_votes_on_one_bill_are_both_kept(self):
        bills = {("2025", "hb1"): {}}
        I.attach_roll_calls(bills, [{("2025", "hb1"): [rc(rc_number=1, committee_code="1"),
                                                      rc(rc_number=2, committee_code="1", votes={"a": "Nays"})]}])
        self.assertEqual(len(bills[("2025", "hb1")]["roll_calls"]), 2)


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

    def test_a_file_with_no_document_count_cannot_be_checked_and_stops(self):
        path = Path(self.d.name) / "a.xml"
        path.write_text("<historyExport><session>" + bill_xml("H", "B", "0001") + "</session></historyExport>")
        with self.assertRaises(SystemExit):
            I.load_history([str(path)], None, self.members)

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


class ImporterOrder(unittest.TestCase):
    """The importer's order of work, read from its source."""

    def test_roll_calls_are_read_before_the_bill_files(self):
        text = (ROOT / "scripts" / "import_palegis.py").read_text()
        self.assertLess(text.index("rc_sources = ("), text.index("bills = load_history("),
                        "member ids come from the first name seen: full names first")


if __name__ == "__main__":
    unittest.main()


class TidyNameTest(unittest.TestCase):
    def test_palegis_capitals_become_names(self):
        for printed, want in [("DeLUCA", "DeLuca"), ("McGINNIS", "McGinnis"), ("DiGIROLAMO", "DiGirolamo"),
                              ("O'NEILL", "O'Neill"), ("BROWN-AMEN", "Brown-Amen"), ("SMITH", "Smith"),
                              ("JOHN SMITH", "John Smith"), ("John Inglis III", "John Inglis III"),
                              ("Martina White", "Martina White")]:
            self.assertEqual(I.tidy_name(printed), want)
