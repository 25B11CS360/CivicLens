"""Unit tests for the normalisation primitives."""

from __future__ import annotations

import math
from datetime import date, datetime

import pandas as pd
import pytest

from civiclens.normalize import (
    clean_column_name,
    clean_columns,
    clean_identifier,
    clean_text,
    find_column,
    is_missing,
    is_valid_latitude,
    is_valid_longitude,
    normalize_key,
    normalize_pincode,
    parse_date_series,
    parse_flexible_date,
    slugify_category,
    to_number,
)


@pytest.mark.parametrize("value", [None, float("nan"), pd.NA, "", "   ", "-", "--", "N/A", "na", "null", "None", "not available"])
def test_missing_tokens_are_missing(value):
    assert is_missing(value) is True


@pytest.mark.parametrize("value", ["Adoni", 0, 15.6, False, {"a": 1}, [1, 2]])
def test_real_values_are_not_missing(value):
    assert is_missing(value) is False


def test_clean_text_collapses_whitespace_and_placeholders():
    assert clean_text("  Adoni   Main\tRoad \n") == "Adoni Main Road"
    assert clean_text(" N/A ") is None
    assert clean_text("") is None
    assert clean_text(float("nan")) is None
    assert clean_text(518301.0) == "518301"
    assert clean_text(15.5) == "15.5"
    assert clean_text({"b": 2, "a": 1}) == '{"a":1,"b":2}'


def test_clean_identifier_strips_excel_decimals():
    assert clean_identifier(13260754781) == "13260754781"
    assert clean_identifier(13260754781.0) == "13260754781"
    assert clean_identifier("13260754781.0") == "13260754781"
    assert clean_identifier("  OSM 42 ") == "OSM 42"
    assert clean_identifier("1.50") == "1.50"
    assert clean_identifier(float("inf")) is None
    assert clean_identifier(" -- ") is None


def test_clean_columns_and_geometry_passthrough():
    assert clean_column_name("  Facility & Name (2024) ") == "facility_and_name_2024"
    assert clean_column_name("___") == "column"
    assert clean_columns(["Name", "name", "Name ", "A & B", "__geometry__"]) == [
        "name", "name_2", "name_3", "a_and_b", "__geometry__",
    ]


def test_normalize_key_and_category_slug():
    assert normalize_key("  Public-Works Dept. ") == "public works dept"
    assert normalize_key("R&B") == "r and b"
    assert normalize_key(" -- ") == ""
    assert slugify_category("Community Health Centre") == "community_health_centre"
    assert slugify_category("R&D") == "r_and_d"
    assert slugify_category("   ") is None


def test_find_column_prefers_explicit_field_map():
    columns = ["osm_id", "highway", "name", "road_type"]
    assert find_column(columns, "category", {"category": "highway"}) == "highway"
    # Explicit maps are authoritative: a missing mapped column does not silently fall back to an alias.
    assert find_column(columns, "category", {"category": "not_present"}) is None
    assert find_column(columns, "category", {"category": "Road Type"}) == "road_type"
    # Columns are already cleaned to lower snake_case by the loaders.
    assert find_column(["title", "amenity"], "name") == "title"
    assert find_column(["amenity"], "category") == "amenity"
    assert find_column(["latitude"], "longitude") is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2024-03-07", "2024-03-07"),
        ("2024-03-07T10:15:00Z", "2024-03-07"),
        ("2024-03-07 10:15:00", "2024-03-07"),
        ("07/03/2024", "2024-03-07"),
        ("7/3/2024", "2024-03-07"),
        ("07-03-2024", "2024-03-07"),
        ("07.03.2024", "2024-03-07"),
        ("7 March 2024", "2024-03-07"),
        ("07-Mar-2024", "2024-03-07"),
        ("Mar 7, 2024", "2024-03-07"),
        ("2024/03/07", "2024-03-07"),
        ("20240307", "2024-03-07"),
        ("2024-03", "2024-03-01"),
        ("2024", "2024-01-01"),
        (45358, "2024-03-07"),  # Excel 1900 serial for 7 March 2024
        (45358.0, "2024-03-07"),
        (date(2024, 3, 7), "2024-03-07"),
        (datetime(2024, 3, 7, 8, 30), "2024-03-07"),
        (pd.Timestamp("2024-03-07 00:00:00"), "2024-03-07"),
        (" 07/03/2024 ", "2024-03-07"),
    ],
)
def test_parse_flexible_date_formats(value, expected):
    assert parse_flexible_date(value, dayfirst=True) == expected


def test_parse_flexible_date_dayfirst_setting():
    assert parse_flexible_date("03/04/2024", dayfirst=True) == "2024-04-03"
    assert parse_flexible_date("03/04/2024", dayfirst=False) == "2024-03-04"
    # An unambiguous day > 12 still parses under either setting.
    assert parse_flexible_date("31/12/2024", dayfirst=False) == "2024-12-31"


@pytest.mark.parametrize(
    "value",
    [None, True, False, "", " -- ", "not-a-date", "31/02/2024", "2024-13-01", "13/13/2024", float("nan"), pd.NaT],
)
def test_parse_flexible_date_rejects_invalid_values(value):
    assert parse_flexible_date(value) is None


def test_parse_date_series_keeps_index_and_order():
    series = pd.Series(["07/03/2024", "bad", None, "2024-03-09"], index=[10, 11, 12, 13])
    parsed = parse_date_series(series)
    assert parsed.tolist() == ["2024-03-07", None, None, "2024-03-09"]
    assert parsed.index.tolist() == [10, 11, 12, 13]


def test_to_number():
    assert to_number("1,234.5") == 1234.5
    assert to_number(" 15.6 ") == 15.6
    assert to_number("abc") is None
    assert to_number(None) is None
    assert to_number("nan") is None
    assert to_number(math.inf) is None


def test_coordinate_bounds():
    assert is_valid_latitude(-90) and is_valid_latitude(90) and is_valid_latitude(15.62)
    assert not is_valid_latitude(90.0001) and not is_valid_latitude(-90.0001) and not is_valid_latitude(None)
    assert is_valid_longitude(-180) and is_valid_longitude(180) and is_valid_longitude(77.27)
    assert not is_valid_longitude(180.1) and not is_valid_longitude(None)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("518301", ("518301", True)),
        (" 518301 ", ("518301", True)),
        (518301, ("518301", True)),
        (518301.0, ("518301", True)),
        ("518301.0", ("518301", True)),
        ("ABCDEF", ("ABCDEF", False)),
        ("012345", ("012345", False)),
        ("12345", ("012345", False)),
        (None, (None, True)),
        ("", (None, True)),
        (" - ", (None, True)),
    ],
)
def test_normalize_pincode(value, expected):
    assert normalize_pincode(value) == expected
