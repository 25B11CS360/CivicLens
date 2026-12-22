"""SQLite persistence, processed exports and read-side query helpers."""

from __future__ import annotations

import csv
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from .registries import DepartmentRegistry, LocationRegistry


class StoreError(RuntimeError):
    """Storage/query error surfaced as a clean API response."""


SCHEMA = """
CREATE TABLE departments (
    department_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    short_name TEXT,
    sector TEXT,
    aliases_json TEXT,
    dataset_count INTEGER NOT NULL DEFAULT 0,
    record_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE locations (
    location_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT,
    mandal TEXT,
    district TEXT,
    state TEXT,
    country TEXT,
    pincodes_json TEXT,
    latitude REAL,
    longitude REAL,
    bbox_json TEXT,
    aliases_json TEXT,
    notes TEXT,
    dataset_count INTEGER NOT NULL DEFAULT 0,
    record_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE datasets (
    dataset_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT,
    department_id TEXT NOT NULL,
    location_id TEXT NOT NULL,
    sector TEXT,
    source_name TEXT,
    source_url TEXT,
    license TEXT,
    source_format TEXT,
    source_path TEXT,
    update_frequency_days INTEGER,
    source_updated_at TEXT,
    ingested_at TEXT,
    freshness_status TEXT,
    raw_count INTEGER NOT NULL DEFAULT 0,
    clean_count INTEGER NOT NULL DEFAULT 0,
    duplicates_removed INTEGER NOT NULL DEFAULT 0,
    rejected_count INTEGER NOT NULL DEFAULT 0,
    completeness_pct REAL NOT NULL DEFAULT 0,
    field_count INTEGER NOT NULL DEFAULT 0,
    fields_json TEXT,
    quality_json TEXT,
    warnings_json TEXT,
    status TEXT NOT NULL,
    error TEXT,
    notes TEXT,
    id_strategy TEXT,
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE records (
    record_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    source_record_id TEXT NOT NULL,
    department_id TEXT NOT NULL,
    location_id TEXT NOT NULL,
    name TEXT,
    category TEXT,
    address TEXT,
    pincode TEXT,
    latitude REAL,
    longitude REAL,
    status TEXT,
    source_updated_at TEXT,
    start_date TEXT,
    end_date TEXT,
    source_created_at TEXT,
    completeness_pct REAL NOT NULL DEFAULT 0,
    flags_json TEXT NOT NULL DEFAULT '[]',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    geometry_json TEXT,
    generated_id INTEGER NOT NULL DEFAULT 0,
    ingested_at TEXT,
    source_row_number INTEGER
);

CREATE TABLE rejected (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id TEXT NOT NULL,
    row_number INTEGER,
    reasons_json TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    rejected_at TEXT
);

CREATE TABLE runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT,
    finished_at TEXT,
    ingested_at TEXT,
    report_json TEXT NOT NULL
);

CREATE INDEX idx_records_dataset ON records(dataset_id);
CREATE INDEX idx_records_department ON records(department_id);
CREATE INDEX idx_records_location ON records(location_id);
CREATE INDEX idx_records_category ON records(category);
CREATE INDEX idx_rejected_dataset ON rejected(dataset_id);
"""


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _csv_safe(value: Any) -> Any:
    """Neutralise spreadsheet formula prefixes in CSV exports."""
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + value
    return value


# --------------------------------------------------------------------- writing
def write_build(db_path: str | Path, run, departments: DepartmentRegistry, locations: LocationRegistry) -> None:
    """Atomically replace the SQLite database with the latest integration run."""
    target = Path(db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".building")
    if temp.exists():
        temp.unlink()
    dept_counts: dict[str, tuple[int, int]] = {}
    loc_counts: dict[str, tuple[int, int]] = {}
    for result in run.datasets:
        dataset = result.dataset
        if dataset["clean_count"]:
            ds_count, rec_count = dept_counts.get(dataset["department_id"], (0, 0))
            dept_counts[dataset["department_id"]] = (ds_count + 1, rec_count + dataset["clean_count"])
            ds_count, rec_count = loc_counts.get(dataset["location_id"], (0, 0))
            loc_counts[dataset["location_id"]] = (ds_count + 1, rec_count + dataset["clean_count"])

    try:
        conn = sqlite3.connect(str(temp))
        try:
            conn.executescript(SCHEMA)
            for entry in departments.all():
                ds_count, rec_count = dept_counts.get(entry["department_id"], (0, 0))
                conn.execute(
                    "INSERT INTO departments VALUES (?,?,?,?,?,?,?)",
                    (entry["department_id"], entry["name"], entry["short_name"], entry["sector"],
                     _json(entry["aliases"]), ds_count, rec_count),
                )
            for entry in locations.all():
                ds_count, rec_count = loc_counts.get(entry["location_id"], (0, 0))
                conn.execute(
                    "INSERT INTO locations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (entry["location_id"], entry["name"], entry["type"], entry["mandal"], entry["district"],
                     entry["state"], entry["country"], _json(entry["pincodes"]), entry["latitude"],
                     entry["longitude"], _json(entry["bbox"]) if entry["bbox"] is not None else None,
                     _json(entry["aliases"]), entry["notes"], ds_count, rec_count),
                )

            for result in run.datasets:
                d = result.dataset
                conn.execute(
                    "INSERT INTO datasets VALUES (" + ",".join(["?"] * 29) + ")",
                    (
                        d["dataset_id"], d["title"], d["description"], d["department_id"], d["location_id"],
                        d["sector"], d["source_name"], d["source_url"], d["license"], d["source_format"],
                        d["source_path"], d["update_frequency_days"], d["source_updated_at"], d["ingested_at"],
                        d["freshness_status"], d["raw_count"], d["clean_count"], d["duplicates_removed"],
                        d["rejected_count"], d["completeness_pct"], d["field_count"], _json(d["fields"]),
                        _json(d["quality"]), _json(d["warnings"]), d["status"], d["error"], d["notes"],
                        d.get("id_strategy", "auto"), 1 if d.get("enabled", True) else 0,
                    ),
                )
                conn.executemany(
                    """INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    [
                        (
                            r["record_id"], r["dataset_id"], r["source_record_id"], r["department_id"],
                            r["location_id"], r["name"], r["category"], r["address"], r["pincode"],
                            r["latitude"], r["longitude"], r["status"], r["source_updated_at"],
                            r["start_date"], r["end_date"], r.get("source_created_at"), r["completeness_pct"],
                            _json(r["flags"]), _json(r["metrics"]), r["geometry"],
                            1 if r["generated_id"] else 0, r["ingested_at"], r.get("source_row_number"),
                        )
                        for r in result.records
                    ],
                )
                conn.executemany(
                    "INSERT INTO rejected (dataset_id, row_number, reasons_json, raw_json, rejected_at) VALUES (?,?,?,?,?)",
                    [
                        (row["dataset_id"], row["row_number"], _json(row["reasons"]), _json(row["raw"]),
                         row["rejected_at"])
                        for row in result.rejected
                    ],
                )

            report = run.report()
            conn.execute(
                "INSERT INTO runs (run_id, started_at, finished_at, ingested_at, report_json) VALUES (?,?,?,?,?)",
                (run.run_id, run.started_at, run.finished_at, run.ingested_at, _json(report)),
            )
            conn.commit()
        finally:
            conn.close()
        os.replace(temp, target)
    except Exception:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass
        raise


def _public_record(record: dict[str, Any]) -> dict[str, Any]:
    flags = record.get("flags", [])
    if isinstance(flags, str):
        try:
            flags = json.loads(flags)
        except json.JSONDecodeError:
            flags = []
    geometry = record.get("geometry")
    if isinstance(geometry, str):
        try:
            geometry = json.loads(geometry)
        except json.JSONDecodeError:
            geometry = None
    return {
        "record_id": record["record_id"],
        "dataset_id": record["dataset_id"],
        "source_record_id": record["source_record_id"],
        "department_id": record["department_id"],
        "location_id": record["location_id"],
        "name": record.get("name"),
        "category": record.get("category"),
        "address": record.get("address"),
        "pincode": record.get("pincode"),
        "latitude": record.get("latitude"),
        "longitude": record.get("longitude"),
        "status": record.get("status"),
        "source_updated_at": record.get("source_updated_at"),
        "start_date": record.get("start_date"),
        "end_date": record.get("end_date"),
        "source_created_at": record.get("source_created_at"),
        "completeness_pct": record.get("completeness_pct", 0.0),
        "flags": flags if isinstance(flags, list) else [],
        "metrics": record.get("metrics") if isinstance(record.get("metrics"), dict) else {},
        "geometry": geometry,
        "generated_id": bool(record.get("generated_id", 0)),
        "ingested_at": record.get("ingested_at"),
        "source_row_number": record.get("source_row_number"),
    }


def export_build(export_dir: str | Path, run, departments: DepartmentRegistry, locations: LocationRegistry) -> None:
    """Write portable processed outputs: CSV, JSON, GeoJSON, gaps and report."""
    out = Path(export_dir)
    geojson_dir = out / "geojson"
    geojson_dir.mkdir(parents=True, exist_ok=True)
    dept_names = {d["department_id"]: d["name"] for d in departments.all()}
    records = run.records

    (out / "integration_report.json").write_text(
        json.dumps(run.report(), ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )

    # Flat CSV (canonical columns + one column per discovered metric)
    canonical_header = [
        "record_id", "dataset_id", "source_record_id", "department_id", "department_name",
        "location_id", "name", "category", "address", "pincode", "latitude", "longitude",
        "status", "source_updated_at", "start_date", "end_date", "source_created_at",
        "completeness_pct", "flags", "generated_id", "ingested_at",
    ]
    metric_columns: list[str] = []
    seen_metrics: set[str] = set()
    for record in records:
        for key in record["metrics"]:
            if key not in seen_metrics:
                seen_metrics.add(key)
                metric_columns.append(key)
    with (out / "records.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(canonical_header + metric_columns)
        for record in records:
            base = [
                record["record_id"], record["dataset_id"], record["source_record_id"],
                record["department_id"], dept_names.get(record["department_id"], ""), record["location_id"],
                record["name"], record["category"], record["address"], record["pincode"], record["latitude"],
                record["longitude"], record["status"], record["source_updated_at"], record["start_date"],
                record["end_date"], record.get("source_created_at"), record["completeness_pct"],
                ";".join(record["flags"]), record["generated_id"], record["ingested_at"],
            ]
            metric_row = [record["metrics"].get(column) for column in metric_columns]
            writer.writerow([_csv_safe(value) for value in [*base, *metric_row]])

    # JSON (nested metrics and geometry)
    public_records = [_public_record(record) for record in records]
    (out / "records.json").write_text(
        json.dumps({"count": len(public_records), "ingested_at": run.ingested_at, "records": public_records},
                   ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

    # Rejected / quarantined rows for review
    with (out / "rejected_records.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["dataset_id", "row_number", "reasons", "raw_json", "rejected_at"])
        for row in run.rejected:
            writer.writerow([_csv_safe(row["dataset_id"]), row["row_number"], ";".join(row["reasons"]),
                             _json(row["raw"]), row["rejected_at"]])

    # Field completeness audit
    with (out / "field_completeness.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["dataset_id", "field", "required", "recommended", "filled", "total", "pct", "status"])
        for result in run.datasets:
            for field_stat in result.dataset["fields"]:
                writer.writerow([
                    result.dataset["dataset_id"], field_stat["field"], field_stat["required"],
                    field_stat["recommended"], field_stat["filled"], field_stat["total"], field_stat["pct"],
                    field_stat["status"],
                ])

    # Dataset summary CSV
    with (out / "dataset_summary.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["dataset_id", "title", "department_id", "location_id", "status", "source_format",
                         "source_name", "license", "raw_count", "clean_count", "duplicates_removed",
                         "rejected_count", "completeness_pct", "source_updated_at", "freshness_status",
                         "update_frequency_days", "ingested_at", "source_url"])
        for result in run.datasets:
            d = result.dataset
            writer.writerow([_csv_safe(value) for value in [
                d["dataset_id"], d["title"], d["department_id"], d["location_id"], d["status"], d["source_format"],
                d["source_name"], d["license"], d["raw_count"], d["clean_count"], d["duplicates_removed"],
                d["rejected_count"], d["completeness_pct"], d["source_updated_at"], d["freshness_status"],
                d["update_frequency_days"], d["ingested_at"], d["source_url"],
            ]])

    # GeoJSON per dataset (records that carry geometry)
    for result in run.datasets:
        features = []
        for record in result.records:
            geometry = record.get("geometry")
            if not geometry:
                continue
            try:
                geometry_obj = json.loads(geometry) if isinstance(geometry, str) else geometry
            except json.JSONDecodeError:
                continue
            features.append({
                "type": "Feature",
                "id": record["record_id"],
                "geometry": geometry_obj,
                "properties": {
                    "record_id": record["record_id"],
                    "source_record_id": record["source_record_id"],
                    "dataset_id": record["dataset_id"],
                    "department_id": record["department_id"],
                    "location_id": record["location_id"],
                    "name": record["name"],
                    "category": record["category"],
                    "address": record["address"],
                    "pincode": record["pincode"],
                    "latitude": record["latitude"],
                    "longitude": record["longitude"],
                    "status": record["status"],
                    "source_updated_at": record["source_updated_at"],
                    "completeness_pct": record["completeness_pct"],
                    "flags": record["flags"],
                    "metrics": record["metrics"],
                },
            })
        collection = {"type": "FeatureCollection", "name": result.dataset["dataset_id"],
                      "features": features}
        (geojson_dir / f"{result.dataset['dataset_id']}.geojson").write_text(
            json.dumps(collection, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )


# --------------------------------------------------------------------- reading
def _loads(value: Any, default: Any) -> Any:
    if value is None or value == "":
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class CivicLensStore:
    """Read-only query facade over a built CivicLens SQLite database."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        if not self.db_path.exists():
            raise StoreError(
                f"Database not found at {self.db_path}. Run: python -m civiclens build"
            )
        try:
            conn = sqlite3.connect(str(self.db_path), timeout=5)
        except sqlite3.Error as exc:
            raise StoreError(f"Could not open database: {exc}") from exc
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
        return conn

    # -- serialisers
    @staticmethod
    def _dataset(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["fields"] = _loads(data.pop("fields_json", None), [])
        data["quality"] = _loads(data.pop("quality_json", None), {})
        data["warnings"] = _loads(data.pop("warnings_json", None), [])
        data["enabled"] = bool(data.get("enabled", 1))
        return data

    @staticmethod
    def _record(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["flags"] = _loads(data.pop("flags_json", None), [])
        data["metrics"] = _loads(data.pop("metrics_json", None), {})
        data["geometry"] = _loads(data.pop("geometry_json", None), None)
        data["generated_id"] = bool(data.get("generated_id", 0))
        return data

    @staticmethod
    def _department(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["aliases"] = _loads(data.pop("aliases_json", None), [])
        return data

    @staticmethod
    def _location(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["pincodes"] = _loads(data.pop("pincodes_json", None), [])
        data["bbox"] = _loads(data.pop("bbox_json", None), None)
        data["aliases"] = _loads(data.pop("aliases_json", None), [])
        return data

    # -- runs / overview
    def latest_run(self) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM runs ORDER BY started_at DESC, finished_at DESC LIMIT 1").fetchone()
            if row is None:
                return None
            return {"run_id": row["run_id"], "started_at": row["started_at"], "finished_at": row["finished_at"],
                    "ingested_at": row["ingested_at"], "report": _loads(row["report_json"], {})}
        finally:
            conn.close()

    def overview(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            run = conn.execute("SELECT * FROM runs ORDER BY started_at DESC, finished_at DESC LIMIT 1").fetchone()
            if run is None:
                raise StoreError("The database has no completed integration run. Run: python -m civiclens build")
            dataset_rows = conn.execute("SELECT * FROM datasets ORDER BY clean_count DESC, title").fetchall()
            datasets = [self._dataset(row) for row in dataset_rows]
            dept_rows = conn.execute(
                "SELECT * FROM departments WHERE record_count > 0 ORDER BY record_count DESC, name"
            ).fetchall()
            departments = [self._department(row) for row in dept_rows]
            total_records = conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
            rejected = conn.execute("SELECT COUNT(*) FROM rejected").fetchone()[0]
            weighted = conn.execute("SELECT AVG(completeness_pct) FROM records").fetchone()[0] or 0.0
            freshness: dict[str, int] = {}
            for dataset in datasets:
                freshness[dataset["freshness_status"]] = freshness.get(dataset["freshness_status"], 0) + 1
            report = _loads(run["report_json"], {})
            return {
                "run": {"run_id": run["run_id"], "started_at": run["started_at"],
                        "finished_at": run["finished_at"], "ingested_at": run["ingested_at"]},
                "kpis": {
                    "records": total_records,
                    "raw_records": sum(d["raw_count"] for d in datasets),
                    "datasets_total": len(datasets),
                    "datasets_ready": sum(1 for d in datasets if d["status"] == "ready"),
                    "datasets_failed": sum(1 for d in datasets if d["status"] != "ready"),
                    "departments": len(departments),
                    "locations": conn.execute("SELECT COUNT(*) FROM locations WHERE record_count > 0").fetchone()[0],
                    "duplicates_removed": sum(d["duplicates_removed"] for d in datasets),
                    "rejected_records": rejected,
                    "mean_completeness_pct": round(float(weighted), 2),
                    "missing_source_dates": sum(1 for d in datasets if d["source_updated_at"] is None and d["clean_count"] > 0),
                    "outside_expected_bounds": sum(d["quality"].get("outside_bounds", 0) for d in datasets),
                    "fields_tracked": sum(d["field_count"] for d in datasets),
                },
                "freshness": freshness,
                "departments": [
                    {
                        "department_id": d["department_id"], "name": d["name"], "short_name": d["short_name"],
                        "sector": d["sector"], "dataset_count": d["dataset_count"], "record_count": d["record_count"],
                    }
                    for d in departments
                ],
                "datasets": [
                    {
                        "dataset_id": d["dataset_id"], "title": d["title"], "status": d["status"],
                        "department_id": d["department_id"], "location_id": d["location_id"],
                        "clean_count": d["clean_count"], "raw_count": d["raw_count"],
                        "completeness_pct": d["completeness_pct"], "source_updated_at": d["source_updated_at"],
                        "freshness_status": d["freshness_status"], "source_format": d["source_format"],
                        "source_name": d["source_name"], "license": d["license"],
                        "rejected_count": d["rejected_count"], "duplicates_removed": d["duplicates_removed"],
                    }
                    for d in datasets
                ],
                "warnings": report.get("summary", {}).get("warnings", []),
            }
        finally:
            conn.close()

    # -- master data
    def list_departments(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM departments ORDER BY record_count DESC, name").fetchall()
            return {"items": [self._department(row) for row in rows]}
        finally:
            conn.close()

    def department_detail(self, department_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM departments WHERE department_id = ?", (department_id,)).fetchone()
            if row is None:
                return None
            department = self._department(row)
            dataset_rows = conn.execute(
                "SELECT * FROM datasets WHERE department_id = ? ORDER BY clean_count DESC, title", (department_id,)
            ).fetchall()
            datasets = [self._dataset(ds) for ds in dataset_rows]
            location_rows = conn.execute(
                """SELECT r.location_id, l.name AS location_name, COUNT(*) AS record_count,
                          GROUP_CONCAT(DISTINCT r.dataset_id) AS dataset_ids
                   FROM records r LEFT JOIN locations l ON l.location_id = r.location_id
                   WHERE r.department_id = ? GROUP BY r.location_id, l.name
                   ORDER BY record_count DESC""",
                (department_id,),
            ).fetchall()
            locations = [
                {"location_id": loc["location_id"], "location_name": loc["location_name"],
                 "record_count": loc["record_count"],
                 "dataset_ids": (loc["dataset_ids"] or "").split(",") if loc["dataset_ids"] else []}
                for loc in location_rows
            ]
            category_rows = conn.execute(
                """SELECT category, COUNT(*) AS record_count FROM records
                   WHERE department_id = ? GROUP BY category ORDER BY record_count DESC, category LIMIT 15""",
                (department_id,),
            ).fetchall()
            record_count = conn.execute(
                "SELECT COUNT(*) FROM records WHERE department_id = ?", (department_id,)
            ).fetchone()[0]
            completeness = conn.execute(
                "SELECT AVG(completeness_pct) FROM records WHERE department_id = ?", (department_id,)
            ).fetchone()[0] or 0.0
            return {
                "department": department,
                "summary": {
                    "record_count": record_count,
                    "dataset_count": len([d for d in datasets if d["clean_count"] > 0]),
                    "mean_completeness_pct": round(float(completeness), 2),
                },
                "datasets": datasets,
                "locations": locations,
                "categories": [dict(cat) for cat in category_rows],
            }
        finally:
            conn.close()

    def list_locations(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM locations ORDER BY record_count DESC, name").fetchall()
            return {"items": [self._location(row) for row in rows]}
        finally:
            conn.close()

    def location_profile(self, location_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM locations WHERE location_id = ?", (location_id,)).fetchone()
            if row is None:
                return None
            location = self._location(row)
            dataset_rows = conn.execute(
                "SELECT * FROM datasets WHERE location_id = ? ORDER BY clean_count DESC, title", (location_id,)
            ).fetchall()
            datasets = [self._dataset(ds) for ds in dataset_rows]
            dept_rows = conn.execute(
                """SELECT r.department_id, d.name AS department_name, d.short_name, d.sector,
                          COUNT(*) AS record_count, COUNT(DISTINCT r.dataset_id) AS dataset_count,
                          AVG(r.completeness_pct) AS mean_completeness_pct
                   FROM records r LEFT JOIN departments d ON d.department_id = r.department_id
                   WHERE r.location_id = ?
                   GROUP BY r.department_id, d.name, d.short_name, d.sector
                   ORDER BY record_count DESC, d.name""",
                (location_id,),
            ).fetchall()
            departments = [
                {"department_id": item["department_id"], "department_name": item["department_name"],
                 "short_name": item["short_name"], "sector": item["sector"], "record_count": item["record_count"],
                 "dataset_count": item["dataset_count"],
                 "mean_completeness_pct": round(float(item["mean_completeness_pct"] or 0.0), 2)}
                for item in dept_rows
            ]
            category_rows = conn.execute(
                """SELECT department_id, category, COUNT(*) AS record_count FROM records
                   WHERE location_id = ? GROUP BY department_id, category
                   ORDER BY record_count DESC, category LIMIT 20""",
                (location_id,),
            ).fetchall()
            total = conn.execute(
                "SELECT COUNT(*) FROM records WHERE location_id = ?", (location_id,)
            ).fetchone()[0]
            weighted = conn.execute(
                "SELECT AVG(completeness_pct) FROM records WHERE location_id = ?", (location_id,)
            ).fetchone()[0] or 0.0
            return {
                "location": location,
                "summary": {
                    "record_count": total,
                    "dataset_count": len([d for d in datasets if d["clean_count"] > 0]),
                    "department_count": len(departments),
                    "mean_completeness_pct": round(float(weighted), 2),
                },
                "departments": departments,
                "datasets": datasets,
                "categories": [dict(cat) for cat in category_rows],
            }
        finally:
            conn.close()

    # -- datasets / quality
    def list_datasets(self, department_id: str | None = None, location_id: str | None = None) -> dict[str, Any]:
        clauses, params = [], []
        if department_id:
            clauses.append("department_id = ?")
            params.append(department_id)
        if location_id:
            clauses.append("location_id = ?")
            params.append(location_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        conn = self._connect()
        try:
            rows = conn.execute(
                f"SELECT * FROM datasets {where} ORDER BY clean_count DESC, title", params
            ).fetchall()
            return {"items": [self._dataset(row) for row in rows]}
        finally:
            conn.close()

    def get_dataset(self, dataset_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM datasets WHERE dataset_id = ?", (dataset_id,)).fetchone()
            return self._dataset(row) if row is not None else None
        finally:
            conn.close()

    def _rejected_rows(self, conn: sqlite3.Connection, dataset_id: str | None, limit: int, offset: int) -> dict[str, Any]:
        where, params = "", []
        if dataset_id:
            where = "WHERE dataset_id = ?"
            params.append(dataset_id)
        total = conn.execute(f"SELECT COUNT(*) FROM rejected {where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM rejected {where} ORDER BY id LIMIT ? OFFSET ?", [*params, limit, offset]
        ).fetchall()
        items = [
            {"id": row["id"], "dataset_id": row["dataset_id"], "row_number": row["row_number"],
             "reasons": _loads(row["reasons_json"], []), "raw": _loads(row["raw_json"], {}),
             "rejected_at": row["rejected_at"]}
            for row in rows
        ]
        return {"total": total, "items": items}

    def rejected_records(self, dataset_id: str | None = None, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
        conn = self._connect()
        try:
            return self._rejected_rows(conn, dataset_id, limit, offset)
        finally:
            conn.close()

    def quality_report(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            run = conn.execute("SELECT * FROM runs ORDER BY started_at DESC, finished_at DESC LIMIT 1").fetchone()
            if run is None:
                raise StoreError("The database has no completed integration run")
            datasets = [self._dataset(row) for row in conn.execute(
                "SELECT * FROM datasets ORDER BY completeness_pct DESC, title"
            ).fetchall()]
            flat_gaps = []
            complete = partial = sparse = 0
            for dataset in datasets:
                for field_stat in dataset["fields"]:
                    complete += 1 if field_stat["status"] == "complete" else 0
                    partial += 1 if field_stat["status"] == "partial" else 0
                    sparse += 1 if field_stat["status"] == "sparse" else 0
                    if field_stat["pct"] < 80.0:
                        flat_gaps.append({
                            "dataset_id": dataset["dataset_id"], "dataset_title": dataset["title"],
                            "field": field_stat["field"], "pct": field_stat["pct"],
                            "filled": field_stat["filled"], "total": field_stat["total"],
                            "required": field_stat["required"],
                        })
            flat_gaps.sort(key=lambda item: (item["pct"], item["dataset_id"], item["field"]))
            rejected = self._rejected_rows(conn, None, 25, 0)
            alerts = []
            for dataset in datasets:
                if dataset["status"] != "ready":
                    alerts.append({"dataset_id": dataset["dataset_id"], "severity": "high",
                                   "type": "source_failed", "message": dataset["error"] or "Source did not complete"})
                if dataset["source_updated_at"] is None and dataset["clean_count"] > 0:
                    alerts.append({"dataset_id": dataset["dataset_id"], "severity": "warning", "type": "unknown_freshness",
                                   "message": "No source update date was supplied; freshness is unknown."})
                if dataset["duplicates_removed"]:
                    alerts.append({"dataset_id": dataset["dataset_id"], "severity": "info", "type": "duplicates_removed",
                                   "message": f"{dataset['duplicates_removed']} duplicate row(s) removed."})
                if dataset["rejected_count"]:
                    alerts.append({"dataset_id": dataset["dataset_id"], "severity": "warning", "type": "records_quarantined",
                                   "message": f"{dataset['rejected_count']} incomplete/invalid row(s) quarantined for review."})
                quality = dataset["quality"]
                if quality.get("outside_bounds"):
                    alerts.append({"dataset_id": dataset["dataset_id"], "severity": "info", "type": "outside_expected_bounds",
                                   "message": f"{quality['outside_bounds']} record(s) fall outside the registered location bounding box."})
                if quality.get("duplicate_conflicts"):
                    alerts.append({"dataset_id": dataset["dataset_id"], "severity": "warning", "type": "duplicate_conflicts",
                                   "message": f"{quality['duplicate_conflicts']} ID(s) had conflicting duplicate rows; the most complete row was kept."})
            return {
                "run": {"run_id": run["run_id"], "started_at": run["started_at"], "finished_at": run["finished_at"],
                        "ingested_at": run["ingested_at"]},
                "summary": {
                    "datasets": len(datasets),
                    "fields_tracked": complete + partial + sparse,
                    "fields_complete": complete,
                    "fields_partial": partial,
                    "fields_sparse": sparse,
                    "gaps_below_80_pct": len(flat_gaps),
                    "quarantined_records": rejected["total"],
                },
                "datasets": datasets,
                "top_gaps": flat_gaps[:15],
                "alerts": alerts,
                "rejected_sample": rejected["items"],
            }
        finally:
            conn.close()

    # -- records
    def _record_filters(self, filters: dict[str, Any]) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        for key in ("dataset_id", "department_id", "location_id", "category", "pincode"):
            value = filters.get(key)
            if value not in (None, ""):
                clauses.append(f"{key} = ?")
                params.append(str(value))
        query = filters.get("q")
        if query not in (None, ""):
            escaped = f"%{_like_escape(str(query).strip())}%"
            clauses.append(
                "(COALESCE(name, '') LIKE ? ESCAPE '\\' OR COALESCE(category, '') LIKE ? ESCAPE '\\' "
                "OR COALESCE(source_record_id, '') LIKE ? ESCAPE '\\' OR COALESCE(address, '') LIKE ? ESCAPE '\\')"
            )
            params.extend([escaped, escaped, escaped, escaped])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, params

    def list_records(
        self,
        dataset_id: str | None = None,
        department_id: str | None = None,
        location_id: str | None = None,
        category: str | None = None,
        q: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
        where, params = self._record_filters({
            "dataset_id": dataset_id, "department_id": department_id, "location_id": location_id,
            "category": category, "q": q,
        })
        conn = self._connect()
        try:
            total = conn.execute(f"SELECT COUNT(*) FROM records {where}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM records {where} ORDER BY dataset_id, source_record_id LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
            return {"total": total, "limit": limit, "offset": offset,
                    "items": [self._record(row) for row in rows]}
        finally:
            conn.close()

    def export_records(
        self,
        dataset_id: str | None = None,
        department_id: str | None = None,
        location_id: str | None = None,
        category: str | None = None,
        q: str | None = None,
    ) -> list[dict[str, Any]]:
        where, params = self._record_filters({
            "dataset_id": dataset_id, "department_id": department_id, "location_id": location_id,
            "category": category, "q": q,
        })
        conn = self._connect()
        try:
            rows = conn.execute(
                f"SELECT * FROM records {where} ORDER BY dataset_id, source_record_id", params
            ).fetchall()
            return [self._record(row) for row in rows]
        finally:
            conn.close()

    def get_record(self, record_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM records WHERE record_id = ?", (record_id,)).fetchone()
            return self._record(row) if row is not None else None
        finally:
            conn.close()

    def map_data(self, location_id: str | None = None) -> dict[str, Any] | None:
        """Simplified geometry/points for the pilot map, using the registered location bbox."""
        conn = self._connect()
        try:
            if location_id:
                loc_row = conn.execute("SELECT * FROM locations WHERE location_id = ?", (location_id,)).fetchone()
            else:
                loc_row = conn.execute(
                    "SELECT * FROM locations ORDER BY record_count DESC, name LIMIT 1"
                ).fetchone()
            if loc_row is None:
                return None
            location = self._location(loc_row)
            rows = conn.execute(
                """SELECT record_id, dataset_id, department_id, name, category, latitude, longitude,
                          completeness_pct, geometry_json, flags_json
                   FROM records WHERE location_id = ? AND latitude IS NOT NULL AND longitude IS NOT NULL
                   ORDER BY dataset_id, source_record_id""",
                (location["location_id"],),
            ).fetchall()
            bbox = location.get("bbox")
            if not bbox and rows:
                lats = [row["latitude"] for row in rows]
                lons = [row["longitude"] for row in rows]
                bbox = [min(lons), min(lats), max(lons), max(lats)]
            if not bbox:
                bbox = [77.0, 15.0, 78.0, 16.0]
            records = []
            outside = 0
            for row in rows:
                flags = _loads(row["flags_json"], [])
                if "outside_expected_bounds" in flags:
                    outside += 1
                geometry = _loads(row["geometry_json"], None)
                if isinstance(geometry, dict) and geometry.get("type") == "LineString":
                    coords = geometry.get("coordinates") or []
                    if len(coords) > 14:
                        step = (len(coords) - 1) / 13.0
                        coords = [coords[round(i * step)] for i in range(14)]
                    geometry = {"type": "LineString", "coordinates": coords}
                elif isinstance(geometry, dict) and geometry.get("type") != "Point":
                    geometry = None
                records.append({
                    "record_id": row["record_id"], "dataset_id": row["dataset_id"],
                    "department_id": row["department_id"], "name": row["name"], "category": row["category"],
                    "latitude": row["latitude"], "longitude": row["longitude"],
                    "completeness_pct": row["completeness_pct"], "geometry": geometry,
                    "outside_expected_bounds": "outside_expected_bounds" in flags,
                })
            return {
                "location": {key: location[key] for key in ("location_id", "name", "district", "state", "mandal")},
                "bbox": [float(value) for value in bbox],
                "count": len(records),
                "outside_expected_bounds": outside,
                "records": records,
            }
        finally:
            conn.close()

    def ping(self) -> bool:
        conn = self._connect()
        try:
            conn.execute("SELECT 1 FROM runs LIMIT 1").fetchone()
            return True
        finally:
            conn.close()
