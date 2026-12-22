"""File and HTTP loaders for CSV, Excel, JSON, JSON-lines and GeoJSON."""

from __future__ import annotations

import hashlib
import io
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import requests

from .normalize import clean_columns

SUPPORTED_FORMATS = {"csv", "xlsx", "xlsm", "json", "geojson", "jsonl"}
USER_AGENT = "CivicLens-Data-Integration/1.0 (open-data pilot; contact: local administrator)"


class DataLoadError(RuntimeError):
    """Raised when a source cannot be read or parsed."""


@dataclass
class LoadedData:
    frame: pd.DataFrame
    source_format: str
    label: str
    metadata: dict[str, Any] = field(default_factory=dict)


def _safe_geometry(geometry: Any) -> Any:
    if not isinstance(geometry, dict):
        return None
    if not geometry.get("type") or "coordinates" not in geometry:
        return None
    return geometry


def flatten_geojson(data: dict[str, Any]) -> pd.DataFrame:
    """Flatten a GeoJSON FeatureCollection while preserving each geometry.

    Point -> latitude/longitude. LineString/MultiLineString -> start/mid/end
    coordinates and a point count. Other geometry types are retained as
    geometry but do not receive invented coordinates.
    """
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise DataLoadError("GeoJSON must be a FeatureCollection")
    features = data.get("features")
    if not isinstance(features, list):
        raise DataLoadError("GeoJSON FeatureCollection is missing a features list")

    rows: list[dict[str, Any]] = []
    for index, feature in enumerate(features):
        if not isinstance(feature, dict):
            rows.append({"__geometry__": None})
            continue
        props = feature.get("properties")
        row: dict[str, Any] = dict(props) if isinstance(props, dict) else {}
        geometry = _safe_geometry(feature.get("geometry"))
        row["__geometry__"] = geometry
        if geometry is None:
            rows.append(row)
            continue

        geom_type = geometry.get("type")
        coords = geometry.get("coordinates")
        if geom_type == "Point" and isinstance(coords, list) and len(coords) >= 2:
            try:
                row.setdefault("longitude", float(coords[0]))
                row.setdefault("latitude", float(coords[1]))
            except (TypeError, ValueError):
                pass
        elif geom_type in {"LineString", "MultiLineString"} and isinstance(coords, list):
            lines = coords if geom_type == "MultiLineString" else [coords]
            points: list[Any] = []
            first_line: list[Any] | None = None
            last_line: list[Any] | None = None
            for line in lines:
                if isinstance(line, list) and line:
                    points.extend(line)
                    first_line = first_line or line
                    last_line = line
            if points and first_line and last_line:
                def _xy(point: Any) -> tuple[float, float] | None:
                    try:
                        return float(point[1]), float(point[0])
                    except (TypeError, ValueError, IndexError):
                        return None

                start, end = _xy(first_line[0]), _xy(last_line[-1])
                middle = _xy(points[len(points) // 2])
                if start and end and middle:
                    row.setdefault("start_lat", start[0])
                    row.setdefault("start_lon", start[1])
                    row.setdefault("mid_lat", middle[0])
                    row.setdefault("mid_lon", middle[1])
                    row.setdefault("end_lat", end[0])
                    row.setdefault("end_lon", end[1])
        rows.append(row)

    frame = pd.DataFrame(rows)
    if frame.empty:
        return pd.DataFrame(columns=["__geometry__"])
    # Keep the internal geometry payload as the last column for a predictable layout.
    ordered = [column for column in frame.columns if column != "__geometry__"] + ["__geometry__"]
    return frame[ordered]


def _json_records(obj: Any) -> list[dict[str, Any]] | None:
    """Find a list of record dicts inside common government JSON envelopes."""
    if isinstance(obj, list):
        if all(isinstance(item, dict) for item in obj):
            return obj
        return [{"value": item} for item in obj]
    if isinstance(obj, dict):
        for key in ("records", "data", "rows", "results", "items", "values"):
            value = obj.get(key)
            if isinstance(value, list) and (not value or isinstance(value[0], dict)):
                return value
            if isinstance(value, dict):
                nested = _json_records(value)
                if nested is not None:
                    return nested
    return None


def parse_bytes(data: bytes, source_format: str, label: str = "<bytes>", sheet_name: int | str = 0) -> LoadedData:
    """Parse raw bytes in a supported format into a DataFrame."""
    fmt = source_format.lower().lstrip(".")
    if fmt == "xls":
        raise DataLoadError("Legacy .xls is not supported; save the file as .xlsx")
    if fmt not in SUPPORTED_FORMATS:
        raise DataLoadError(f"Unsupported format '{source_format}'. Supported: {sorted(SUPPORTED_FORMATS)}")

    metadata: dict[str, Any] = {}
    if fmt == "csv":
        last_error: Exception | None = None
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = data.decode(encoding)
                frame = pd.read_csv(io.StringIO(text), sep=None, engine="python", skip_blank_lines=True)
                metadata["encoding"] = encoding
                last_error = None
                break
            except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
                last_error = exc
        if last_error is not None:
            raise DataLoadError(f"Could not parse CSV {label}: {last_error}") from last_error
    elif fmt in {"xlsx", "xlsm"}:
        try:
            frame = pd.read_excel(io.BytesIO(data), sheet_name=sheet_name, engine="openpyxl")
        except Exception as exc:  # openpyxl raises several unrelated error types
            raise DataLoadError(f"Could not parse Excel {label}: {exc}") from exc
        if isinstance(frame, dict):  # defensive; sheet_name is a scalar
            frame = next(iter(frame.values()))
        metadata["sheet_name"] = sheet_name
    elif fmt == "jsonl":
        try:
            frame = pd.read_json(io.StringIO(data.decode("utf-8-sig")), lines=True, dtype=False)
        except Exception as exc:
            raise DataLoadError(f"Could not parse JSON Lines {label}: {exc}") from exc
    else:  # json / geojson
        text = data.decode("utf-8-sig")
        frame = None
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as exc:
            if fmt == "json":
                try:
                    frame = pd.read_json(io.StringIO(text), lines=True, dtype=False)
                    metadata["detected"] = "jsonl"
                except Exception:
                    raise DataLoadError(f"Invalid JSON in {label}: {exc}") from exc
            else:
                raise DataLoadError(f"Invalid GeoJSON in {label}: {exc}") from exc
        else:
            if isinstance(obj, dict) and obj.get("type") == "FeatureCollection":
                frame = flatten_geojson(obj)
                metadata["detected"] = "geojson"
            else:
                records = _json_records(obj)
                if records is None:
                    raise DataLoadError(
                        f"JSON {label} has no record list (expected a list, GeoJSON FeatureCollection, "
                        "or an object with records/data/rows/results/items)"
                    )
                frame = pd.DataFrame(records)
                metadata["detected"] = "json"

    if frame is None:
        frame = pd.DataFrame()
    frame = frame.dropna(axis=0, how="all")
    if len(frame.index) > 0:
        # Keep declared headers for a zero-row source (e.g. an empty FeatureCollection).
        frame = frame.dropna(axis=1, how="all")
    frame.columns = clean_columns(list(frame.columns))
    metadata["columns"] = list(frame.columns)
    return LoadedData(frame=frame.reset_index(drop=True), source_format=fmt, label=label, metadata=metadata)


def infer_format(path: str | Path, explicit: str | None = None) -> str:
    if explicit:
        return explicit.lower().lstrip(".")
    suffix = Path(str(path).split("?")[0]).suffix.lower().lstrip(".")
    if suffix == "ndjson":
        return "jsonl"
    if not suffix:
        raise DataLoadError(f"Cannot infer format for '{path}'; set 'source_format' explicitly")
    return suffix


def load_file(path: str | Path, source_format: str | None = None, sheet_name: int | str = 0) -> LoadedData:
    file_path = Path(path)
    if not file_path.exists():
        raise DataLoadError(f"Source file not found: {file_path}")
    fmt = infer_format(file_path, source_format)
    try:
        data = file_path.read_bytes()
    except OSError as exc:
        raise DataLoadError(f"Could not read {file_path}: {exc}") from exc
    return parse_bytes(data, fmt, label=str(file_path), sheet_name=sheet_name)


def fetch_url_bytes(
    url: str,
    cache_dir: str | Path | None = None,
    cache_key: str | None = None,
    timeout: float = 30.0,
    max_retries: int = 3,
    session: requests.Session | None = None,
    sleep=time.sleep,
) -> tuple[bytes, dict[str, Any]]:
    """Download a URL with bounded retries and optional last-good cache fallback.

    Returns (bytes, metadata). Metadata includes cached=True if the snapshot was
    served from disk. Cache files are keyed by a hash of the URL (never by a key).
    """
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise DataLoadError(f"Unsupported URL: {url}")
    own_session = session is None
    http = session or requests.Session()
    headers = {"User-Agent": USER_AGENT}
    cache_path: Path | None = None
    if cache_dir is not None:
        digest = hashlib.sha256((cache_key or url).encode("utf-8")).hexdigest()[:16]
        suffix = Path(parsed.path).suffix.lower() or ".bin"
        cache_path = Path(cache_dir) / f"{digest}{suffix}"

    last_error: Exception | None = None
    try:
        attempts = max(1, int(max_retries))
        for attempt in range(attempts):
            try:
                response = http.get(url, headers=headers, timeout=timeout)
                if response.status_code == 429 or response.status_code >= 500:
                    retry_after = response.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after and str(retry_after).replace(".", "", 1).isdigit() else 0.5 * (2 ** attempt)
                    raise requests.HTTPError(f"HTTP {response.status_code}", response=response)
                response.raise_for_status()
                content = response.content
                if not content:
                    raise DataLoadError(f"Empty response from {url}")
                if cache_path is not None:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_bytes(content)
                return content, {"cached": False, "status_code": response.status_code, "url": url}
            except requests.HTTPError as exc:
                last_error = exc
                status = exc.response.status_code if exc.response is not None else None
                if status is not None and status != 429 and status < 500:
                    break
                if attempt + 1 < attempts:
                    sleep(delay if "delay" in locals() else 0.5 * (2 ** attempt))
            except (requests.RequestException, DataLoadError, OSError) as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    sleep(0.5 * (2 ** attempt))
        if cache_path is not None and cache_path.exists():
            return cache_path.read_bytes(), {"cached": True, "url": url, "cache_file": str(cache_path),
                                             "warning": f"Live download failed; using cached snapshot ({last_error})"}
        raise DataLoadError(f"Download failed for {url}: {last_error}") from last_error
    finally:
        if own_session:
            http.close()


def load_url(
    url: str,
    source_format: str | None = None,
    sheet_name: int | str = 0,
    cache_dir: str | Path | None = None,
    timeout: float = 30.0,
    max_retries: int = 3,
    session: requests.Session | None = None,
    sleep=time.sleep,
) -> LoadedData:
    """Download and parse a remote CSV/XLSX/JSON/GeoJSON resource."""
    fmt = infer_format(url, source_format)
    data, meta = fetch_url_bytes(url, cache_dir=cache_dir, timeout=timeout, max_retries=max_retries,
                                 session=session, sleep=sleep)
    loaded = parse_bytes(data, fmt, label=url, sheet_name=sheet_name)
    loaded.metadata.update(meta)
    return loaded
