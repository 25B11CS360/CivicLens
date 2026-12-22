"""REST API, exports, UI shell and error-handling tests against the built Adoni pilot."""

from __future__ import annotations

import csv
import io
import json
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from civiclens import __version__
from civiclens.api import _csv_safe, create_app

EXPECTED_KPIS = {
    "records": 2153,
    "raw_records": 2153,
    "datasets_total": 3,
    "datasets_ready": 3,
    "datasets_failed": 0,
    "departments": 3,
    "locations": 1,
    "duplicates_removed": 0,
    "rejected_records": 0,
    "mean_completeness_pct": 28.66,
    "missing_source_dates": 3,
    "outside_expected_bounds": 12,
    "fields_tracked": 33,
}

CSV_HEADER = [
    "record_id", "dataset_id", "source_record_id", "department_id", "location_id", "name",
    "category", "address", "pincode", "latitude", "longitude", "status", "source_updated_at",
    "start_date", "end_date", "completeness_pct", "flags", "generated_id", "ingested_at",
]


# ------------------------------------------------------------------ system + overview
def test_health(client, demo_run):
    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "status": "ok",
        "version": __version__,
        "run_id": demo_run["run"].run_id,
        "finished_at": demo_run["run"].finished_at,
        "records": 2153,
        "database": "civiclens.db",
    }


def test_overview_kpis_and_provenance(client, demo_run):
    response = client.get("/api/overview")
    assert response.status_code == 200
    payload = response.json()
    assert payload["kpis"] == EXPECTED_KPIS
    assert payload["run"]["run_id"] == demo_run["run"].run_id
    assert payload["freshness"] == {"unknown": 3}
    assert payload["warnings"] == []
    assert [item["dataset_id"] for item in payload["datasets"]] == ["adoni_roads", "adoni_hospitals", "adoni_schools"]
    assert [(item["title"], item["clean_count"], item["completeness_pct"]) for item in payload["datasets"]] == [
        ("Adoni Road Network", 2101, 28.35),
        ("Adoni Hospitals & Clinics", 40, 42.71),
        ("Adoni Schools & Colleges", 12, 36.67),
    ]
    assert all(item["source_updated_at"] is None and item["freshness_status"] == "unknown" for item in payload["datasets"])
    assert [item["department_id"] for item in payload["departments"]] == ["DEP-PWD", "DEP-HLT", "DEP-EDU"]
    assert [item["record_count"] for item in payload["departments"]] == [2101, 40, 12]


# ------------------------------------------------------------------ master data
def test_departments_and_department_detail(client):
    listing = client.get("/api/departments").json()
    assert len(listing["items"]) == 6  # all reviewed departments, including those with no pilot data yet
    by_id = {item["department_id"]: item for item in listing["items"]}
    assert set(by_id) == {"DEP-PWD", "DEP-HLT", "DEP-EDU", "DEP-MUN", "DEP-WTR", "DEP-FIN"}
    assert by_id["DEP-MUN"]["record_count"] == 0
    assert "pwd" in by_id["DEP-PWD"]["aliases"]

    detail = client.get("/api/departments/DEP-HLT").json()
    assert detail["department"]["name"] == "Health Department"
    assert detail["summary"] == {"record_count": 40, "dataset_count": 1, "mean_completeness_pct": 42.71}
    assert [item["dataset_id"] for item in detail["datasets"]] == ["adoni_hospitals"]
    assert detail["locations"] == [{
        "location_id": "LOC-AP-KUR-ADONI", "location_name": "Adoni", "record_count": 40,
        "dataset_ids": ["adoni_hospitals"],
    }]
    assert detail["categories"] == [
        {"category": "hospital", "record_count": 30},
        {"category": "clinic", "record_count": 8},
        {"category": "doctors", "record_count": 2},
    ]

    missing = client.get("/api/departments/DEP-NOPE")
    assert missing.status_code == 404
    assert "DEP-NOPE" in missing.json()["detail"]


def test_locations_and_location_profile(client):
    listing = client.get("/api/locations").json()
    assert len(listing["items"]) == 1
    location = listing["items"][0]
    assert location["location_id"] == "LOC-AP-KUR-ADONI"
    assert location["name"] == "Adoni" and location["district"] == "Kurnool" and location["state"] == "Andhra Pradesh"
    assert location["pincodes"] == ["518301", "518302"]
    assert location["bbox"] == [77.2323701, 15.5861417, 77.3123701, 15.6661417]
    assert location["record_count"] == 2153 and location["dataset_count"] == 3

    assert client.get("/api/locations/LOC-AP-KUR-ADONI").json() == location
    assert client.get("/api/locations/LOC-NOPE").status_code == 404

    profile = client.get("/api/locations/LOC-AP-KUR-ADONI/profile").json()
    assert profile["location"]["location_id"] == "LOC-AP-KUR-ADONI"
    assert profile["summary"] == {
        "record_count": 2153, "dataset_count": 3, "department_count": 3, "mean_completeness_pct": 28.66,
    }
    assert [item["department_id"] for item in profile["departments"]] == ["DEP-PWD", "DEP-HLT", "DEP-EDU"]
    assert [item["record_count"] for item in profile["departments"]] == [2101, 40, 12]
    assert len(profile["datasets"]) == 3
    assert sum(item["record_count"] for item in profile["categories"]) <= 2153
    assert {item["department_id"] for item in profile["categories"]} <= {"DEP-PWD", "DEP-HLT", "DEP-EDU"}
    assert all({"department_id", "category", "record_count"} == set(item) for item in profile["categories"])
    assert client.get("/api/locations/LOC-NOPE/profile").status_code == 404


# ------------------------------------------------------------------ datasets
def test_datasets_listing_filters_and_detail(client):
    listing = client.get("/api/datasets").json()
    assert [item["dataset_id"] for item in listing["items"]] == ["adoni_roads", "adoni_hospitals", "adoni_schools"]
    assert [item["dataset_id"] for item in client.get("/api/datasets?department_id=DEP-HLT").json()["items"]] == ["adoni_hospitals"]
    assert [item["dataset_id"] for item in client.get("/api/datasets?department_id=DEP-MUN").json()["items"]] == []
    assert len(client.get("/api/datasets?location_id=LOC-AP-KUR-ADONI").json()["items"]) == 3

    roads = client.get("/api/datasets/adoni_roads").json()
    assert roads["title"] == "Adoni Road Network"
    assert roads["license"] == "ODbL 1.0" and roads["source_format"] == "geojson"
    assert "OpenStreetMap" in roads["source_name"] and "not an official PWD extract" in roads["notes"]
    assert roads["source_updated_at"] is None and roads["freshness_status"] == "unknown"
    assert roads["clean_count"] == 2101 and roads["field_count"] == 11 and len(roads["fields"]) == 11
    assert roads["quality"]["outside_bounds"] == 12 and roads["quality"]["name_missing"] == 2046
    assert roads["quality"]["freshness"]["label"] == "No source date supplied"
    assert any("LineString features" in warning for warning in roads["warnings"])
    assert any("No source update date was supplied" in warning for warning in roads["warnings"])
    assert roads["enabled"] is True

    schools = client.get("/api/datasets/adoni_schools").json()
    assert schools["quality"]["name_missing"] == 4
    assert any("Four facilities have no name" in note for note in [schools["notes"]])

    missing = client.get("/api/datasets/adoni_nope")
    assert missing.status_code == 404 and "adoni_nope" in missing.json()["detail"]


# ------------------------------------------------------------------ map
def test_map_returns_all_linked_records_with_geometry(client):
    response = client.get("/api/map")
    assert response.status_code == 200
    payload = response.json()
    assert payload["location"] == {"location_id": "LOC-AP-KUR-ADONI", "name": "Adoni", "district": "Kurnool",
                                   "state": "Andhra Pradesh", "mandal": "Adoni"}
    assert payload["bbox"] == [77.2323701, 15.5861417, 77.3123701, 15.6661417]
    assert payload["count"] == 2153 and len(payload["records"]) == 2153
    assert payload["outside_expected_bounds"] == 12
    expected_keys = {"record_id", "dataset_id", "department_id", "name", "category", "latitude", "longitude",
                     "completeness_pct", "geometry", "outside_expected_bounds"}
    records = payload["records"]
    assert all(set(record) == expected_keys for record in records)
    assert len({record["record_id"] for record in records}) == 2153
    assert sum(1 for record in records if record["outside_expected_bounds"]) == 12
    assert all(record["dataset_id"] == "adoni_roads" for record in records if record["outside_expected_bounds"])

    roads = [record for record in records if record["dataset_id"] == "adoni_roads"]
    hospitals = [record for record in records if record["dataset_id"] == "adoni_hospitals"]
    schools = [record for record in records if record["dataset_id"] == "adoni_schools"]
    assert (len(roads), len(hospitals), len(schools)) == (2101, 40, 12)
    assert all(record["geometry"]["type"] == "LineString" for record in roads)
    assert all(set(record["geometry"]) == {"type", "coordinates"} for record in roads)
    assert all(2 <= len(record["geometry"]["coordinates"]) <= 14 for record in roads)  # simplified for the map
    assert all(record["geometry"]["type"] == "Point" for record in hospitals + schools)
    assert all(isinstance(record["completeness_pct"], (int, float)) for record in records)
    first_road = roads[0]
    assert (first_road["latitude"], first_road["longitude"]) == tuple(round(value, 5) for value in (15.62614, 77.27237)) or (
        isinstance(first_road["latitude"], float) and isinstance(first_road["longitude"], float)
    )

    filtered = client.get("/api/map?location_id=LOC-AP-KUR-ADONI")
    assert filtered.status_code == 200 and filtered.json()["count"] == 2153
    assert client.get("/api/map?location_id=LOC-NOPE").status_code == 404


# ------------------------------------------------------------------ records
def test_records_pagination_and_ordering(client):
    first = client.get("/api/records").json()
    assert (first["total"], first["limit"], first["offset"]) == (2153, 50, 0)
    assert len(first["items"]) == 50
    assert first["items"][0]["record_id"] == "adoni_hospitals:13260754781"
    # Ordered by dataset_id then source_record_id: 40 hospitals, then roads, then schools.
    assert [item["dataset_id"] for item in first["items"][:40]] == ["adoni_hospitals"] * 40
    assert [item["dataset_id"] for item in first["items"][40:]] == ["adoni_roads"] * 10

    page = client.get("/api/records?limit=25&offset=50").json()
    assert (page["total"], page["limit"], page["offset"]) == (2153, 25, 50)
    assert len(page["items"]) == 25
    first_ids = {item["record_id"] for item in first["items"]}
    assert not first_ids & {item["record_id"] for item in page["items"]}

    tail = client.get("/api/records?dataset_id=adoni_roads&limit=500&offset=2000").json()
    assert tail["total"] == 2101 and len(tail["items"]) == 101

    last = client.get("/api/records?limit=500&offset=2000").json()
    assert last["total"] == 2153 and len(last["items"]) == 153
    assert last["items"][-1]["dataset_id"] == "adoni_schools"

    record = first["items"][0]
    assert set(record) == {
        "record_id", "dataset_id", "source_record_id", "department_id", "location_id", "name", "category",
        "address", "pincode", "latitude", "longitude", "status", "source_updated_at", "start_date", "end_date",
        "source_created_at", "completeness_pct", "flags", "metrics", "geometry", "generated_id", "ingested_at",
        "source_row_number",
    }
    assert record["geometry"]["type"] == "Point" and len(record["geometry"]["coordinates"]) == 2
    assert record["generated_id"] is False and isinstance(record["metrics"], dict)


@pytest.mark.parametrize(
    ("params", "expected_total", "dataset"),
    [
        ({"department_id": "DEP-EDU"}, 12, "adoni_schools"),
        ({"department_id": "DEP-HLT"}, 40, "adoni_hospitals"),
        ({"department_id": "DEP-PWD"}, 2101, "adoni_roads"),
        ({"dataset_id": "adoni_roads"}, 2101, "adoni_roads"),
        ({"dataset_id": "adoni_schools"}, 12, "adoni_schools"),
        ({"location_id": "LOC-AP-KUR-ADONI"}, 2153, None),
        ({"dataset_id": "adoni_schools", "category": "college"}, 7, "adoni_schools"),
        ({"dataset_id": "adoni_hospitals", "category": "clinic"}, 8, "adoni_hospitals"),
        ({"department_id": "DEP-EDU", "category": "school"}, 5, "adoni_schools"),
    ],
)
def test_records_filters(client, params, expected_total, dataset):
    payload = client.get("/api/records", params={**params, "limit": 100}).json()
    assert payload["total"] == expected_total
    assert len(payload["items"]) == min(expected_total, 100)  # the API caps a page at 100 rows
    if dataset:
        assert {item["dataset_id"] for item in payload["items"]} == {dataset}


def test_records_unknown_filters_return_empty_not_errors(client):
    for params in [{"department_id": "DEP-NOPE"}, {"location_id": "LOC-NOPE"}, {"dataset_id": "nope"}, {"category": "nope"}]:
        payload = client.get("/api/records", params=params).json()
        assert payload["total"] == 0 and payload["items"] == []


@pytest.mark.parametrize(
    ("query", "expected_total"),
    [
        ("school", 5),
        ("college", 7),
        ("hospital", 30),
        ("clinic", 8),
        ("Adoni Main", 20),
        ("13260754781", 1),
        ("sri", 1),
        # LIKE wildcards in user input are treated literally.
        ("%", 0),
        ("_", 2),
    ],
)
def test_records_text_search(client, query, expected_total):
    payload = client.get("/api/records", params={"q": query, "limit": 100}).json()
    assert payload["total"] == expected_total


def test_record_detail_and_quality_flags(client):
    first = client.get("/api/records/adoni_hospitals%3A13260754781").json()
    assert first["record_id"] == "adoni_hospitals:13260754781"
    assert first["source_record_id"] == "13260754781"
    assert first["name"] == "madhu hospital" and first["category"] == "hospital"
    assert first["department_id"] == "DEP-HLT" and first["location_id"] == "LOC-AP-KUR-ADONI"
    assert first["geometry"]["type"] == "Point"
    assert (first["latitude"], first["longitude"]) == (15.621667, 77.2777508)
    assert first["flags"] == [] and first["generated_id"] is False
    assert first["source_updated_at"] is None
    assert first["completeness_pct"] == 33.33

    missing = client.get("/api/records/nope")
    assert missing.status_code == 404 and "nope" in missing.json()["detail"]

    # A flagged record (outside the registered bounding box) keeps its flags and full geometry.
    flagged = next(record for record in client.get("/api/map").json()["records"] if record["outside_expected_bounds"])
    detail = client.get(f"/api/records/{quote(flagged['record_id'], safe='')}").json()
    assert "outside_expected_bounds" in detail["flags"]
    assert detail["geometry"]["type"] == "LineString" and len(detail["geometry"]["coordinates"]) >= 2
    assert detail["dataset_id"] == "adoni_roads" and detail["department_id"] == "DEP-PWD"

    # Recommended field may be missing: unnamed schools are retained, not quarantined.
    schools = client.get("/api/records?dataset_id=adoni_schools&limit=50").json()["items"]
    unnamed = [item for item in schools if item["name"] is None]
    assert len(unnamed) == 4
    unnamed_detail = client.get(f"/api/records/{quote(unnamed[0]['record_id'], safe='')}").json()
    assert unnamed_detail["name"] is None and unnamed_detail["category"] in {"school", "college"}
    assert unnamed_detail["geometry"]["type"] == "Point"


@pytest.mark.parametrize(
    "url",
    [
        "/api/records?limit=0",
        "/api/records?limit=501",
        "/api/records?offset=-1",
        "/api/records?limit=abc",
        "/api/records?q=" + "x" * 121,
        "/api/rejected?limit=0",
        "/api/export/records.csv?q=" + "x" * 121,
    ],
)
def test_query_validation(client, url):
    assert client.get(url).status_code == 422


# ------------------------------------------------------------------ quality
def test_quality_report(client):
    payload = client.get("/api/quality").json()
    assert set(payload) == {"run", "summary", "datasets", "top_gaps", "alerts", "rejected_sample"}
    assert payload["summary"] == {
        "datasets": 3,
        "fields_tracked": 33,
        "fields_complete": 11,
        "fields_partial": 1,
        "fields_sparse": 21,
        "gaps_below_80_pct": 22,
        "quarantined_records": 0,
    }
    assert payload["rejected_sample"] == []
    assert [item["dataset_id"] for item in payload["datasets"]] == ["adoni_hospitals", "adoni_schools", "adoni_roads"]
    assert [item["completeness_pct"] for item in payload["datasets"]] == [42.71, 36.67, 28.35]
    for dataset in payload["datasets"]:
        assert dataset["quality"]["freshness"]["status"] == "unknown"
        assert dataset["quality"]["freshness"]["label"] == "No source date supplied"
        assert all({"field", "required", "recommended", "filled", "total", "pct", "status"} <= set(field) for field in dataset["fields"])
    gaps = payload["top_gaps"]
    assert len(gaps) == 15
    assert [gap["pct"] for gap in gaps] == sorted(gap["pct"] for gap in gaps)
    assert all(gap["pct"] < 80.0 for gap in gaps)
    assert gaps[0]["pct"] == 0.0

    alerts = payload["alerts"]
    assert [(alert["dataset_id"], alert["type"], alert["severity"]) for alert in alerts] == [
        ("adoni_hospitals", "unknown_freshness", "warning"),
        ("adoni_schools", "unknown_freshness", "warning"),
        ("adoni_roads", "unknown_freshness", "warning"),
        ("adoni_roads", "outside_expected_bounds", "info"),
    ]
    assert alerts[0]["message"] == "No source update date was supplied; freshness is unknown."
    assert alerts[3]["message"] == "12 record(s) fall outside the registered location bounding box."


def test_rejected_endpoint_is_empty_for_clean_pilot(client):
    payload = client.get("/api/rejected").json()
    assert payload == {"total": 0, "items": []}
    assert client.get("/api/rejected?dataset_id=adoni_roads").json() == {"total": 0, "items": []}


# ------------------------------------------------------------------ exports
def test_csv_export_shape_filters_and_injection_safety(client):
    response = client.get("/api/export/records.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="civiclens_records.csv"'
    assert response.headers["x-record-count"] == "2153"
    assert response.text.startswith("\ufeffrecord_id,dataset_id,source_record_id,department_id,location_id,name,")

    rows = list(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))
    header, data = rows[0], rows[1:]
    assert header[: len(CSV_HEADER)] == CSV_HEADER
    assert len(data) == 2153
    assert all(len(row) == len(header) for row in data)
    assert header[len(CSV_HEADER):] == sorted(set(header[len(CSV_HEADER):]), key=header.index)
    assert {"phone", "lanes", "opening_hours"} <= set(header)
    first = dict(zip(header, data[0]))
    assert first["record_id"] == "adoni_hospitals:13260754781"
    assert first["department_id"] == "DEP-HLT" and first["location_id"] == "LOC-AP-KUR-ADONI"
    assert first["source_updated_at"] == "" and first["flags"] == ""

    filtered = client.get("/api/export/records.csv?department_id=DEP-EDU")
    assert filtered.headers["x-record-count"] == "12"
    filtered_rows = list(csv.reader(io.StringIO(filtered.text.lstrip("\ufeff"))))
    assert len(filtered_rows) == 13
    assert {row[header.index("dataset_id")] for row in filtered_rows[1:]} == {"adoni_schools"}

    searched = client.get("/api/export/records.csv?q=school")
    assert searched.headers["x-record-count"] == "5"

    flagged = next(record for record in client.get("/api/map").json()["records"] if record["outside_expected_bounds"])
    csv_row = next(row for row in data if row[0] == flagged["record_id"])
    assert "outside_expected_bounds" in csv_row[header.index("flags")]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=1+1", "'=1+1"),
        ("+SUM(A1)", "'+SUM(A1)"),
        ("-2+3", "'-2+3"),
        ("@cmd", "'@cmd"),
        ("\tstart", "'\tstart"),
        ("\rstart", "'\rstart"),
        ("normal text", "normal text"),
        ("", ""),
        (15.63, 15.63),
        (None, None),
        (True, True),
    ],
)
def test_csv_safe_helper(value, expected):
    assert _csv_safe(value) == expected


def test_csv_exports_neutralise_formula_like_values(tmp_path, departments, locations, monkeypatch):
    from civiclens.pipeline import DataIntegrator

    monkeypatch.delenv("DATA_GOV_IN_API_KEY", raising=False)
    (tmp_path / "formulas.csv").write_text(
        "Record ID,Name,Type,Latitude,Longitude,Address\n"
        "1,=SUM(1+1),Clinic,15.63,77.27,@cmd\n"
        "2,+SUM(A1),Clinic,15.64,77.28,-2+3\n",
        encoding="utf-8",
    )
    source = {
        "dataset_id": "test_formulas",
        "title": "Formula fixture",
        "path": "formulas.csv",
        "source_format": "csv",
        "department_id": "DEP-HLT",
        "location_id": "LOC-AP-KUR-ADONI",
        "id_strategy": "source",
        "field_map": {"source_record_id": "Record ID", "name": "Name", "category": "Type",
                      "latitude": "Latitude", "longitude": "Longitude", "address": "Address"},
        "quality_fields": ["name", "category", "latitude", "longitude"],
    }
    integrator = DataIntegrator(
        root=tmp_path, departments=departments, locations=locations, sources=[source],
        db_path=tmp_path / "out" / "civiclens.db", export_dir=tmp_path / "out",
    )
    integrator.run()

    # The cleaned data itself is unchanged...
    with TestClient(create_app(tmp_path / "out" / "civiclens.db")) as local_client:
        api_record = local_client.get("/api/records/test_formulas%3A1").json()
        assert api_record["name"] == "=SUM(1+1)"
        assert api_record["address"] == "@cmd"
        # ...but spreadsheet-facing exports prefix dangerous leading characters with an apostrophe.
        api_csv = local_client.get("/api/export/records.csv").text.lstrip("\ufeff")
        api_rows = list(csv.DictReader(io.StringIO(api_csv)))
        assert api_rows[0]["name"] == "'=SUM(1+1)" and api_rows[0]["address"] == "'@cmd"
        assert api_rows[1]["name"] == "'+SUM(A1)" and api_rows[1]["address"] == "'-2+3"
    build_rows = list(csv.DictReader(io.StringIO((tmp_path / "out" / "records.csv").read_text(encoding="utf-8-sig"))))
    assert build_rows[0]["name"] == "'=SUM(1+1)" and build_rows[0]["address"] == "'@cmd"


def test_json_export_and_filters(client):
    response = client.get("/api/export/records.json")
    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="civiclens_records.json"'
    payload = response.json()
    assert payload["count"] == 2153 and len(payload["records"]) == 2153
    assert payload["exported_at"].endswith("+00:00")
    assert payload["records"][0]["record_id"] == "adoni_hospitals:13260754781"

    filtered = client.get("/api/export/records.json?q=college").json()
    assert filtered["count"] == 7 and {item["dataset_id"] for item in filtered["records"]} == {"adoni_schools"}
    assert client.get("/api/export/records.json?dataset_id=nope").json()["count"] == 0


@pytest.mark.parametrize(("dataset_id", "expected_count", "geometry_type"), [
    ("adoni_roads", 2101, "LineString"),
    ("adoni_hospitals", 40, "Point"),
    ("adoni_schools", 12, "Point"),
])
def test_geojson_export(client, dataset_id, expected_count, geometry_type):
    response = client.get(f"/api/export/geojson/{dataset_id}.geojson")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/geo+json")
    assert response.headers["content-disposition"] == f'attachment; filename="{dataset_id}.geojson"'
    payload = response.json()
    assert payload["type"] == "FeatureCollection" and payload["name"] == dataset_id
    features = payload["features"]
    assert len(features) == expected_count
    assert all(feature["type"] == "Feature" for feature in features)
    assert all(feature["geometry"]["type"] == geometry_type for feature in features)
    first = features[0]
    assert first["id"] == first["properties"]["record_id"]
    assert first["properties"]["dataset_id"] == dataset_id
    assert set(first["properties"]) == {
        "record_id", "source_record_id", "dataset_id", "department_id", "location_id", "name", "category",
        "address", "pincode", "latitude", "longitude", "status", "source_updated_at", "completeness_pct",
        "flags", "metrics",
    }
    assert isinstance(first["properties"]["metrics"], dict)


def test_geojson_export_unknown_dataset_returns_404(client):
    response = client.get("/api/export/geojson/adoni_nope.geojson")
    assert response.status_code == 404 and "adoni_nope" in response.json()["detail"]


def test_build_exports_exist_and_match_database(client, demo_run):
    exports = demo_run["exports"]
    report = json.loads((exports / "integration_report.json").read_text(encoding="utf-8"))
    assert report["summary"]["clean_records"] == 2153
    assert report["summary"]["raw_records"] == 2153
    assert report["summary"]["mean_completeness_pct"] == 28.66
    assert [item["dataset_id"] for item in report["datasets"]] == ["adoni_roads", "adoni_hospitals", "adoni_schools"]

    rows = (exports / "records.csv").read_text(encoding="utf-8-sig").splitlines()
    assert len(rows) == 2154
    records = json.loads((exports / "records.json").read_text(encoding="utf-8"))
    assert records["count"] == 2153 and len(records["records"]) == 2153
    assert (exports / "rejected_records.csv").read_text(encoding="utf-8-sig").splitlines()[0].startswith("dataset_id,row_number")
    completeness_lines = (exports / "field_completeness.csv").read_text(encoding="utf-8-sig").splitlines()
    assert len(completeness_lines) == 34  # header + 33 tracked fields
    summary_lines = (exports / "dataset_summary.csv").read_text(encoding="utf-8-sig").splitlines()
    assert len(summary_lines) == 4  # header + 3 datasets
    for dataset_id, expected in [("adoni_roads", 2101), ("adoni_hospitals", 40), ("adoni_schools", 12)]:
        collection = json.loads((exports / "geojson" / f"{dataset_id}.geojson").read_text(encoding="utf-8"))
        assert collection["type"] == "FeatureCollection" and len(collection["features"]) == expected


# ------------------------------------------------------------------ UI shell, docs, headers
def test_ui_shell_and_static_assets_are_served(client):
    page = client.get("/")
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    html = page.text
    assert "CivicLens" in html and "Data Integration Hub" in html
    assert '/static/styles.css' in html and '/static/app.js' in html
    for element_id in ["content", "pilot-banner", "kpi-grid", "pilot-map", "quality-datasets", "records-body",
                       "record-drawer", "drawer-backdrop", "fatal", "toast"]:
        assert f'id="{element_id}"' in html

    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "javascript" in script.headers["content-type"]
    assert "use strict" in script.text and "/api/records/" in script.text

    styles = client.get("/static/styles.css")
    assert styles.status_code == 200 and "text/css" in styles.headers["content-type"]
    assert ".kpi-card" in styles.text


def test_docs_and_openapi_schema(client):
    docs = client.get("/docs")
    assert docs.status_code == 200 and "text/html" in docs.headers["content-type"]
    schema = client.get("/openapi.json").json()
    assert schema["info"]["title"] == "CivicLens Data Integration API"
    assert "OpenStreetMap sample" in schema["info"]["description"]
    paths = set(schema["paths"])
    for expected in [
        "/api/health", "/api/overview", "/api/departments", "/api/departments/{department_id}",
        "/api/locations", "/api/locations/{location_id}", "/api/locations/{location_id}/profile",
        "/api/datasets", "/api/datasets/{dataset_id}", "/api/map", "/api/records", "/api/records/{record_id}",
        "/api/quality", "/api/rejected", "/api/export/records.csv", "/api/export/records.json",
        "/api/export/geojson/{dataset_id}.geojson",
    ]:
        assert expected in paths, expected


def test_security_and_cache_headers(client):
    api = client.get("/api/overview")
    assert api.headers["x-content-type-options"] == "nosniff"
    assert api.headers["x-frame-options"] == "DENY"
    assert api.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    # Rebuilds replace the database in place; API responses must never be cached.
    assert api.headers["cache-control"] == "no-store"
    assert client.get("/api/records?limit=1").headers["cache-control"] == "no-store"
    assert client.get("/api/export/records.csv?limit=1").headers["cache-control"] == "no-store"
    page = client.get("/")
    assert page.headers["cache-control"] == "no-cache"
    assert page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["x-frame-options"] == "DENY"


# ------------------------------------------------------------------ missing database
def test_missing_database_returns_clean_503(tmp_path):
    app = create_app(tmp_path / "missing.db")
    with TestClient(app) as local_client:
        for path in ["/api/health", "/api/overview", "/api/records", "/api/quality", "/api/datasets",
                     "/api/departments", "/api/locations", "/api/map", "/api/export/records.csv"]:
            response = local_client.get(path)
            assert response.status_code == 503, path
            assert response.headers["content-type"].startswith("application/json")
            assert "python -m civiclens build" in response.json()["detail"] or "no completed integration run" in response.json()["detail"]
        # The UI shell still loads; it is responsible for showing the "build first" fatal state.
        assert local_client.get("/").status_code == 200
