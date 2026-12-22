"""Unified collection, cleaning, standardisation and integration pipeline."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from .connectors import ConnectorError, DataGovInConnector
from .loaders import (
    DataLoadError,
    LoadedData,
    fetch_url_bytes,
    load_file,
    parse_bytes,
)
from .normalize import (
    CANONICAL_FIELDS,
    DATE_FIELDS,
    clean_column_name,
    clean_columns,
    clean_identifier,
    clean_text,
    find_column,
    is_missing,
    is_valid_latitude,
    is_valid_longitude,
    normalize_pincode,
    parse_date_series,
    parse_flexible_date,
    slugify_category,
    to_number,
)
from .registries import DepartmentRegistry, LocationRegistry, RegistryError

ALL_CANONICAL = [*CANONICAL_FIELDS, "source_created_at"]
DATASET_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,79}$")
SECTION_FIELDS = {"department_id", "location_id"}


class SourceError(ValueError):
    """Invalid source configuration."""


@dataclass
class SourceResult:
    dataset: dict[str, Any]
    records: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.dataset.get("status") == "ready"


@dataclass
class IntegrationRun:
    run_id: str
    started_at: str
    finished_at: str
    ingested_at: str
    today: date
    root: str
    db_path: str
    export_dir: str
    datasets: list[SourceResult]
    summary: dict[str, Any]

    @property
    def ok(self) -> bool:
        return all(result.ok for result in self.datasets)

    @property
    def records(self) -> list[dict[str, Any]]:
        return [record for result in self.datasets for record in result.records]

    @property
    def rejected(self) -> list[dict[str, Any]]:
        return [row for result in self.datasets for row in result.rejected]

    def report(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "run_id": self.run_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "ingested_at": self.ingested_at,
            "today": self.today.isoformat(),
            "summary": self.summary,
            "datasets": [result.dataset for result in self.datasets],
        }


def _dedupe_list(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    if value is None:
        return None
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return _json_safe(item())
        except (ValueError, TypeError):
            pass
    return str(value)


def _field_value(record: dict[str, Any], field_name: str) -> Any:
    if field_name in SECTION_FIELDS:
        return record.get(field_name)
    if field_name in ALL_CANONICAL:
        return record.get(field_name)
    return record.get("metrics", {}).get(field_name)


def _field_filled(record: dict[str, Any], field_name: str) -> bool:
    value = _field_value(record, field_name)
    if isinstance(value, str):
        return value.strip() != ""
    return value is not None


def _content_signature(record: dict[str, Any]) -> str:
    payload = {key: record.get(key) for key in ALL_CANONICAL}
    payload["metrics"] = record.get("metrics", {})
    payload["geometry"] = record.get("geometry_json")
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)


class DataIntegrator:
    """Imports configured sources, cleans/standardises records and links them by IDs."""

    def __init__(
        self,
        root: str | Path,
        departments: DepartmentRegistry,
        locations: LocationRegistry,
        sources: list[dict[str, Any]],
        today: datetime | None = None,
        db_path: str | Path | None = None,
        export_dir: str | Path | None = None,
        http_session=None,
        api_sessions: dict[str, Any] | None = None,
        api_key: str | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self.departments = departments
        self.locations = locations
        self.sources = [dict(source) for source in sources]
        self.today_dt = today or datetime.now(timezone.utc)
        if self.today_dt.tzinfo is None:
            self.today_dt = self.today_dt.replace(tzinfo=timezone.utc)
        self.today_dt = self.today_dt.astimezone(timezone.utc)
        self.today = self.today_dt.date()
        self.ingested_at = self.today_dt.isoformat(timespec="seconds")
        self.db_path = Path(db_path) if db_path else self.root / "data" / "processed" / "civiclens.db"
        self.export_dir = Path(export_dir) if export_dir else self.root / "data" / "processed"
        self.http_session = http_session
        self.api_sessions = api_sessions or {}
        self.api_key = api_key

    @classmethod
    def from_config(
        cls,
        root: str | Path = ".",
        config_dir: str | Path = "config",
        sources_path: str | Path | None = None,
        today: datetime | None = None,
        **kwargs: Any,
    ) -> "DataIntegrator":
        root_path = Path(root).resolve()
        config_path = Path(config_dir)
        if not config_path.is_absolute():
            config_path = root_path / config_path
        departments = DepartmentRegistry.load(config_path / "departments.json")
        locations = LocationRegistry.load(config_path / "locations.json")
        if sources_path is None:
            source_file = config_path / "sources.json"
        else:
            source_file = Path(sources_path)
            if not source_file.is_absolute():
                source_file = root_path / source_file
        if not source_file.exists():
            raise SourceError(f"Sources file not found: {source_file}")
        payload = json.loads(source_file.read_text(encoding="utf-8"))
        sources = payload.get("sources", [])
        if not isinstance(sources, list):
            raise SourceError("Sources file must contain a 'sources' list")
        return cls(root=root_path, departments=departments, locations=locations, sources=sources,
                   today=today, **kwargs)

    # ------------------------------------------------------------------ loading
    def _select_sources(self, only: list[str] | None, include_disabled: bool) -> list[dict[str, Any]]:
        if only:
            requested = set(only)
            available = {str(s.get("dataset_id", "")) for s in self.sources}
            unknown = sorted(requested - available)
            if unknown:
                raise SourceError(f"Unknown source(s): {', '.join(unknown)}")
            selected = [s for s in self.sources if str(s.get("dataset_id")) in requested]
            if not include_disabled:
                selected = [s for s in selected if s.get("enabled", True)]
        else:
            selected = [s for s in self.sources if s.get("enabled", True) or include_disabled]

        seen: set[str] = set()
        for source in selected:
            dataset_id = str(source.get("dataset_id", ""))
            if dataset_id in seen:
                raise SourceError(f"Duplicate dataset_id in sources: {dataset_id}")
            seen.add(dataset_id)
        return selected

    def _load_source(self, source: dict[str, Any], dataset_id: str) -> tuple[LoadedData, list[str]]:
        warnings: list[str] = []
        connector = str(source.get("connector", "")).lower()
        is_datagov = connector in {"data_gov_in", "datagovin", "data.gov.in"} or (
            bool(source.get("resource_id")) and not source.get("url") and not source.get("path")
        )
        if is_datagov:
            needs_cache = bool(source.get("cache_snapshot", True))
            connector_obj = DataGovInConnector(
                resource_id=source.get("resource_id", ""),
                api_key=source.get("api_key", self.api_key),
                api_key_env=source.get("api_key_env", "DATA_GOV_IN_API_KEY"),
                base_url=source.get("base_url", "https://api.data.gov.in/resource"),
                page_size=int(source.get("page_size", 1000)),
                max_records=source.get("max_records"),
                timeout_seconds=float(source.get("timeout_seconds", 30)),
                max_retries=int(source.get("max_retries", 3)),
                extra_params=source.get("extra_params"),
                cache_dir=self.root / "data" / "raw" / "_cache" / "api" if needs_cache else None,
                session=self.api_sessions.get(dataset_id),
            )
            result = connector_obj.fetch()
            warnings.extend(result.warnings)
            if not result.records:
                raise DataLoadError("data.gov.in returned no records")
            frame = pd.DataFrame(result.records)
            frame.columns = clean_columns(list(frame.columns))
            frame = frame.dropna(axis=0, how="all").dropna(axis=1, how="all").reset_index(drop=True)
            loaded = LoadedData(frame=frame, source_format="data.gov.in REST API", label=result.source_url,
                                metadata={"pages": result.pages, "total": result.total, "cached": result.cached})
            return loaded, warnings

        if source.get("url"):
            url = str(source["url"])
            data, meta = fetch_url_bytes(
                url,
                cache_dir=self.root / "data" / "raw" / "_cache" / "files",
                timeout=float(source.get("timeout_seconds", 30)),
                max_retries=int(source.get("max_retries", 3)),
                session=self.http_session,
            )
            if meta.get("warning"):
                warnings.append(str(meta["warning"]))
            loaded = parse_bytes(data, str(source.get("source_format") or Path(url.split("?")[0]).suffix.lstrip(".")),
                                 label=url, sheet_name=source.get("sheet_name", 0))
            loaded.metadata.update(meta)
            return loaded, warnings

        if source.get("path"):
            path = Path(str(source["path"]))
            if not path.is_absolute():
                path = self.root / path
            loaded = load_file(path, source_format=source.get("source_format"),
                               sheet_name=source.get("sheet_name", 0))
            return loaded, warnings

        raise SourceError("Source needs one of: 'path', 'url' or 'connector: data_gov_in' with 'resource_id'")

    # -------------------------------------------------------------- processing
    def _dataset_stub(self, source: dict[str, Any]) -> dict[str, Any]:
        dataset_id = str(source.get("dataset_id", ""))
        return {
            "dataset_id": dataset_id,
            "title": str(source.get("title") or dataset_id.replace("_", " ").title()),
            "description": str(source.get("description") or ""),
            "department_id": str(source.get("department_id") or ""),
            "location_id": str(source.get("location_id") or ""),
            "sector": str(source.get("sector") or ""),
            "source_name": str(source.get("source_name") or ""),
            "source_url": str(source.get("source_url") or source.get("url") or ""),
            "license": str(source.get("license") or "Not specified"),
            "source_format": str(source.get("source_format") or ("data.gov.in API" if source.get("resource_id") else "")),
            "source_path": str(source.get("path") or source.get("url") or source.get("resource_id") or ""),
            "update_frequency_days": source.get("update_frequency_days"),
            "source_updated_at": None,
            "ingested_at": self.ingested_at,
            "freshness_status": "unknown",
            "raw_count": 0,
            "clean_count": 0,
            "duplicates_removed": 0,
            "rejected_count": 0,
            "completeness_pct": 0.0,
            "field_count": 0,
            "fields": [],
            "quality": {},
            "warnings": [],
            "status": "failed",
            "error": None,
            "notes": str(source.get("notes") or ""),
            "id_strategy": str(source.get("id_strategy") or "auto"),
            "enabled": bool(source.get("enabled", True)),
        }

    def _process_source(self, source: dict[str, Any]) -> SourceResult:
        dataset = self._dataset_stub(source)
        dataset_id = dataset["dataset_id"]
        if not DATASET_ID_PATTERN.fullmatch(dataset_id):
            raise SourceError("dataset_id must be 2-80 characters: lowercase letters, digits and underscores, starting with a letter")
        if dataset["department_id"] not in {d["department_id"] for d in self.departments.all()}:
            raise RegistryError(f"Unknown department_id '{dataset['department_id']}'")
        if dataset["location_id"] not in {loc["location_id"] for loc in self.locations.all()}:
            raise RegistryError(f"Unknown location_id '{dataset['location_id']}'")
        self.departments.require(dataset["department_id"])
        self.locations.require(dataset["location_id"])

        frequency = source.get("update_frequency_days")
        if frequency is not None:
            try:
                frequency = int(frequency)
            except (TypeError, ValueError) as exc:
                raise SourceError("update_frequency_days must be a positive integer") from exc
            if frequency <= 0:
                raise SourceError("update_frequency_days must be a positive integer")
            dataset["update_frequency_days"] = frequency

        id_strategy = str(source.get("id_strategy", "auto")).lower()
        if id_strategy not in {"auto", "source", "hash"}:
            raise SourceError("id_strategy must be one of: auto, source, hash")

        required = _dedupe_list(["source_record_id", *[str(f) for f in source.get("required", [])]])
        recommended = _dedupe_list([str(f) for f in source.get("recommended", [])])
        dayfirst = bool(source.get("date_dayfirst", True))
        field_map = dict(source.get("field_map") or {})

        loaded, warnings = self._load_source(source, dataset_id)
        dataset["source_format"] = str(source.get("source_format") or loaded.source_format).lower()
        if dataset["source_format"] == "geojson" or loaded.metadata.get("detected") == "geojson":
            dataset["source_format"] = "geojson"
        elif loaded.source_format == "data.gov.in REST API":
            dataset["source_format"] = "data.gov.in API"

        raw = loaded.frame.copy()
        raw.columns = clean_columns(list(raw.columns))
        raw = raw.reset_index(drop=True)
        raw_count = len(raw)
        if raw_count == 0:
            raise DataLoadError("Source contains no data rows")
        dataset["raw_count"] = raw_count

        geometry_list = raw["__geometry__"].tolist() if "__geometry__" in raw.columns else [None] * raw_count
        raw_columns = [column for column in raw.columns if column != "__geometry__"]
        mapped: dict[str, str | None] = {
            canonical: find_column(raw_columns, canonical, field_map)
            for canonical in [*ALL_CANONICAL, "department_id", "location_id"]
        }
        mapped_columns = {column for column in mapped.values() if column}
        issues: list[list[str]] = [[] for _ in range(raw_count)]

        # Stable identifiers: source ID when available, deterministic content hash otherwise.
        id_column = mapped.get("source_record_id")
        source_ids = [clean_identifier(v) for v in raw[id_column].tolist()] if id_column else [None] * raw_count
        generated = [False] * raw_count

        def content_hash(index: int) -> str:
            payload = {
                "row": {column: clean_text(raw.iloc[index][column]) for column in raw_columns},
                "geometry": geometry_list[index],
            }
            digest = hashlib.blake2b(json.dumps(payload, sort_keys=True, default=str).encode("utf-8"),
                                     digest_size=8).hexdigest()
            return f"H-{digest}"

        record_ids: list[str | None] = []
        for i in range(raw_count):
            if id_strategy == "hash":
                source_ids[i] = None
            if source_ids[i] is None:
                if id_strategy == "source":
                    record_ids.append(None)
                else:
                    record_ids.append(content_hash(i))
                    generated[i] = True
            else:
                record_ids.append(source_ids[i])

        def text_values(canonical: str, cleaner=clean_text) -> list[Any]:
            column = mapped.get(canonical)
            if not column:
                return [None] * raw_count
            return [cleaner(value) for value in raw[column].tolist()]

        canonical_values: dict[str, list[Any]] = {
            "source_record_id": record_ids,
            "name": text_values("name"),
            "category": text_values("category", slugify_category),
            "address": text_values("address"),
            "status": text_values("status"),
            "pincode": [None] * raw_count,
            "latitude": [None] * raw_count,
            "longitude": [None] * raw_count,
            "source_updated_at": [None] * raw_count,
            "start_date": [None] * raw_count,
            "end_date": [None] * raw_count,
            "source_created_at": [None] * raw_count,
        }

        # Pincodes
        pincode_column = mapped.get("pincode")
        if pincode_column:
            for i, value in enumerate(raw[pincode_column].tolist()):
                code, valid = normalize_pincode(value)
                canonical_values["pincode"][i] = code
                if not valid:
                    issues[i].append("invalid_pincode")

        # Coordinates: parse, validate range, and never coerce invalid text to a guessed value.
        for coordinate, validator, label in (
            ("latitude", is_valid_latitude, "latitude"),
            ("longitude", is_valid_longitude, "longitude"),
        ):
            column = mapped.get(coordinate)
            if not column:
                continue
            for i, value in enumerate(raw[column].tolist()):
                if is_missing(value):
                    continue
                number = to_number(value)
                if number is None:
                    issues[i].append(f"invalid_coordinate:{label}")
                elif not validator(number):
                    issues[i].append(f"coordinate_out_of_range:{label}")
                else:
                    canonical_values[coordinate][i] = number

        # Dates: standardise to ISO YYYY-MM-DD. Unparseable non-empty values are flagged.
        for date_field in DATE_FIELDS:
            column = mapped.get(date_field)
            if not column:
                continue
            parsed = parse_date_series(raw[column], dayfirst=dayfirst).tolist()
            for i, raw_value in enumerate(raw[column].tolist()):
                if is_missing(raw_value):
                    continue
                if parsed[i] is None:
                    issues[i].append(f"invalid_date:{date_field}")
                else:
                    canonical_values[date_field][i] = parsed[i]

        # Remaining columns become searchable metrics after cleaning.
        exclude_metrics = {clean_column_name(column) for column in source.get("exclude_metrics", [])}
        metric_columns = [column for column in raw_columns if column not in mapped_columns and column not in exclude_metrics]
        metric_values = {
            column: [clean_text(value) for value in raw[column].tolist()]
            for column in metric_columns
        }

        if "quality_fields" in source and source["quality_fields"] is not None:
            if not isinstance(source["quality_fields"], list):
                raise SourceError("quality_fields must be a list of field names")
            quality_fields = _dedupe_list([str(field_name) for field_name in source["quality_fields"]])
        else:
            quality_fields = _dedupe_list([
                "name", "category", "address", "status", "source_updated_at", "latitude", "longitude",
                *metric_columns,
            ])
        if not quality_fields:
            raise SourceError("quality_fields resolved to an empty list")
        quality_fields = [clean_column_name(field_name) if field_name not in ALL_CANONICAL and field_name not in SECTION_FIELDS else field_name
                          for field_name in quality_fields]

        row_number_offset = 2 if dataset["source_format"] in {"csv", "xlsx", "xlsm"} else 1
        rows: list[dict[str, Any]] = []
        for i in range(raw_count):
            geometry = geometry_list[i]
            try:
                geometry_json = json.dumps(geometry, ensure_ascii=False, separators=(",", ":")) if isinstance(geometry, dict) else None
            except (TypeError, ValueError):
                geometry_json = None
            row: dict[str, Any] = {canonical: canonical_values[canonical][i] for canonical in ALL_CANONICAL}
            row.update({
                "dataset_id": dataset_id,
                "department_id": dataset["department_id"],
                "location_id": dataset["location_id"],
                "metrics": {column: metric_values[column][i] for column in metric_columns if metric_values[column][i] is not None},
                "geometry_json": geometry_json,
                "ingested_at": self.ingested_at,
                "generated_id": generated[i],
                "_index": i,
                "_issues": list(issues[i]),
                "source_row_number": row_number_offset + i,
            })
            filled = sum(1 for field_name in quality_fields if _field_filled(row, field_name))
            row["_quality_filled"] = filled
            row["completeness_pct"] = round(100.0 * filled / len(quality_fields), 2)
            rows.append(row)

        # Duplicate handling: exact/composite key dedupe by source_record_id only.
        # Conflicting rows sharing an ID keep the most complete row and are flagged.
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            key = row["source_record_id"] if row["source_record_id"] is not None else f"__missing_id_{row['_index']}"
            groups.setdefault(key, []).append(row)

        survivors: list[dict[str, Any]] = []
        duplicates_removed = 0
        conflict_ids: list[str] = []
        for key, group in groups.items():
            winner = max(group, key=lambda item: (item["_quality_filled"], -item["_index"]))
            duplicates_removed += len(group) - 1
            if len(group) > 1:
                signatures = {_content_signature(item) for item in group}
                if len(signatures) > 1:
                    conflict_ids.append(key)
            survivors.append(winner)
        survivors.sort(key=lambda item: item["_index"])

        clean_records: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        invalidation_prefixes = ("invalid_coordinate:", "coordinate_out_of_range:", "invalid_date:")
        for row in survivors:
            reasons: list[str] = []
            flagged_fields: set[str] = set()
            for issue in row["_issues"]:
                if issue.startswith(invalidation_prefixes):
                    target = issue.split(":", 1)[1]
                    if target in required:
                        reasons.append(issue)
                        flagged_fields.add(target)
            for field_name in required:
                if field_name not in flagged_fields and not _field_filled(row, field_name):
                    reasons.append(f"missing_required:{field_name}")
            if reasons:
                raw_index = row["_index"]
                raw_dump = {column: _json_safe(raw.iloc[raw_index][column]) for column in raw.columns}
                rejected.append({
                    "dataset_id": dataset_id,
                    "row_number": row["source_row_number"],
                    "reasons": reasons,
                    "raw": raw_dump,
                    "rejected_at": self.ingested_at,
                })
                continue

            flags = list(row["_issues"])
            within = self.locations.within_bbox(dataset["location_id"], row["latitude"], row["longitude"])
            if within is False:
                flags.append("outside_expected_bounds")
            record = {
                "record_id": f"{dataset_id}:{row['source_record_id']}",
                "dataset_id": dataset_id,
                "source_record_id": row["source_record_id"],
                "department_id": row["department_id"],
                "location_id": row["location_id"],
                "name": row["name"],
                "category": row["category"],
                "address": row["address"],
                "pincode": row["pincode"],
                "latitude": row["latitude"],
                "longitude": row["longitude"],
                "status": row["status"],
                "source_updated_at": row["source_updated_at"],
                "start_date": row["start_date"],
                "end_date": row["end_date"],
                "source_created_at": row["source_created_at"],
                "completeness_pct": row["completeness_pct"],
                "flags": flags,
                "metrics": row["metrics"],
                "geometry": row["geometry_json"],
                "generated_id": bool(row["generated_id"]),
                "ingested_at": self.ingested_at,
                "source_row_number": row["source_row_number"],
            }
            clean_records.append(record)

        clean_count = len(clean_records)
        field_stats: list[dict[str, Any]] = []
        for field_name in quality_fields:
            filled_count = sum(1 for record in clean_records if _field_filled(record, field_name))
            pct = round(100.0 * filled_count / clean_count, 2) if clean_count else 0.0
            field_stats.append({
                "field": field_name,
                "required": field_name in required,
                "recommended": field_name in recommended,
                "filled": filled_count,
                "total": clean_count,
                "pct": pct,
                "status": "complete" if pct >= 80 else "partial" if pct >= 50 else "sparse",
            })

        source_date = None
        if source.get("source_updated_at") not in (None, ""):
            source_date = parse_flexible_date(source.get("source_updated_at"), dayfirst=dayfirst)
            if source_date is None:
                warnings.append("Configured source_updated_at could not be parsed and was ignored")
        if source_date is None and clean_records:
            dates = [record["source_updated_at"] for record in clean_records if record["source_updated_at"]]
            source_date = max(dates) if dates else None

        freshness = self._freshness(source_date, frequency)
        completeness = round(sum(record["completeness_pct"] for record in clean_records) / clean_count, 2) if clean_count else 0.0

        flag_counts: dict[str, int] = {}
        for record in clean_records:
            for flag in record["flags"]:
                flag_counts[flag] = flag_counts.get(flag, 0) + 1
        top_gaps = sorted(
            [{"field": item["field"], "pct": item["pct"], "filled": item["filled"], "total": item["total"]}
             for item in field_stats if item["pct"] < 80.0],
            key=lambda item: (item["pct"], item["field"]),
        )[:6]

        if duplicates_removed:
            if conflict_ids:
                shown = ", ".join(conflict_ids[:5]) + (" ..." if len(conflict_ids) > 5 else "")
                warnings.append(f"{len(conflict_ids)} record ID(s) had conflicting duplicate rows; kept the most complete row ({shown})")
            else:
                warnings.append(f"{duplicates_removed} exact duplicate row(s) removed")
        if dataset["source_format"] == "geojson" and any(record["geometry"] for record in clean_records):
            if "LineString" in {str((geom or {}).get("type")) for geom in geometry_list if isinstance(geom, dict)}:
                warnings.append("LineString features: mid-point coordinates represent the geometry for mapping joins; full geometry is retained")
        if not source_date:
            warnings.append("No source update date was supplied; freshness cannot be assessed")

        status = "ready" if clean_count > 0 else "empty"
        dataset.update({
            "source_format": dataset["source_format"],
            "source_updated_at": source_date,
            "freshness_status": freshness["status"],
            "raw_count": raw_count,
            "clean_count": clean_count,
            "duplicates_removed": duplicates_removed,
            "rejected_count": len(rejected),
            "completeness_pct": completeness,
            "field_count": len(field_stats),
            "fields": field_stats,
            "quality": {
                "freshness": freshness,
                "flag_counts": flag_counts,
                "name_missing": sum(1 for record in clean_records if not record["name"]),
                "outside_bounds": flag_counts.get("outside_expected_bounds", 0),
                "generated_ids": sum(1 for record in clean_records if record["generated_id"]),
                "duplicate_conflicts": len(conflict_ids),
                "invalid_dates": sum(1 for flag in flag_counts if flag.startswith("invalid_date:")),
                "top_gaps": top_gaps,
                "quality_field_count": len(quality_fields),
                "generated_at": self.ingested_at,
            },
            "warnings": warnings,
            "status": status,
            "error": None,
        })
        if clean_count == 0:
            dataset["warnings"].append("All rows were quarantined; check required fields in the source configuration")
            dataset["error"] = "No clean records remained after validation"
        return SourceResult(dataset=dataset, records=clean_records, rejected=rejected)

    def _freshness(self, source_date: str | None, frequency: int | None) -> dict[str, Any]:
        if not source_date:
            return {
                "status": "unknown",
                "age_days": None,
                "expected_update_days": frequency,
                "label": "No source date supplied",
            }
        age_days = (self.today - date.fromisoformat(source_date)).days
        if frequency is None:
            return {
                "status": "unknown",
                "age_days": age_days,
                "expected_update_days": None,
                "label": "No update cycle configured",
            }
        status = "fresh" if age_days <= frequency else "overdue"
        label = f"{age_days} day(s) old; expected within {frequency} day(s)"
        return {"status": status, "age_days": age_days, "expected_update_days": frequency, "label": label}

    # --------------------------------------------------------------------- run
    def run(self, only: list[str] | None = None, include_disabled: bool = False, write: bool = True) -> IntegrationRun:
        started_dt = datetime.now(timezone.utc)
        run_id = f"RUN-{started_dt.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
        selected = self._select_sources(only, include_disabled)
        if not selected:
            raise SourceError("No enabled sources selected")

        results: list[SourceResult] = []
        for source in selected:
            source_started = time.perf_counter()
            try:
                results.append(self._process_source(source))
            except Exception as exc:  # one bad source must not hide the rest of the run
                dataset = self._dataset_stub(source)
                dataset["status"] = "failed"
                dataset["error"] = str(exc) or type(exc).__name__
                dataset["warnings"] = [f"Source failed: {dataset['error']}"]
                dataset["fields"] = []
                dataset["quality"] = {"freshness": {"status": "unknown", "age_days": None,
                                                     "expected_update_days": source.get("update_frequency_days"),
                                                     "label": "Source failed"}}
                results.append(SourceResult(dataset=dataset))
            _ = source_started

        finished_dt = datetime.now(timezone.utc)
        dataset_rows = [result.dataset for result in results]
        clean_records = [record for result in results for record in result.records]
        rejected = [row for result in results for row in result.rejected]
        total_clean = len(clean_records)
        weighted_completeness = (
            round(sum(record["completeness_pct"] for record in clean_records) / total_clean, 2)
            if total_clean else 0.0
        )
        summary = {
            "datasets_total": len(dataset_rows),
            "datasets_ready": sum(1 for row in dataset_rows if row["status"] == "ready"),
            "datasets_failed": sum(1 for row in dataset_rows if row["status"] == "failed"),
            "raw_records": sum(int(row["raw_count"]) for row in dataset_rows),
            "clean_records": total_clean,
            "duplicates_removed": sum(int(row["duplicates_removed"]) for row in dataset_rows),
            "rejected_records": len(rejected),
            "active_departments": len({row["department_id"] for row in dataset_rows if row["clean_count"]}),
            "active_locations": len({row["location_id"] for row in dataset_rows if row["clean_count"]}),
            "mean_completeness_pct": weighted_completeness,
            "datasets_without_source_date": sum(1 for row in dataset_rows if not row["source_updated_at"] and row["clean_count"]),
            "duration_seconds": round((finished_dt - started_dt).total_seconds(), 3),
            "warnings": [f"{row['dataset_id']}: {warning}" for row in dataset_rows
                         for warning in row["warnings"] if row["status"] == "failed"],
            "dataset_cards": [
                {
                    "dataset_id": row["dataset_id"],
                    "title": row["title"],
                    "status": row["status"],
                    "department_id": row["department_id"],
                    "location_id": row["location_id"],
                    "raw_count": row["raw_count"],
                    "clean_count": row["clean_count"],
                    "duplicates_removed": row["duplicates_removed"],
                    "rejected_count": row["rejected_count"],
                    "completeness_pct": row["completeness_pct"],
                    "source_updated_at": row["source_updated_at"],
                    "freshness_status": row["freshness_status"],
                    "error": row["error"],
                }
                for row in dataset_rows
            ],
        }
        run = IntegrationRun(
            run_id=run_id,
            started_at=started_dt.isoformat(timespec="seconds"),
            finished_at=finished_dt.isoformat(timespec="seconds"),
            ingested_at=self.ingested_at,
            today=self.today,
            root=str(self.root),
            db_path=str(self.db_path),
            export_dir=str(self.export_dir),
            datasets=results,
            summary=summary,
        )
        if write:
            from .store import export_build, write_build
            write_build(self.db_path, run, self.departments, self.locations)
            export_build(self.export_dir, run, self.departments, self.locations)
        return run
