"""A memo sponsor row must resolve to the member whose name it carries (palegis once shifted bio links by one row)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "harvester"))
import memos

INDEX = {
    "khan": {"lasts": {"khan"}, "seats": {("house", "194")}},
    "solomon": {"lasts": {"solomon"}, "seats": {("house", "202")}},
}
BY_BIO = {"1983": "khan", "1761": "solomon"}


def test_wrong_bio_link_is_ignored_and_name_wins():
    row = {"palegis_name": "Tarik Khan", "palegis_bio_id": "1761", "district": "194"}  # Solomon's link on Khan's row
    assert memos.resolve_sponsor(row, "house", BY_BIO, INDEX) == "khan"


def test_matching_bio_link_is_trusted():
    row = {"palegis_name": "Jared Solomon", "palegis_bio_id": "1761", "district": "202"}
    assert memos.resolve_sponsor(row, "house", BY_BIO, INDEX) == "solomon"


def test_unknown_member_is_unresolved_not_misassigned():
    row = {"palegis_name": "New Member", "palegis_bio_id": "1761", "district": "100"}
    assert memos.resolve_sponsor(row, "house", BY_BIO, INDEX) is None
