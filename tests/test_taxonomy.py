"""taxonomy/: the area rules and the committed bill_areas.csv.

Run from the repository root: python -m unittest discover -s tests
"""
import contextlib
import csv
import glob
import io
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "taxonomy"))
import build_areas as B  # noqa: E402
import rules as R  # noqa: E402

ORDER = [r["area_id"] for r in csv.DictReader(open(os.path.join(ROOT, "taxonomy", "shared_areas.csv"), encoding="utf-8"))]


def area(title, actions=()):
    v, basis = B.votes_for({"bill_id": "t", "title": title, "actions": list(actions)})
    return B.pick(v, ORDER)[0], basis


class Tables(unittest.TestCase):
    def test_every_area_the_rules_use_is_published(self):
        used = {a for a, _ in R.TITLE_AREA.values()} | {x[1] for x in R.ACT_RULES} | {x[1] for x in R.TITLE_RULES} \
            | {x[1] for x in R.COMMITTEE_RULES} | {"ceremonial", "govt_ethics"}
        self.assertEqual(sorted(used - set(ORDER)), [])

    def test_every_title_has_a_name_check_and_none_is_spare(self):
        self.assertEqual(sorted(set(R.TITLE_AREA) ^ set(R.TITLE_NAMES)), [])


class Signals(unittest.TestCase):
    def test_statute_title_decides(self):
        self.assertEqual(area("An Act amending Title 75 (Vehicles) of the Pennsylvania Consolidated Statutes, in "
                              "general provisions, further providing for definitions.")[0], "transport")

    def test_a_catch_all_title_loses_to_the_subject(self):
        a, _ = area("An Act amending Title 53 (Municipalities Generally) of the Pennsylvania Consolidated Statutes, "
                    "providing for multiple-unit dwelling zoning ordinances.")
        self.assertEqual(a, "housing_land")

    def test_an_unknown_title_number_stops_the_build(self):
        with self.assertRaises(SystemExit):
            area("An Act amending Title 99 (Made Up) of the Pennsylvania Consolidated Statutes, in general provisions.")

    def test_a_reused_title_number_stops_the_build(self):
        with self.assertRaises(SystemExit):
            area("An Act amending Title 75 (Education) of the Pennsylvania Consolidated Statutes, in general provisions.")

    def test_a_listed_source_typo_is_accepted_and_the_number_is_trusted(self):
        a, _ = area("An Act amending Title 35 (Municipalities Generally) of the Pennsylvania Consolidated Statutes, "
                    "providing for opioid stewardship.")
        self.assertEqual(a, "health_human")

    def test_a_typo_not_on_the_list_still_stops_the_build(self):
        with self.assertRaises(SystemExit):
            area("An Act amending Title 35 (Education) of the Pennsylvania Consolidated Statutes, in general provisions.")

    def test_an_act_citation_is_not_read_as_a_title(self):
        self.assertEqual(B.statute_titles("An Act amending the act of April 9, 1929 (P.L.177, No.175), known as "
                                          "The Administrative Code of 1929, in finance."), [])

    def test_honors_are_ceremonial_and_positions_are_not(self):
        self.assertEqual(area('A Resolution recognizing January 11, 2014, as "National Human Trafficking Awareness '
                              'Day" in Pennsylvania.')[0], "ceremonial")
        self.assertNotEqual(area("A Resolution declaring youth violence a public health epidemic.")[0], "ceremonial")

    def test_who_is_asked_to_study_it_does_not_decide_the_subject(self):
        a, _ = area("A Resolution directing the Legislative Budget and Finance Committee to conduct a study of "
                    "fees for the consumptive use of water.")
        self.assertEqual(a, "env_energy")

    def test_pooled_committees_say_nothing(self):
        acts = [{"action": "Referred to", "body": "APPROPRIATIONS"}, {"action": "Referred to", "body": "RULES"}]
        self.assertEqual(area("An Act providing for something unrelated to any word here.", acts), ("other", []))

    def test_a_committee_votes_once_per_area(self):
        acts = [{"action": "Referred to", "body": "TRANSPORTATION"}, {"action": "Re-referred to", "body": "TRANSPORTATION"}]
        v, _ = B.votes_for({"bill_id": "t", "title": "An Act providing for nothing.", "actions": acts})
        self.assertEqual(v["transport"], 1)


class WordBoundaries(unittest.TestCase):
    def test_short_words_do_not_fire_inside_longer_words(self):
        for title in ("An Act providing for fundamental and supplemental reports.",
                      "An Act providing for the current parent and the broad trail.",
                      "An Act providing for the parts of a window."):
            self.assertEqual(area(title), ("other", []), title)

    def test_the_words_themselves_still_fire(self):
        self.assertEqual(area("An Act providing for mental health first aid.")[0], "health_human")
        self.assertEqual(area("An Act providing for rent stabilization.")[0], "housing_land")
        self.assertEqual(area("An Act providing for road and rail crossings.")[0], "transport")

    def test_the_human_services_code_is_the_public_welfare_code(self):
        self.assertEqual(area("An Act amending the act of June 13, 1967 (P.L.31, No.21), known as the Human Services "
                              "Code, in public assistance, further providing for definitions.")[0], "health_human")


class AuditFindings(unittest.TestCase):
    """Four cases an independent audit found on main, each reproduced over all 31,506 bills before fixing."""

    def test_an_honor_with_a_policy_word_and_a_committee_is_still_ceremonial(self):
        acts = [{"action": "Referred to", "body": "EDUCATION"}]
        self.assertEqual(area("A Resolution recognizing the month of April as School Director Recognition Month.", acts)[0],
                         "ceremonial")

    def test_committees_that_name_one_area_give_it_one_vote(self):
        acts = [{"action": "Referred to", "body": "HEALTH"}, {"action": "Referred to", "body": "HUMAN SERVICES"}]
        v, _ = B.votes_for({"bill_id": "t", "title": "An Act providing for nothing.", "actions": acts})
        self.assertEqual(v["health_human"], 1)

    def test_a_title_name_must_start_with_the_expected_words(self):
        with self.assertRaises(SystemExit):
            area("An Act amending Title 1 (Municipalities Generally) of the Pennsylvania Consolidated Statutes.")

    def test_a_wrong_bills_folder_is_an_error_not_an_empty_file(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                B.main(["--bills", d, "--out", os.path.join(d, "x.csv")])


class Output(unittest.TestCase):
    """The rules run over every bill in the store, and every committed row is what they give that bill now.

    Bills loaded after bill_areas.csv was last rebuilt are allowed and only counted, so a data load does not turn CI
    red. A statute title the rules do not know still stops the build, and so fails here.
    """

    @classmethod
    def setUpClass(cls):
        cls.order = B.area_order()
        cls.current = {(r["session_year"], r["bill_id"]): r for r in B.classify(os.path.join(ROOT, "bills"), cls.order)}
        with open(os.path.join(ROOT, "taxonomy", "bill_areas.csv"), newline="", encoding="utf-8") as fh:
            cls.reader_fields = csv.DictReader(fh).fieldnames
        with open(os.path.join(ROOT, "taxonomy", "bill_areas.csv"), newline="", encoding="utf-8") as fh:
            cls.committed = list(csv.DictReader(fh))

    def test_the_rules_run_over_every_bill(self):
        records = glob.glob(os.path.join(ROOT, "bills", "*", "*.toml"))
        self.assertEqual(len(self.current), len(records), "two records share a (session_year, bill_id)")

    def test_columns(self):
        self.assertEqual(self.reader_fields, B.FIELDS)

    def test_each_bill_once_in_a_published_area(self):
        keys = [(r["session_year"], r["bill_id"]) for r in self.committed]
        self.assertTrue(keys)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue({r["area_id"] for r in self.committed} <= set(ORDER))

    def test_every_committed_row_is_a_bill_and_is_current(self):
        missing = [k for k in ((r["session_year"], r["bill_id"]) for r in self.committed) if k not in self.current]
        self.assertEqual(missing[:10], [], f"{len(missing)} rows name no bill record")
        stale = [r for r in self.committed if r != self.current[(r["session_year"], r["bill_id"])]]
        self.assertEqual([(r["session_year"], r["bill_id"]) for r in stale[:10]], [],
                         f"{len(stale)} rows are stale: rerun python taxonomy/build_areas.py")

    def test_newer_bills_are_counted_not_failed(self):
        newer = set(self.current) - {(r["session_year"], r["bill_id"]) for r in self.committed}
        print(f"\nbill_areas.csv: {len(self.committed)} rows; {len(newer)} newer bills not in it yet", file=sys.stderr)

    def test_main_writes_the_file(self):
        argv = sys.argv
        try:
            with tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, "bills", "2025"))
                with open(os.path.join(d, "bills", "2025", "hb1.toml"), "w", encoding="utf-8") as fh:
                    fh.write('bill_id = "hb1"\nsession_year = "2025"\ntitle = "An Act amending Title 75 (Vehicles) of the '
                             'Pennsylvania Consolidated Statutes."\n')
                sys.argv = ["build_areas", "--bills", os.path.join(d, "bills"), "--out", os.path.join(d, "a.csv")]
                with contextlib.redirect_stdout(io.StringIO()):
                    B.main()
                with open(os.path.join(d, "a.csv"), encoding="utf-8") as fh:
                    lines = fh.read().strip().splitlines()
                self.assertEqual(lines[0], ",".join(B.FIELDS))
                self.assertEqual(len(lines), 2)
                self.assertIn("transport", lines[1])
        finally:
            sys.argv = argv


if __name__ == "__main__":
    unittest.main()
