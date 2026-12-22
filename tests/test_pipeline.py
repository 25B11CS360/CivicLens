"""End-to-end pipeline tests: cleaning, dedupe, quarantine, dates, linking, IDs and outputs."""

from __future__ import annotations

import copy
import json
from datetime import date, datetime, timezone

import pytest
from openpyxl import Workbook

from civiclens.pipeline import DataIntegrator, SourceError
from civiclens.store import CivicLensStore

TODAY = datetime(2024, 3, 20, 9, 0, tzinfo=timezone.utc)
KEY = "DATA-GOV-SECRET-KEY-987"

CSV_HEADER = "Record ID,Name,Type,Address,Pin Code,Latitude,Longitude,Updated On,Start Date,Phone,Notes\n"
CSV_ROWS = [
    "1,Alpha Clinic,Clinic,Main Road,518301,15.63,77.27,07/03/2024,2024-04-01,999,keep",
    "1,Alpha Clinic,Clinic,Main Road,518301,15.63,77.27,07/03/2024,2024-04-01,999,keep",
    "2,Beta Hospital,Hospital,,518301,15.64,77.28,2024-03-08,,,",
    "2,Beta Hospital,Hospital,Station Road,518301,15.64,77.28,08/03/2024,2024-04-05,888,",
    "3,,Clinic,,518301,15.63,77.27,,,,",
    "4,Gamma Clinic,Clinic,,ABCDEF,15.63,77.27,not-a-date,,,",
    "5,Outlier Clinic,Clinic,,518301,15.70,77.95,2024-03-09,,,",
    "6,Bad Coord Clinic,Clinic,,518301,999,77.27,2024-03-09,,,",
    "7,Text Coord Clinic,Clinic,,518301,abc,77.27,2024-03-09,,,",
]

FIELD_MAP = {
    "source_record_id": "Record ID",
    "name": "Name",
    "category": "Type",
    "address": "Address",
    "pincode": "Pin Code",
    "latitude": "Latitude",
    "longitude": "Longitude",
    "source_updated_at": "Updated On",
    "start_date": "Start Date",
}


def write_clinics(tmp_path, rows=None, header=CSV_HEADER):
    path = tmp_path / "clinics.csv"
    path.write_text(header + "\n".join(CSV_ROWS if rows is None else rows) + "\n", encoding="utf-8")
    return path


def clinics_source(**overrides):
    source = {
        "dataset_id": "test_clinics",
        "title": "Test Clinics",
        "path": "clinics.csv",
        "source_format": "csv",
        "department_id": "DEP-HLT",
        "location_id": "LOC-AP-KUR-ADONI",
        "source_name": "Test fixture",
        "license": "CC0 1.0",
        "update_frequency_days": 30,
        "id_strategy": "source",
        "field_map": dict(FIELD_MAP),
        "required": ["source_record_id", "name", "category", "latitude", "longitude"],
        "recommended": ["phone", "address"],
        "quality_fields": ["name", "category", "phone", "address", "pincode", "latitude", "longitude"],
        "exclude_metrics": ["Updated On", "Start Date", "Pin Code", "Latitude", "Longitude"],
        "notes": "Fixture source for tests",
    }
    source.update(overrides)
    return source


def simple_source(**overrides):
    source = {
        "dataset_id": "test_simple",
        "title": "Simple CSV",
        "path": "simple.csv",
        "source_format": "csv",
        "department_id": "DEP-EDU",
        "location_id": "LOC-AP-KUR-ADONI",
        "id_strategy": "source",
        "field_map": {
            "source_record_id": "Record ID",
            "name": "Name",
            "category": "Type",
            "latitude": "Latitude",
            "longitude": "Longitude",
        },
        "quality_fields": ["name", "category", "latitude", "longitude"],
    }
    source.update(overrides)
    return source


def write_simple(tmp_path, text=None):
    (tmp_path / "simple.csv").write_text(
        text if text is not None else "Record ID,Name,Type,Latitude,Longitude\n1,Alpha,Clinic,15.63,77.27\n",
        encoding="utf-8",
    )


def make_integrator(tmp_path, departments, locations, sources, today=TODAY, **kwargs):
    return DataIntegrator(
        root=tmp_path,
        departments=departments,
        locations=locations,
        sources=sources,
        today=today,
        db_path=tmp_path / "out" / "civiclens.db",
        export_dir=tmp_path / "out",
        **kwargs,
    )


# ------------------------------------------------------------------ main cleaning path
def test_cleaning_dedupe_quarantine_dates_and_linking(tmp_path, departments, locations):
    write_clinics(tmp_path)
    integrator = make_integrator(tmp_path, departments, locations, [clinics_source()])
    run = integrator.run(only=["test_clinics"], write=False)

    assert run.ok is True
    assert run.today == date(2024, 3, 20)
    summary = run.summary
    assert summary["datasets_total"] == 1
    assert summary["datasets_ready"] == 1 and summary["datasets_failed"] == 0
    assert summary["raw_records"] == 9
    assert summary["clean_records"] == 4
    assert summary["duplicates_removed"] == 2
    assert summary["rejected_records"] == 3
    assert summary["active_departments"] == 1 and summary["active_locations"] == 1
    # Alpha 7/7, Beta 7/7, Gamma 5/7 (no phone/address), Outlier 5/7 (no phone/address).
    assert [record["completeness_pct"] for record in run.datasets[0].records] == [100.0, 100.0, 71.43, 71.43]
    assert summary["mean_completeness_pct"] == 85.72
    assert summary["datasets_without_source_date"] == 0

    dataset = run.datasets[0].dataset
    assert dataset["status"] == "ready" and dataset["error"] is None
    assert (dataset["raw_count"], dataset["clean_count"]) == (9, 4)
    assert (dataset["duplicates_removed"], dataset["rejected_count"]) == (2, 3)
    assert dataset["completeness_pct"] == 85.72
    assert dataset["field_count"] == 7
    assert dataset["department_id"] == "DEP-HLT" and dataset["location_id"] == "LOC-AP-KUR-ADONI"
    assert dataset["source_format"] == "csv"
    assert dataset["source_updated_at"] == "2024-03-09"  # latest clean source date
    assert dataset["freshness_status"] == "fresh"
    assert dataset["ingested_at"] == "2024-03-20T09:00:00+00:00"

    # Quarantine: missing required name, out-of-range latitude, non-numeric latitude.
    rejected = {(row["row_number"], tuple(row["reasons"])) for row in run.datasets[0].rejected}
    assert rejected == {
        (6, ("missing_required:name",)),
        (9, ("coordinate_out_of_range:latitude",)),
        (10, ("invalid_coordinate:latitude",)),
    }
    first_rejected = run.datasets[0].rejected[0]
    assert first_rejected["dataset_id"] == "test_clinics"
    assert str(first_rejected["raw"]["record_id"]) == "3"
    assert first_rejected["raw"]["type"] == "Clinic"
    assert first_rejected["raw"]["longitude"] == 77.27
    assert first_rejected["rejected_at"] == "2024-03-20T09:00:00+00:00"

    records = {record["source_record_id"]: record for record in run.datasets[0].records}
    assert set(records) == {"1", "2", "4", "5"}

    alpha = records["1"]
    assert alpha["record_id"] == "test_clinics:1"
    assert alpha["name"] == "Alpha Clinic" and alpha["category"] == "clinic"
    assert alpha["address"] == "Main Road" and alpha["pincode"] == "518301"
    assert (alpha["latitude"], alpha["longitude"]) == (15.63, 77.27)
    assert alpha["source_updated_at"] == "2024-03-07"
    assert alpha["start_date"] == "2024-04-01" and alpha["end_date"] is None
    assert alpha["metrics"] == {"phone": "999", "notes": "keep"}
    assert alpha["flags"] == []
    assert alpha["completeness_pct"] == 100.0
    assert alpha["generated_id"] is False
    assert alpha["department_id"] == "DEP-HLT" and alpha["location_id"] == "LOC-AP-KUR-ADONI"
    assert alpha["source_row_number"] == 2
    assert alpha["geometry"] is None

    # Conflicting duplicate: the more complete row wins and is flagged on the dataset.
    beta = records["2"]
    assert beta["address"] == "Station Road"
    assert beta["source_updated_at"] == "2024-03-08"
    assert beta["start_date"] == "2024-04-05"
    assert beta["metrics"] == {"phone": "888"}
    assert beta["completeness_pct"] == 100.0
    assert beta["flags"] == []

    # Invalid non-required values become flags, never silent deletions or guessed dates.
    gamma = records["4"]
    assert gamma["source_updated_at"] is None
    assert gamma["flags"] == ["invalid_pincode", "invalid_date:source_updated_at"]
    assert gamma["pincode"] == "ABCDEF"
    assert gamma["completeness_pct"] == 71.43

    outlier = records["5"]
    assert outlier["flags"] == ["outside_expected_bounds"]
    assert outlier["completeness_pct"] == 71.43  # 5/7 fields; phone and address are absent in the source row

    fields = {item["field"]: item for item in dataset["fields"]}
    assert [item["field"] for item in dataset["fields"]] == [
        "name", "category", "phone", "address", "pincode", "latitude", "longitude",
    ]
    assert fields["phone"] == {
        "field": "phone", "required": False, "recommended": True, "filled": 2, "total": 4,
        "pct": 50.0, "status": "partial",
    }
    assert fields["address"]["filled"] == 2 and fields["address"]["pct"] == 50.0
    assert fields["address"]["status"] == "partial"
    assert fields["pincode"]["pct"] == 100.0 and fields["pincode"]["status"] == "complete"
    assert fields["name"]["required"] is True and fields["name"]["status"] == "complete"
    assert fields["longitude"]["required"] is True and fields["longitude"]["filled"] == 4

    quality = dataset["quality"]
    assert quality["flag_counts"] == {
        "invalid_date:source_updated_at": 1,
        "invalid_pincode": 1,
        "outside_expected_bounds": 1,
    }
    assert quality["outside_bounds"] == 1
    assert quality["invalid_dates"] == 1
    assert quality["duplicate_conflicts"] == 1
    assert quality["generated_ids"] == 0
    assert quality["name_missing"] == 0
    assert quality["quality_field_count"] == 7
    assert quality["freshness"] == {
        "status": "fresh", "age_days": 11, "expected_update_days": 30,
        "label": "11 day(s) old; expected within 30 day(s)",
    }
    assert [gap["field"] for gap in quality["top_gaps"]] == ["address", "phone"]

    assert len(dataset["warnings"]) == 1
    assert "1 record ID(s) had conflicting duplicate rows; kept the most complete row (2)" in dataset["warnings"][0]

    report = run.report()
    assert report["schema_version"] == "1.0"
    assert report["run_id"].startswith("RUN-") and report["today"] == "2024-03-20"
    assert report["summary"]["clean_records"] == 4
    assert len(report["datasets"]) == 1


def test_freshness_overdue_and_unknown(tmp_path, departments, locations):
    write_clinics(tmp_path)
    overdue = make_integrator(tmp_path, departments, locations, [clinics_source()],
                              today=datetime(2024, 6, 1, tzinfo=timezone.utc)).run(write=False)
    dataset = overdue.datasets[0].dataset
    assert dataset["freshness_status"] == "overdue"
    assert dataset["quality"]["freshness"] == {
        "status": "overdue", "age_days": 84, "expected_update_days": 30,
        "label": "84 day(s) old; expected within 30 day(s)",
    }

    # No date column at all: freshness unknown, explicit warning, no guessed date.
    write_simple(tmp_path)
    run = make_integrator(tmp_path, departments, locations, [simple_source()]).run(write=False)
    dataset = run.datasets[0].dataset
    assert dataset["source_updated_at"] is None
    assert dataset["freshness_status"] == "unknown"
    assert dataset["quality"]["freshness"]["label"] == "No source date supplied"
    assert any("No source update date was supplied" in warning for warning in dataset["warnings"])
    assert run.summary["datasets_without_source_date"] == 1

    # Configured source date from the source descriptor is used when present.
    configured = simple_source(dataset_id="test_configured", source_updated_at="2024-03-15")
    run = make_integrator(tmp_path, departments, locations, [configured]).run(write=False)
    dataset = run.datasets[0].dataset
    assert dataset["source_updated_at"] == "2024-03-15"
    assert dataset["freshness_status"] == "unknown"  # no update cycle configured
    assert dataset["quality"]["freshness"]["label"] == "No update cycle configured"

    # An unparseable configured date is ignored with a warning, and per-record dates still apply.
    write_clinics(tmp_path)
    broken = clinics_source(dataset_id="test_broken_date", source_updated_at="sometime last year")
    run = make_integrator(tmp_path, departments, locations, [broken]).run(write=False)
    dataset = run.datasets[0].dataset
    assert dataset["source_updated_at"] == "2024-03-09"
    assert any("could not be parsed and was ignored" in warning for warning in dataset["warnings"])


def test_dayfirst_can_be_disabled_per_source(tmp_path, departments, locations):
    write_clinics(tmp_path)
    month_first = clinics_source(date_dayfirst=False)
    run = make_integrator(tmp_path, departments, locations, [month_first]).run(write=False)
    alpha = next(r for r in run.datasets[0].records if r["source_record_id"] == "1")
    beta = next(r for r in run.datasets[0].records if r["source_record_id"] == "2")
    assert alpha["source_updated_at"] == "2024-07-03"  # 07/03/2024 read as July 3
    assert beta["source_updated_at"] == "2024-08-03"   # 08/03/2024 read as August 3


# ------------------------------------------------------------------ identifiers and hash strategies
def test_generated_ids_are_stable_and_dedupe_exact_rows(tmp_path, departments, locations):
    (tmp_path / "auto.csv").write_text(
        "Name,Type,Latitude,Longitude\nAlpha,Clinic,15.63,77.27\nAlpha,Clinic,15.63,77.27\nBeta,Hospital,15.64,77.28\n",
        encoding="utf-8",
    )
    field_map = {"name": "Name", "category": "Type", "latitude": "Latitude", "longitude": "Longitude"}
    source = simple_source(dataset_id="test_auto", path="auto.csv", id_strategy="auto", field_map=field_map,
                           quality_fields=["name", "category", "latitude", "longitude"])
    first = make_integrator(tmp_path, departments, locations, [source]).run(write=False)
    second = make_integrator(tmp_path, departments, locations, [source]).run(write=False)

    dataset = first.datasets[0].dataset
    assert (dataset["raw_count"], dataset["clean_count"], dataset["duplicates_removed"], dataset["rejected_count"]) == (3, 2, 1, 0)
    assert dataset["status"] == "ready"
    records = first.datasets[0].records
    ids = [record["record_id"] for record in records]
    assert ids == [record["record_id"] for record in second.datasets[0].records]  # deterministic across runs
    assert all(record["generated_id"] is True for record in records)
    assert all(record["source_record_id"].startswith("H-") for record in records)
    assert len(set(ids)) == 2
    assert {record["name"] for record in records} == {"Alpha", "Beta"}
    assert dataset["quality"]["generated_ids"] == 2
    assert dataset["quality"]["duplicate_conflicts"] == 0
    assert any("1 exact duplicate row(s) removed" in warning for warning in dataset["warnings"])

    # Explicit hash strategy ignores source IDs supplied by the file.
    (tmp_path / "simple.csv").write_text(
        "Record ID,Name,Type,Latitude,Longitude\n1,Alpha,Clinic,15.63,77.27\n2,Beta,Clinic,15.64,77.28\n",
        encoding="utf-8",
    )
    hashed = make_integrator(tmp_path, departments, locations, [simple_source(id_strategy="hash")]).run(write=False)
    records = hashed.datasets[0].records
    assert len(records) == 2
    assert all(record["generated_id"] is True and record["record_id"].startswith("test_simple:H-") for record in records)


def test_auto_strategy_mixes_source_and_generated_ids(tmp_path, departments, locations):
    (tmp_path / "simple.csv").write_text(
        "Record ID,Name,Type,Latitude,Longitude\n1,Alpha,Clinic,15.63,77.27\n,Beta,Hospital,15.64,77.28\n",
        encoding="utf-8",
    )
    run = make_integrator(tmp_path, departments, locations, [simple_source(id_strategy="auto")]).run(write=False)
    records = run.datasets[0].records
    assert records[0]["source_record_id"] == "1" and records[0]["generated_id"] is False
    assert records[0]["record_id"] == "test_simple:1"
    assert records[1]["generated_id"] is True and records[1]["source_record_id"].startswith("H-")


def test_source_strategy_without_ids_quarantines_every_row(tmp_path, departments, locations):
    (tmp_path / "simple.csv").write_text(
        "Name,Type,Latitude,Longitude\nAlpha,Clinic,15.63,77.27\nBeta,Hospital,15.64,77.28\n",
        encoding="utf-8",
    )
    field_map = {"name": "Name", "category": "Type", "latitude": "Latitude", "longitude": "Longitude"}
    source = simple_source(id_strategy="source", field_map=field_map)
    run = make_integrator(tmp_path, departments, locations, [source]).run(write=False)

    dataset = run.datasets[0].dataset
    assert dataset["status"] == "empty"
    assert dataset["clean_count"] == 0 and dataset["rejected_count"] == 2
    assert dataset["error"] == "No clean records remained after validation"
    assert dataset["completeness_pct"] == 0.0
    assert any("All rows were quarantined" in warning for warning in dataset["warnings"])
    assert run.summary["datasets_ready"] == 0 and run.summary["clean_records"] == 0
    assert [row["reasons"] for row in run.datasets[0].rejected] == [
        ["missing_required:source_record_id"], ["missing_required:source_record_id"],
    ]


# ------------------------------------------------------------------ GeoJSON geometry
def test_geojson_point_and_line_geometry_is_retained_and_linked(tmp_path, departments, locations):
    places = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"osm_id": 101, "name": "Point Clinic", "amenity": "clinic"},
                "geometry": {"type": "Point", "coordinates": [77.27, 15.63]},
            },
        ],
    }
    lines = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"osm_id": 201, "name": "Test Road", "highway": "residential"},
                "geometry": {"type": "LineString", "coordinates": [[77.26, 15.62], [77.27, 15.63], [77.28, 15.64]]},
            },
            {
                "type": "Feature",
                "properties": {"osm_id": 202, "highway": "service"},
                "geometry": {"type": "LineString", "coordinates": [[77.25, 15.61], [77.29, 15.65]]},
            },
        ],
    }
    (tmp_path / "places.geojson").write_text(json.dumps(places), encoding="utf-8")
    (tmp_path / "lines.geojson").write_text(json.dumps(lines), encoding="utf-8")

    places_source = {
        "dataset_id": "test_places",
        "title": "Test Places",
        "path": "places.geojson",
        "source_format": "geojson",
        "department_id": "DEP-HLT",
        "location_id": "LOC-AP-KUR-ADONI",
        "id_strategy": "source",
        "field_map": {"source_record_id": "osm_id", "name": "name", "category": "amenity",
                      "latitude": "latitude", "longitude": "longitude"},
        "required": ["source_record_id", "category", "latitude", "longitude"],
        "recommended": ["name"],
        "quality_fields": ["name", "category", "latitude", "longitude"],
    }
    lines_source = {
        "dataset_id": "test_lines",
        "title": "Test Lines",
        "path": "lines.geojson",
        "source_format": "geojson",
        "department_id": "DEP-PWD",
        "location_id": "LOC-AP-KUR-ADONI",
        "id_strategy": "source",
        "field_map": {"source_record_id": "osm_id", "name": "name", "category": "highway",
                      "latitude": "mid_lat", "longitude": "mid_lon"},
        "required": ["source_record_id", "category", "latitude", "longitude"],
        "recommended": ["name"],
        "quality_fields": ["name", "category", "latitude", "longitude"],
    }
    run = make_integrator(tmp_path, departments, locations, [places_source, lines_source]).run(write=False)

    assert run.summary["datasets_ready"] == 2
    assert run.summary["active_departments"] == 2 and run.summary["active_locations"] == 1
    assert run.summary["clean_records"] == 3

    place_ds, line_ds = (result.dataset for result in run.datasets)
    assert place_ds["source_format"] == "geojson" and line_ds["source_format"] == "geojson"

    place = run.datasets[0].records[0]
    assert place["record_id"] == "test_places:101"
    assert (place["latitude"], place["longitude"]) == (15.63, 77.27)
    assert place["category"] == "clinic" and place["name"] == "Point Clinic"
    assert place["flags"] == [] and place["completeness_pct"] == 100.0
    geometry = json.loads(place["geometry"])
    assert geometry == {"type": "Point", "coordinates": [77.27, 15.63]}

    road = run.datasets[1].records[0]
    assert road["record_id"] == "test_lines:201"
    assert (road["latitude"], road["longitude"]) == (15.63, 77.27)  # mid-point
    assert road["category"] == "residential" and road["name"] == "Test Road"
    road_geometry = json.loads(road["geometry"])
    assert road_geometry["type"] == "LineString" and len(road_geometry["coordinates"]) == 3

    unnamed = run.datasets[1].records[1]
    assert unnamed["name"] is None and unnamed["category"] == "service"
    assert json.loads(unnamed["geometry"])["type"] == "LineString"
    assert line_ds["quality"]["name_missing"] == 1
    assert any("LineString features: mid-point coordinates" in warning for warning in line_ds["warnings"])
    assert not any("LineString features" in warning for warning in place_ds["warnings"])


# ------------------------------------------------------------------ Excel + write/export roundtrip
def test_excel_source_roundtrip_writes_database_and_exports(tmp_path, departments, locations):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Wards"
    sheet.append(["ID", "Facility Name", "Facility Type", "Latitude", "Longitude", "Last Updated"])
    sheet.append([1, "Ward Office", "office", 15.63, 77.27, date(2024, 1, 15)])
    sheet.append([2, "Park", "park", 15.62, 77.26, datetime(2024, 2, 20, 10, 30)])
    workbook.save(tmp_path / "wards.xlsx")

    source = {
        "dataset_id": "test_wards",
        "title": "Test Wards",
        "path": "wards.xlsx",
        "source_format": "xlsx",
        "department_id": "DEP-MUN",
        "location_id": "LOC-AP-KUR-ADONI",
        "update_frequency_days": 365,
        "id_strategy": "source",
        "field_map": {
            "source_record_id": "ID", "name": "Facility Name", "category": "Facility Type",
            "latitude": "Latitude", "longitude": "Longitude", "source_updated_at": "Last Updated",
        },
        "required": ["source_record_id", "name", "category", "latitude", "longitude"],
        "quality_fields": ["name", "category", "source_updated_at", "latitude", "longitude"],
    }
    run = make_integrator(tmp_path, departments, locations, [source]).run()
    dataset = run.datasets[0].dataset
    assert dataset["status"] == "ready" and dataset["source_format"] == "xlsx"
    assert dataset["clean_count"] == 2
    assert dataset["source_updated_at"] == "2024-02-20"
    assert dataset["freshness_status"] == "fresh"
    records = run.datasets[0].records
    assert [record["source_updated_at"] for record in records] == ["2024-01-15", "2024-02-20"]
    assert [record["source_row_number"] for record in records] == [2, 3]
    assert records[1]["metrics"] == {}

    out = tmp_path / "out"
    db_path = out / "civiclens.db"
    assert db_path.exists() and not (out / "civiclens.db.building").exists()
    for name in ["records.csv", "records.json", "rejected_records.csv", "field_completeness.csv",
                 "dataset_summary.csv", "integration_report.json"]:
        assert (out / name).exists(), name
    assert len((out / "records.csv").read_text(encoding="utf-8-sig").splitlines()) == 3
    assert json.loads((out / "integration_report.json").read_text(encoding="utf-8"))["summary"]["clean_records"] == 2

    store = CivicLensStore(db_path)
    assert store.overview()["kpis"]["records"] == 2
    assert store.overview()["kpis"]["datasets_ready"] == 1
    assert store.list_records()["total"] == 2
    assert store.list_records(q="Park")["total"] == 1
    park = store.get_record("test_wards:2")
    assert park["name"] == "Park" and park["department_id"] == "DEP-MUN"
    assert park["source_updated_at"] == "2024-02-20"
    assert store.get_record("test_wards:999") is None


# ------------------------------------------------------------------ resilience and configuration
def test_one_failing_source_does_not_hide_healthy_sources(tmp_path, departments, locations):
    write_clinics(tmp_path)
    good = clinics_source()
    missing = simple_source(dataset_id="test_missing", path="does_not_exist.csv")
    (tmp_path / "simple.csv").write_text(
        "Record ID,Name,Type,Latitude,Longitude\n1,Alpha,Clinic,15.63,77.27\n", encoding="utf-8")
    disabled = simple_source(dataset_id="test_disabled", title="Disabled", enabled=False)

    run = make_integrator(tmp_path, departments, locations, [good, missing, disabled]).run(write=False)
    assert run.ok is False
    assert run.summary["datasets_total"] == 2
    assert run.summary["datasets_ready"] == 1 and run.summary["datasets_failed"] == 1
    assert run.summary["clean_records"] == 4
    assert run.datasets[0].ok is True and run.datasets[1].ok is False
    failed = run.datasets[1].dataset
    assert failed["status"] == "failed"
    assert "Source file not found" in failed["error"]
    assert failed["warnings"] == [f"Source failed: {failed['error']}"]
    assert failed["fields"] == []
    assert any("test_missing: Source failed" in warning for warning in run.summary["warnings"])
    assert "test_disabled" not in [item.dataset["dataset_id"] for item in run.datasets]

    only_good = make_integrator(tmp_path, departments, locations, [good, missing, disabled]).run(only=["test_clinics"], write=False)
    assert [item.dataset["dataset_id"] for item in only_good.datasets] == ["test_clinics"]
    assert only_good.summary["datasets_failed"] == 0 and only_good.summary["clean_records"] == 4

    with_only_disabled = make_integrator(tmp_path, departments, locations, [good, disabled])
    with pytest.raises(SourceError, match="No enabled sources selected"):
        with_only_disabled.run(only=["test_disabled"], write=False)
    included = with_only_disabled.run(only=["test_disabled"], include_disabled=True, write=False)
    assert included.datasets[0].dataset["dataset_id"] == "test_disabled"
    assert included.datasets[0].dataset["enabled"] is False and included.datasets[0].ok is True
    both = with_only_disabled.run(include_disabled=True, write=False)
    assert [item.dataset["dataset_id"] for item in both.datasets] == ["test_clinics", "test_disabled"]

    with pytest.raises(SourceError, match="Unknown source"):
        make_integrator(tmp_path, departments, locations, [good]).run(only=["missing_id"], write=False)


def test_invalid_source_configuration_becomes_a_failed_source(tmp_path, departments, locations):
    write_simple(tmp_path)
    cases = {
        "test_bad_department": (simple_source(dataset_id="test_bad_department", department_id="DEP-NOPE"), "Unknown department_id 'DEP-NOPE'"),
        "test_bad_location": (simple_source(dataset_id="test_bad_location", location_id="LOC-NOPE"), "Unknown location_id 'LOC-NOPE'"),
        "Bad-ID": (simple_source(dataset_id="Bad-ID"), "dataset_id must be"),
        "test_bad_freq": (simple_source(dataset_id="test_bad_freq", update_frequency_days=0), "positive integer"),
        "test_bad_strategy": (simple_source(dataset_id="test_bad_strategy", id_strategy="magic"), "id_strategy must be"),
        "test_no_input": (simple_source(dataset_id="test_no_input", path=None), "Source needs one of"),
        "test_bad_format": (simple_source(dataset_id="test_bad_format", field_map=None, source_format="xls"), "Legacy .xls"),
    }
    for source, expected in cases.values():
        run = make_integrator(tmp_path, departments, locations, [source]).run(write=False)
        dataset = run.datasets[0].dataset
        assert dataset["status"] == "failed", dataset["dataset_id"]
        assert expected in dataset["error"], (dataset["dataset_id"], dataset["error"])
        assert run.summary["datasets_ready"] == 0 and run.summary["datasets_failed"] == 1
        assert run.summary["clean_records"] == 0

    with pytest.raises(SourceError, match="Duplicate dataset_id"):
        make_integrator(tmp_path, departments, locations, [simple_source(), simple_source()]).run(write=False)

    # Empty / header-only sources fail clearly rather than producing an empty ready dataset.
    (tmp_path / "simple.csv").write_text("Record ID,Name,Type,Latitude,Longitude\n", encoding="utf-8")
    run = make_integrator(tmp_path, departments, locations, [simple_source()]).run(write=False)
    assert run.datasets[0].dataset["status"] == "failed"
    assert "Source contains no data rows" in run.datasets[0].dataset["error"]

    # Empty quality_fields is a configuration error, not a silent 0% completeness.
    write_simple(tmp_path)
    run = make_integrator(tmp_path, departments, locations, [simple_source(quality_fields=[])]).run(write=False)
    assert run.datasets[0].dataset["status"] == "failed"
    assert "quality_fields" in run.datasets[0].dataset["error"]


def test_from_config_errors(project_root, tmp_path):
    with pytest.raises(SourceError, match="Sources file not found"):
        DataIntegrator.from_config(root=project_root, sources_path="config/nope.json")
    bad = tmp_path / "sources.json"
    bad.write_text(json.dumps({"sources": "not-a-list"}), encoding="utf-8")
    with pytest.raises(SourceError, match="'sources' list"):
        DataIntegrator.from_config(root=project_root, sources_path=bad)


# ------------------------------------------------------------------ data.gov.in wiring
class FakeApiResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = {}

    def json(self):
        return self._payload


class FakeApiSession:
    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict] = []

    def get(self, url, params=None, timeout=None, headers=None):
        self.calls.append({"url": url, "params": dict(params or {})})
        return self.handler(dict(params or {}), len(self.calls))


def _api_source(**overrides):
    source = {
        "dataset_id": "test_api",
        "title": "Test Water Points",
        "connector": "data_gov_in",
        "resource_id": "res-123",
        "department_id": "DEP-WTR",
        "location_id": "LOC-AP-KUR-ADONI",
        "page_size": 2,
        "cache_snapshot": True,
        "id_strategy": "source",
        "field_map": {"source_record_id": "id", "name": "name", "category": "type",
                      "latitude": "lat", "longitude": "lon", "source_updated_at": "updated"},
        "required": ["source_record_id", "name", "category", "latitude", "longitude"],
        "quality_fields": ["name", "category", "source_updated_at", "latitude", "longitude"],
        "update_frequency_days": 30,
    }
    source.update(overrides)
    return source


def _api_pages():
    pages = {
        "0": {"total": "3", "records": [
            {"id": "a1", "name": "Tap 1", "type": "water_tap", "lat": "15.63", "lon": "77.27", "updated": "2024-03-10"},
            {"id": "a2", "name": "Tap 2", "type": "water_tap", "lat": "15.62", "lon": "77.26", "updated": "2024-03-11"},
        ]},
        "2": {"total": "3", "records": [
            {"id": "a3", "name": "Tap 3", "type": "water_tap", "lat": "15.64", "lon": "77.28", "updated": "2024-03-12"},
        ]},
    }
    return lambda params, attempt: FakeApiResponse(200, pages[str(params["offset"])])


def test_data_gov_in_source_is_collected_cleaned_and_never_leaks_key(tmp_path, departments, locations):
    live = FakeApiSession(_api_pages())
    integrator = make_integrator(tmp_path, departments, locations, [_api_source()],
                                 api_sessions={"test_api": live}, api_key=KEY)
    run = integrator.run(only=["test_api"], write=False)

    dataset = run.datasets[0].dataset
    assert dataset["status"] == "ready" and dataset["error"] is None
    assert dataset["source_format"] == "data.gov.in API"
    assert dataset["clean_count"] == 3 and dataset["raw_count"] == 3
    assert dataset["source_updated_at"] == "2024-03-12" and dataset["freshness_status"] == "fresh"
    records = run.datasets[0].records
    assert [record["record_id"] for record in records] == ["test_api:a1", "test_api:a2", "test_api:a3"]
    assert (records[0]["latitude"], records[0]["longitude"]) == (15.63, 77.27)
    assert records[0]["name"] == "Tap 1" and records[0]["category"] == "water_tap"
    assert [call["params"]["offset"] for call in live.calls] == [0, 2]
    assert all(call["params"]["api-key"] == KEY for call in live.calls)
    assert all(KEY not in call["url"] for call in live.calls)

    snapshot = tmp_path / "data" / "raw" / "_cache" / "api" / "datagov_res-123.json"
    assert snapshot.exists()
    assert KEY not in snapshot.read_text(encoding="utf-8")
    assert KEY not in json.dumps(run.report())

    # Live failure falls back to the complete cached snapshot and records a warning.
    failing = FakeApiSession(lambda params, attempt: FakeApiResponse(503))
    fallback = make_integrator(tmp_path, departments, locations, [_api_source()],
                               api_sessions={"test_api": failing}, api_key=KEY).run(write=False)
    dataset = fallback.datasets[0].dataset
    assert dataset["status"] == "ready" and dataset["clean_count"] == 3
    assert dataset["source_format"] == "data.gov.in API"
    assert any("cached snapshot" in warning for warning in dataset["warnings"])
    assert KEY not in json.dumps(dataset)
    assert len(failing.calls) == 3


def test_data_gov_in_failures_are_sanitised_in_the_dataset_record(tmp_path, departments, locations, monkeypatch):
    failing = FakeApiSession(lambda params, attempt: FakeApiResponse(503))
    run = make_integrator(tmp_path, departments, locations, [_api_source(cache_snapshot=False)],
                          api_sessions={"test_api": failing}, api_key=KEY).run(write=False)
    dataset = run.datasets[0].dataset
    assert dataset["status"] == "failed"
    assert "HTTP 503 after 3 attempt(s)" in dataset["error"]
    assert KEY not in dataset["error"] and "api-key" not in dataset["error"]
    assert KEY not in json.dumps(run.report())

    # Missing key: clear message naming the environment variable, never a request.
    monkeypatch.delenv("DATA_GOV_IN_API_KEY", raising=False)
    never_called = FakeApiSession(lambda params, attempt: FakeApiResponse(200, {"records": []}))
    run = make_integrator(tmp_path, departments, locations, [_api_source(cache_snapshot=False)],
                          api_sessions={"test_api": never_called}).run(write=False)
    dataset = run.datasets[0].dataset
    assert dataset["status"] == "failed"
    assert "Missing data.gov.in API key. Set DATA_GOV_IN_API_KEY" in dataset["error"]
    assert never_called.calls == []


# ------------------------------------------------------------------ supplied pilot data
def test_supplied_adoni_pilot_build(demo_run, project_root):
    run = demo_run["run"]
    assert run.ok is True
    summary = run.summary
    assert summary["datasets_total"] == 3 and summary["datasets_ready"] == 3 and summary["datasets_failed"] == 0
    assert summary["raw_records"] == 2153 and summary["clean_records"] == 2153
    assert summary["duplicates_removed"] == 0 and summary["rejected_records"] == 0
    assert summary["active_departments"] == 3 and summary["active_locations"] == 1
    assert summary["mean_completeness_pct"] == 28.66
    assert summary["datasets_without_source_date"] == 3
    assert summary["warnings"] == []

    datasets = {result.dataset["dataset_id"]: result.dataset for result in run.datasets}
    assert list(datasets) == ["adoni_roads", "adoni_hospitals", "adoni_schools"]
    assert {key: (item["raw_count"], item["clean_count"], item["completeness_pct"]) for key, item in datasets.items()} == {
        "adoni_roads": (2101, 2101, 28.35),
        "adoni_hospitals": (40, 40, 42.71),
        "adoni_schools": (12, 12, 36.67),
    }
    assert {key: (item["department_id"], item["location_id"]) for key, item in datasets.items()} == {
        "adoni_roads": ("DEP-PWD", "LOC-AP-KUR-ADONI"),
        "adoni_hospitals": ("DEP-HLT", "LOC-AP-KUR-ADONI"),
        "adoni_schools": ("DEP-EDU", "LOC-AP-KUR-ADONI"),
    }
    for dataset in datasets.values():
        assert dataset["status"] == "ready"
        assert dataset["source_updated_at"] is None and dataset["freshness_status"] == "unknown"
        assert dataset["source_format"] == "geojson" and dataset["license"] == "ODbL 1.0"
        assert "OpenStreetMap" in dataset["source_name"]
    assert datasets["adoni_roads"]["quality"]["outside_bounds"] == 12
    assert datasets["adoni_roads"]["quality"]["flag_counts"] == {"outside_expected_bounds": 12}
    assert datasets["adoni_hospitals"]["quality"]["outside_bounds"] == 0
    assert datasets["adoni_schools"]["quality"]["outside_bounds"] == 0
    assert datasets["adoni_schools"]["quality"]["name_missing"] == 4
    assert datasets["adoni_hospitals"]["quality"]["name_missing"] == 0
    tracked_fields = sum(item["field_count"] for item in datasets.values())
    assert tracked_fields == 33
    exported_report = json.loads((demo_run["exports"] / "integration_report.json").read_text(encoding="utf-8"))
    assert sum(item["field_count"] for item in exported_report["datasets"]) == tracked_fields

    # Every clean record carries reviewed IDs; geometry is retained for every feature.
    assert len(run.records) == 2153
    assert all(record["location_id"] == "LOC-AP-KUR-ADONI" for record in run.records)
    assert all(record["record_id"] == f"{record['dataset_id']}:{record['source_record_id']}" for record in run.records)
    assert all(record["geometry"] is not None for record in run.records)
    assert sum(1 for record in run.records if "outside_expected_bounds" in record["flags"]) == 12
    assert len({record["record_id"] for record in run.records}) == 2153

    exports = demo_run["exports"]
    for name in ["records.csv", "records.json", "rejected_records.csv", "field_completeness.csv",
                 "dataset_summary.csv", "integration_report.json"]:
        assert (exports / name).exists(), name
    for dataset_id in datasets:
        assert (exports / "geojson" / f"{dataset_id}.geojson").exists()

    store = CivicLensStore(demo_run["db"])
    overview = store.overview()
    assert overview["kpis"]["records"] == 2153 and overview["kpis"]["fields_tracked"] == 33
    assert overview["kpis"]["raw_records"] == 2153
    assert len(overview["datasets"]) == 3 and len(overview["departments"]) == 3
    assert project_root.joinpath("data", "raw", "adoni_datasets", "metadata.json").exists()
