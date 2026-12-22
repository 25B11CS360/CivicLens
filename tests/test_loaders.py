"""Tests for CSV, Excel, JSON and GeoJSON loaders and cached HTTP downloads."""

from __future__ import annotations

import io
import json

import pandas as pd
import pytest
import requests
from openpyxl import Workbook

from civiclens.loaders import (
    DataLoadError,
    fetch_url_bytes,
    flatten_geojson,
    infer_format,
    load_file,
    load_url,
    parse_bytes,
)


class FakeResponse:
    def __init__(self, status_code: int = 200, content: bytes = b"", headers: dict | None = None):
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


class ScriptedSession:
    def __init__(self, steps):
        self.steps = list(steps)
        self.calls: list[tuple[str, dict]] = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


GEOJSON = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"osm_id": 1, "name": "Point Clinic", "amenity": "clinic"},
            "geometry": {"type": "Point", "coordinates": [77.27, 15.63]},
        },
        {
            "type": "Feature",
            "properties": {"osm_id": 2, "name": "Line Road", "highway": "residential"},
            "geometry": {
                "type": "LineString",
                "coordinates": [[77.26, 15.62], [77.27, 15.63], [77.28, 15.64]],
            },
        },
        {
            "type": "Feature",
            "properties": {"osm_id": 3, "highway": "service"},
            "geometry": {
                "type": "MultiLineString",
                "coordinates": [
                    [[77.20, 15.60], [77.21, 15.61]],
                    [[77.22, 15.62], [77.23, 15.63]],
                ],
            },
        },
        {
            "type": "Feature",
            "properties": {"osm_id": 4, "name": "Area"},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[77.2, 15.6], [77.3, 15.6], [77.3, 15.7], [77.2, 15.6]]],
            },
        },
        {"type": "Feature", "properties": {"osm_id": 5, "name": "No Geometry"}, "geometry": None},
    ],
}


def _xlsx_bytes() -> bytes:
    workbook = Workbook()
    first = workbook.active
    first.title = "First"
    first.append(["ID", "Name"])
    first.append([1, "Alpha"])
    first.append([2, "Beta"])
    wards = workbook.create_sheet("Wards")
    wards.append(["Ward ID", "Ward Name"])
    wards.append([10, "Ward One"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# ------------------------------------------------------------------ CSV
def test_csv_handles_utf8_bom_and_messy_headers():
    data = '\ufeff"Facility Name","Pin Code","Name"\n"  Adoni   Clinic ","518301","A"\n'
    loaded = parse_bytes(data.encode("utf-8"), "csv")
    assert list(loaded.frame.columns) == ["facility_name", "pin_code", "name"]
    assert loaded.frame.loc[0, "facility_name"] == "  Adoni   Clinic "  # cleaning happens in the pipeline
    assert loaded.metadata["encoding"] == "utf-8-sig"


def test_csv_falls_back_to_cp1252_and_sniffs_semicolons():
    loaded = parse_bytes("ID;Name\n1;Caf\xe9 Plaza\n".encode("cp1252"), "csv")
    assert list(loaded.frame.columns) == ["id", "name"]
    assert loaded.frame.loc[0, "name"] == "Café Plaza"
    assert loaded.metadata["encoding"] == "cp1252"


def test_load_file_missing_and_uploaded_csv(tmp_path):
    with pytest.raises(DataLoadError, match="not found"):
        load_file(tmp_path / "missing.csv")
    path = tmp_path / "simple.csv"
    path.write_text("id,name\n1,Alpha\n", encoding="utf-8")
    loaded = load_file(path)
    assert loaded.source_format == "csv"
    assert loaded.frame.to_dict("records") == [{"id": 1, "name": "Alpha"}]


def test_unsupported_formats_raise_clear_errors():
    with pytest.raises(DataLoadError, match="Unsupported format"):
        parse_bytes(b"x", "txt")
    with pytest.raises(DataLoadError, match="Legacy .xls"):
        parse_bytes(b"x", "xls")
    assert infer_format("https://example.test/files/roads.csv?download=1") == "csv"
    assert infer_format("data/raw/export.ndjson") == "jsonl"
    assert infer_format("anything.bin", explicit="CSV") == "csv"
    with pytest.raises(DataLoadError, match="Cannot infer format"):
        infer_format("https://example.test/download")


# ------------------------------------------------------------------ Excel
def test_excel_default_and_named_sheet():
    raw = _xlsx_bytes()
    default = parse_bytes(raw, "xlsx")
    assert list(default.frame.columns) == ["id", "name"]
    assert default.frame.to_dict("records") == [{"id": 1, "name": "Alpha"}, {"id": 2, "name": "Beta"}]
    named = parse_bytes(raw, "xlsx", sheet_name="Wards")
    assert list(named.frame.columns) == ["ward_id", "ward_name"]
    assert named.frame.loc[0, "ward_name"] == "Ward One"
    by_index = parse_bytes(raw, "xlsx", sheet_name=1)
    assert by_index.frame.loc[0, "ward_id"] == 10


def test_excel_corrupt_bytes_raise_data_load_error():
    with pytest.raises(DataLoadError, match="Could not parse Excel"):
        parse_bytes(b"this is not a workbook", "xlsx")


# ------------------------------------------------------------------ JSON
@pytest.mark.parametrize(
    "payload",
    [
        {"records": [{"id": 1, "name": "A"}]},
        {"data": {"records": [{"id": 1, "name": "A"}]}},
        {"rows": [{"id": 1, "name": "A"}]},
        {"results": [{"id": 1, "name": "A"}]},
        {"items": [{"id": 1, "name": "A"}]},
        {"data": [{"id": 1, "name": "A"}]},
        [{"id": 1, "name": "A"}],
    ],
)
def test_json_common_envelopes(payload):
    loaded = parse_bytes(json.dumps(payload).encode("utf-8"), "json", label="api.json")
    assert loaded.frame.to_dict("records") == [{"id": 1, "name": "A"}]
    assert loaded.metadata["detected"] == "json"


def test_json_list_of_scalars_is_wrapped():
    loaded = parse_bytes(b"[10, 20]", "json")
    assert loaded.frame.to_dict("records") == [{"value": 10}, {"value": 20}]


def test_json_lines_detected_even_with_json_suffix():
    raw = b'{"id":1,"name":"A"}\n{"id":2,"name":"B"}\n'
    loaded = parse_bytes(raw, "json")
    assert loaded.metadata["detected"] == "jsonl"
    assert loaded.frame.to_dict("records") == [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}]


def test_jsonl_explicit_format():
    loaded = parse_bytes(b'{"a":1,"b":"x"}\n{"a":2,"b":"y"}\n', "jsonl")
    assert loaded.source_format == "jsonl"
    assert loaded.frame["a"].tolist() == [1, 2]


def test_json_errors_are_clear():
    with pytest.raises(DataLoadError, match="Invalid JSON"):
        parse_bytes(b"{not valid", "json")
    with pytest.raises(DataLoadError, match="no record list"):
        parse_bytes(b'{"status": "ok"}', "json")
    with pytest.raises(DataLoadError, match="Invalid GeoJSON"):
        parse_bytes(b"{not valid", "geojson")
    with pytest.raises(DataLoadError, match="no record list"):
        parse_bytes(b'{"type": "Feature"}', "geojson")


# ------------------------------------------------------------------ GeoJSON
def test_flatten_geojson_preserves_geometry_and_derives_coordinates():
    frame = flatten_geojson(GEOJSON)
    assert len(frame) == 5
    assert "__geometry__" in frame.columns
    assert frame.loc[0, "__geometry__"]["type"] == "Point"
    assert (frame.loc[0, "latitude"], frame.loc[0, "longitude"]) == (15.63, 77.27)

    # LineString: start, mid-point and end plus the untouched geometry.
    assert (frame.loc[1, "start_lat"], frame.loc[1, "start_lon"]) == (15.62, 77.26)
    assert (frame.loc[1, "mid_lat"], frame.loc[1, "mid_lon"]) == (15.63, 77.27)
    assert (frame.loc[1, "end_lat"], frame.loc[1, "end_lon"]) == (15.64, 77.28)
    assert len(frame.loc[1, "__geometry__"]["coordinates"]) == 3

    # MultiLineString: first point of the first line, last point of the last line.
    assert (frame.loc[2, "start_lat"], frame.loc[2, "start_lon"]) == (15.60, 77.20)
    assert (frame.loc[2, "mid_lat"], frame.loc[2, "mid_lon"]) == (15.62, 77.22)
    assert (frame.loc[2, "end_lat"], frame.loc[2, "end_lon"]) == (15.63, 77.23)
    assert frame.loc[2, "__geometry__"]["type"] == "MultiLineString"

    # Polygon and missing geometry are kept but never given invented coordinates.
    assert frame.loc[3, "__geometry__"]["type"] == "Polygon"
    assert pd.isna(frame.loc[3, "latitude"])
    assert frame.loc[4, "__geometry__"] is None
    assert "Point Clinic" == frame.loc[0, "name"]


def test_geojson_is_detected_from_json_format_and_preserved_through_parse_bytes():
    loaded = parse_bytes(json.dumps(GEOJSON).encode("utf-8"), "json", label="roads.geojson")
    assert loaded.metadata["detected"] == "geojson"
    assert list(loaded.frame.columns)[-1] == "__geometry__"
    assert loaded.frame.loc[1, "__geometry__"]["type"] == "LineString"


def test_empty_and_invalid_geojson():
    empty = parse_bytes(b'{"type":"FeatureCollection","features":[]}', "geojson")
    assert empty.frame.empty
    assert list(empty.frame.columns) == ["__geometry__"]
    with pytest.raises(DataLoadError, match="FeatureCollection"):
        flatten_geojson({"type": "Feature"})
    with pytest.raises(DataLoadError, match="features list"):
        flatten_geojson({"type": "FeatureCollection"})


# ------------------------------------------------------------------ HTTP download
def test_fetch_url_bytes_success_writes_cache_without_credentials(tmp_path):
    session = ScriptedSession([FakeResponse(200, b"id,name\n1,A\n")])
    content, meta = fetch_url_bytes("https://example.test/data.csv", cache_dir=tmp_path, session=session)
    assert content == b"id,name\n1,A\n"
    assert meta["cached"] is False and meta["status_code"] == 200
    assert session.calls[0][1]["headers"]["User-Agent"].startswith("CivicLens-Data-Integration/")
    cache_files = list(tmp_path.iterdir())
    assert len(cache_files) == 1 and cache_files[0].suffix == ".csv"
    assert cache_files[0].read_bytes() == content


def test_fetch_url_bytes_retries_then_uses_cached_snapshot(tmp_path):
    first = fetch_url_bytes("https://example.test/data.csv", cache_dir=tmp_path,
                            session=ScriptedSession([FakeResponse(200, b"a,b\n1,2\n")]))
    assert first[1]["cached"] is False
    sleeps: list[float] = []
    session = ScriptedSession([FakeResponse(503), FakeResponse(503), FakeResponse(503)])
    content, meta = fetch_url_bytes("https://example.test/data.csv", cache_dir=tmp_path,
                                    session=session, max_retries=3, sleep=sleeps.append)
    assert content == b"a,b\n1,2\n"
    assert meta["cached"] is True
    assert "cached snapshot" in meta["warning"]
    assert "HTTP 503" in meta["warning"]
    assert len(session.calls) == 3
    assert sleeps == [0.5, 1.0]


def test_fetch_url_bytes_retry_then_success_and_retry_after():
    sleeps: list[float] = []
    session = ScriptedSession([
        FakeResponse(429, headers={"Retry-After": "2"}),
        FakeResponse(200, b"ok"),
    ])
    content, meta = fetch_url_bytes("https://example.test/data.csv", session=session, sleep=sleeps.append)
    assert content == b"ok" and meta["cached"] is False
    assert sleeps == [2.0]


def test_fetch_url_bytes_does_not_retry_client_errors():
    sleeps: list[float] = []
    session = ScriptedSession([FakeResponse(404)])
    with pytest.raises(DataLoadError, match="Download failed"):
        fetch_url_bytes("https://example.test/missing.csv", session=session, sleep=sleeps.append)
    assert len(session.calls) == 1
    assert sleeps == []


def test_fetch_url_bytes_uses_cache_after_client_error_when_available(tmp_path):
    fetch_url_bytes("https://example.test/data.csv", cache_dir=tmp_path,
                    session=ScriptedSession([FakeResponse(200, b"cached-bytes")]))
    session = ScriptedSession([FakeResponse(404)])
    content, meta = fetch_url_bytes("https://example.test/data.csv", cache_dir=tmp_path, session=session)
    assert content == b"cached-bytes" and meta["cached"] is True
    assert len(session.calls) == 1


def test_fetch_url_bytes_network_errors_and_bad_inputs():
    sleeps: list[float] = []
    session = ScriptedSession([requests.ConnectionError("boom"), requests.ConnectionError("boom")])
    with pytest.raises(DataLoadError, match="Download failed"):
        fetch_url_bytes("https://example.test/data.csv", session=session, max_retries=2, sleep=sleeps.append)
    assert sleeps == [0.5]
    with pytest.raises(DataLoadError, match="Unsupported URL"):
        fetch_url_bytes("file:///etc/passwd", session=ScriptedSession([]))
    with pytest.raises(DataLoadError, match="Empty response"):
        fetch_url_bytes("https://example.test/empty.csv",
                        session=ScriptedSession([FakeResponse(200, b""), FakeResponse(200, b"")]),
                        max_retries=2, sleep=sleeps.append)


def test_load_url_downloads_and_parses():
    session = ScriptedSession([FakeResponse(200, b"id,name\n1,Alpha\n")])
    loaded = load_url("https://example.test/api/export.csv?year=2024", session=session, sleep=lambda _: None)
    assert loaded.frame.to_dict("records") == [{"id": 1, "name": "Alpha"}]
    assert loaded.metadata["cached"] is False
    assert session.calls[0][0] == "https://example.test/api/export.csv?year=2024"
