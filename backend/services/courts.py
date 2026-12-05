"""Small claims courts by locality, from the Judiciary's open data.

The data (resources/small_claims_courts.json, rebuilt by scripts/update_court_data.py)
maps each locality to its judicial district and lists the small claims courts of
each district. It does not assign a locality to a single court, and a match is not
a determination of jurisdiction: the user chooses among the district's courts.
Names are kept exactly as published; normalisation is used for comparison only.
"""

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

DATA_FILE = Path(__file__).parents[1] / "resources" / "small_claims_courts.json"
MAX_SUGGESTIONS = 5

_QUOTES = str.maketrans({"׳": "'", "’": "'", "`": "'", "״": '"', "“": '"', "”": '"'})
_HYPHEN = re.compile(r"\s*[-–—־]\s*")
_SPACES = re.compile(r"\s+")


def normalize(name: str) -> str:
    """Trim, collapse spaces, and unify quote and hyphen characters (comparison only)."""
    text = _HYPHEN.sub("-", name.translate(_QUOTES))
    return _SPACES.sub(" ", text).strip()


@cache
def _data() -> dict[str, Any]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


@cache
def _localities() -> dict[str, tuple[str, list[str]]]:
    """Normalised name -> (official name, districts)."""
    return {normalize(name): (name, districts) for name, districts in _data()["localities"].items()}


@cache
def _courts() -> dict[str, tuple[dict[str, Any], str]]:
    """Normalised court name -> (court record, district)."""
    return {
        normalize(court["name"]): (court, district)
        for district, courts in _data()["districts"].items()
        for court in courts
    }


def lookup(locality: str) -> dict[str, Any]:
    """The district(s) of a locality and their small claims courts, or suggestions.

    Status "found": one district; "ambiguous": the name appears in several districts
    (all are returned); "not_found": official locality names that contain the query
    or are contained in it, if any. Nothing is guessed.
    """
    key = normalize(locality)
    match = _localities().get(key)
    if match:
        name, districts = match
        return {
            "status": "ambiguous" if len(districts) > 1 else "found",
            "locality": name,
            "districts": [
                {"district": district, "courts": _data()["districts"][district]}
                for district in districts
            ],
        }
    names = [official for norm, (official, _) in _localities().items() if key and key in norm]
    names += [
        official
        for norm, (official, _) in _localities().items()
        if len(norm) >= 3 and norm in key and official not in names
    ]
    return {"status": "not_found", "suggestions": names[:MAX_SUGGESTIONS]}


def locality_districts(locality: str) -> list[str] | None:
    """The districts of an official locality name, or None if it is not in the data."""
    match = _localities().get(normalize(locality))
    return match[1] if match else None


def court_record(name: str) -> tuple[dict[str, Any], str] | None:
    """(court record, district) for an official small claims court name, else None."""
    return _courts().get(normalize(name))
