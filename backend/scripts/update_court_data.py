"""Rebuild resources/small_claims_courts.json from the Israeli Judiciary's open data.

Run from backend/:  uv run python scripts/update_court_data.py

Sources (data.gov.il, publisher: הרשות השופטת, licence "other (open)"):
- Localities by judicial district for small claims ("small_claim-court-list").
- The courts registry ("court-lost"), filtered to the small claims courts.

The two datasets are joined on the Hebrew district name (their numeric district
codes differ). Names are kept exactly as published; nothing is corrected or
inferred. Only the "reception only" flag is derived, from the official court name.
"""

import datetime as dt
import json
import urllib.request
from pathlib import Path

# ---------- Data source configuration ----------
# data.gov.il (CKAN API). The script is run directly, so its settings live here rather
# than in config.py, which holds the API server's runtime settings.
GOV_DATA_API_URL = "https://data.gov.il/api/3/action"
GOV_DATA_DATASET_URL = "https://data.gov.il/dataset"  # public page of a dataset, by id
LOCALITIES_DATASET_ID = "432ee66d-0e62-43f0-b0e6-2ff66e961a02"
LOCALITIES_RESOURCE_ID = "03b797b0-8946-4555-b9ca-3c431121a481"
COURTS_DATASET_ID = "b71257cf-d117-47b0-a800-06fd6e53f2d8"
COURTS_RESOURCE_ID = "5f8cff43-30fb-449b-96b1-280b2aafb2c3"
REQUEST_TIMEOUT_SECONDS = 60
USER_AGENT = "Mozilla/5.0"
MAX_RECORDS = "5000"  # per resource; both datasets are far smaller
OUTPUT_FILE = Path(__file__).parents[1] / "resources" / "small_claims_courts.json"


def _get(action: str, **params: str) -> dict:
    query = "&".join(f"{key}={value}" for key, value in params.items())
    request = urllib.request.Request(
        f"{GOV_DATA_API_URL}/{action}?{query}", headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        body = json.load(response)
    if not body.get("success"):
        raise RuntimeError(f"{action} failed")
    return body["result"]


def _source(dataset_id: str, resource_id: str) -> dict:
    package = _get("package_show", id=dataset_id)
    return {
        "title": package["title"],
        "publisher": package["organization"]["title"],
        "licence": package["license_title"],
        "url": f"{GOV_DATA_DATASET_URL}/{dataset_id}",
        "resource_id": resource_id,
        "metadata_modified": package["metadata_modified"],
    }


def _records(resource_id: str) -> list[dict]:
    return _get("datastore_search", resource_id=resource_id, limit=MAX_RECORDS)["records"]


# Parsing: the courts registry's values that select and describe the small claims courts.
SMALL_CLAIMS = "בתי המשפט לתביעות קטנות"  # the "תחום" of a small claims court
RECEPTION_ONLY_MARK = "ללא דיונים"  # in the official name of a court without hearings


def main() -> None:
    districts: dict[str, list[dict]] = {}
    for row in _records(COURTS_RESOURCE_ID):
        if row["תחום"] == SMALL_CLAIMS:
            name = row["court_name"]
            districts.setdefault(row["מחוז"], []).append(
                {"name": name, "reception_only": RECEPTION_ONLY_MARK in name}
            )

    localities: dict[str, list[str]] = {}
    for row in _records(LOCALITIES_RESOURCE_ID):
        names = localities.setdefault(row["city_name"], [])
        if row["מחוז"] not in names:
            names.append(row["מחוז"])

    unknown = {d for ds in localities.values() for d in ds} - districts.keys()
    if unknown:
        raise RuntimeError(f"Districts without courts: {sorted(unknown)}")

    data = {
        "retrieved": dt.date.today().isoformat(),
        "sources": [
            _source(LOCALITIES_DATASET_ID, LOCALITIES_RESOURCE_ID),
            _source(COURTS_DATASET_ID, COURTS_RESOURCE_ID),
        ],
        "districts": districts,
        "localities": dict(sorted(localities.items())),
    }
    OUTPUT_FILE.parent.mkdir(exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    courts = sum(len(c) for c in districts.values())
    print(f"Wrote {OUTPUT_FILE.name}: {len(localities)} localities, {courts} courts")


if __name__ == "__main__":
    main()
