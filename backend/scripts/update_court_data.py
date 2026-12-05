"""Rebuild data/small_claims_courts.json from the Israeli Judiciary's open data.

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

API = "https://data.gov.il/api/3/action"
LOCALITIES = ("432ee66d-0e62-43f0-b0e6-2ff66e961a02", "03b797b0-8946-4555-b9ca-3c431121a481")
COURTS = ("b71257cf-d117-47b0-a800-06fd6e53f2d8", "5f8cff43-30fb-449b-96b1-280b2aafb2c3")
SMALL_CLAIMS = "בתי המשפט לתביעות קטנות"
RECEPTION_ONLY_MARK = "ללא דיונים"
OUT = Path(__file__).parents[1] / "data" / "small_claims_courts.json"


def _get(action: str, **params: str) -> dict:
    query = "&".join(f"{key}={value}" for key, value in params.items())
    request = urllib.request.Request(
        f"{API}/{action}?{query}", headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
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
        "url": f"https://data.gov.il/dataset/{dataset_id}",
        "resource_id": resource_id,
        "metadata_modified": package["metadata_modified"],
    }


def _records(resource_id: str) -> list[dict]:
    return _get("datastore_search", resource_id=resource_id, limit="5000")["records"]


def main() -> None:
    districts: dict[str, list[dict]] = {}
    for row in _records(COURTS[1]):
        if row["תחום"] == SMALL_CLAIMS:
            name = row["court_name"]
            districts.setdefault(row["מחוז"], []).append(
                {"name": name, "reception_only": RECEPTION_ONLY_MARK in name}
            )

    localities: dict[str, list[str]] = {}
    for row in _records(LOCALITIES[1]):
        names = localities.setdefault(row["city_name"], [])
        if row["מחוז"] not in names:
            names.append(row["מחוז"])

    unknown = {d for ds in localities.values() for d in ds} - districts.keys()
    if unknown:
        raise RuntimeError(f"Districts without courts: {sorted(unknown)}")

    data = {
        "retrieved": dt.date.today().isoformat(),
        "sources": [_source(*LOCALITIES), _source(*COURTS)],
        "districts": districts,
        "localities": dict(sorted(localities.items())),
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    courts = sum(len(c) for c in districts.values())
    print(f"Wrote {OUT.name}: {len(localities)} localities, {courts} courts")


if __name__ == "__main__":
    main()
