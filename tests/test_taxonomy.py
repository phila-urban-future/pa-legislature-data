"""taxonomy/: the area rules and the committed bill_areas.csv.

Run from the repository root: python -m unittest discover -s tests
"""
import csv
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


class Output(unittest.TestCase):
    def test_the_committed_file_is_what_the_records_produce(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "a.csv")
            sys.argv = ["build_areas", "--out", out]
            B.main()
            self.assertEqual(open(out, encoding="utf-8").read(),
                             open(os.path.join(ROOT, "taxonomy", "bill_areas.csv"), encoding="utf-8").read(),
                             "bill_areas.csv is stale: rerun python taxonomy/build_areas.py")

    def test_every_bill_once_in_a_published_area(self):
        rows = list(csv.DictReader(open(os.path.join(ROOT, "taxonomy", "bill_areas.csv"), encoding="utf-8")))
        ids = [r["bill_id"] for r in rows]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue({r["area_id"] for r in rows} <= set(ORDER))
        self.assertTrue(rows)


if __name__ == "__main__":
    unittest.main()
