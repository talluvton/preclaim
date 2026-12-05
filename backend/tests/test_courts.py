"""The court lookup over the Judiciary's open data (resources/small_claims_courts.json)."""

import json

from services import courts


def test_data_file_is_well_formed() -> None:
    data = json.loads(courts.DATA_FILE.read_text(encoding="utf-8"))
    assert {"retrieved", "sources", "districts", "localities"} <= data.keys()
    assert all(source["url"].startswith("https://data.gov.il/") for source in data["sources"])
    names = [court["name"] for group in data["districts"].values() for court in group]
    assert len(names) >= 25 and all("לתביעות קטנות" in name for name in names)
    referenced = {district for ds in data["localities"].values() for district in ds}
    assert referenced <= data["districts"].keys()  # every locality's district has courts


def test_exact_match_returns_the_district_and_its_courts() -> None:
    result = courts.lookup("באר שבע")
    assert result["status"] == "found"
    [district] = result["districts"]
    assert district["district"] == "דרום"
    assert "בית המשפט לתביעות קטנות - באר שבע" in [c["name"] for c in district["courts"]]


def test_match_after_space_quote_and_hyphen_normalisation() -> None:
    assert courts.lookup("  קריית   גת ")["status"] == "found"
    assert courts.lookup("ג׳לג׳וליה")["locality"] == "ג'לג'וליה"


def test_a_name_in_several_districts_is_ambiguous_and_returns_all() -> None:
    result = courts.lookup("שפיר")
    assert result["status"] == "ambiguous"
    assert {d["district"] for d in result["districts"]} == {"דרום", "צפון"}


def test_unknown_names_return_only_official_suggestions() -> None:
    assert courts.lookup("עיר שאינה קיימת") == {"status": "not_found", "suggestions": []}
    result = courts.lookup("תל אביב-יפו")
    assert result["status"] == "not_found"
    assert "תל אביב" in result["suggestions"]


def test_reception_only_locations_are_flagged() -> None:
    result = courts.lookup("תל אביב")
    flagged = [c["name"] for c in result["districts"][0]["courts"] if c["reception_only"]]
    assert flagged and all("ללא דיונים" in name for name in flagged)


def test_court_record_is_found_by_normalised_name() -> None:
    record = courts.court_record("בית המשפט לתביעות קטנות - עכו")  # double space in the source
    assert record is not None and record[1] == "צפון"
    assert courts.court_record("בית המשפט לתביעות קטנות - עיר בדויה") is None
