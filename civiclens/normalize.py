"""Normalisation primitives shared by loaders, quality checks and the pipeline."""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

MISSING_TOKENS = {
    "",
    "-",
    "--",
    "na",
    "n/a",
    "nan",
    "null",
    "none",
    "nil",
    "not available",
    "not applicable",
}

# Reviewed generic aliases. A source-level field_map always takes precedence.
ALIASES: dict[str, list[str]] = {
    "source_record_id": ["source_record_id", "record_id", "recordid", "osm_id", "uuid", "id", "code"],
    "name": ["name", "title", "facility_name", "asset_name", "work_name", "school_name", "hospital_name", "road_name"],
    "category": ["category", "asset_type", "facility_type", "work_type", "type", "amenity"],
    "address": ["address", "full_address", "street", "addr_street", "location_address"],
    "pincode": ["pincode", "pin_code", "postal_code", "zip", "zipcode", "addr_postcode"],
    "status": ["status", "work_status", "operational_status", "project_status"],
    "latitude": ["latitude", "lat", "y"],
    "longitude": ["longitude", "lon", "lng", "long", "x"],
    "start_date": ["start_date", "startdate", "commencement_date", "work_start_date"],
    "end_date": ["end_date", "enddate", "completion_date", "work_end_date"],
    "source_updated_at": [
        "source_updated_at", "updated_at", "last_updated", "update_date", "last_update",
        "modified_at", "published_at", "publish_date", "date", "as_of_date",
    ],
    "source_created_at": ["created_at", "creation_date", "created_date"],
}

CANONICAL_FIELDS = [
    "source_record_id", "name", "category", "address", "pincode", "status",
    "latitude", "longitude", "source_updated_at", "start_date", "end_date",
]

DATE_FIELDS = ["start_date", "end_date", "source_updated_at", "source_created_at"]


def is_missing(value: Any) -> bool:
    """True for None/NaN/NA and blank or placeholder strings."""
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str):
        return value.strip().casefold() in MISSING_TOKENS
    if isinstance(value, (dict, list, tuple, set)):
        return False
    try:
        result = pd.isna(value)
    except (TypeError, ValueError):
        return False
    return bool(result) if isinstance(result, (bool,)) else False


def clean_text(value: Any) -> str | None:
    """Trim, collapse whitespace, turn placeholders into None."""
    if is_missing(value):
        return None
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer():
            return str(int(value))
        return str(value).strip() or None
    text = re.sub(r"\s+", " ", str(value)).strip()
    if text.casefold() in MISSING_TOKENS:
        return None
    return text


def clean_identifier(value: Any) -> str | None:
    """Stable string identifier; strips Excel-style '.0' from integral numbers."""
    if is_missing(value):
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value.is_integer():
            return str(int(value))
        return format(value, "f").rstrip("0").rstrip(".")
    text = re.sub(r"\s+", " ", str(value)).strip()
    if text.casefold() in MISSING_TOKENS:
        return None
    if re.fullmatch(r"[+-]?\d+\.0+", text):
        text = text.split(".")[0]
    return text


def clean_column_name(value: Any) -> str:
    """Convert any header to lower snake_case."""
    text = str(value).strip().lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^0-9a-zA-Z]+", "_", text).strip("_")
    return text or "column"


def clean_columns(columns: list[Any]) -> list[str]:
    """Clean headers and disambiguate duplicates deterministically."""
    seen: dict[str, int] = {}
    output: list[str] = []
    for column in columns:
        if column == "__geometry__":
            output.append(column)  # internal GeoJSON payload; never treated as a data column
            continue
        base = clean_column_name(column)
        seen[base] = seen.get(base, 0) + 1
        output.append(base if seen[base] == 1 else f"{base}_{seen[base]}")
    return output


def normalize_key(value: Any) -> str:
    """Loose comparison key for aliases (case, punctuation and spacing insensitive)."""
    text = clean_text(value)
    if text is None:
        return ""
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[^0-9a-z]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def slugify_category(value: Any) -> str | None:
    """Canonical category key, e.g. 'Community Health Centre' -> 'community_health_centre'."""
    text = clean_text(value)
    if text is None:
        return None
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[^0-9a-z]+", "_", text).strip("_")
    return text or None


def normalize_pincode(value: Any) -> tuple[str | None, bool]:
    """Return (six-digit pincode or cleaned value, is_valid)."""
    text = clean_identifier(value)
    if text is None:
        return None, True  # absence is handled by completeness, not invalidity
    if re.fullmatch(r"\d{5}", text):
        text = text.zfill(6)
    if not re.fullmatch(r"[1-9]\d{5}", text):
        return text, False
    return text, True


def find_column(columns: list[str], canonical: str, field_map: dict[str, str] | None = None) -> str | None:
    """Locate the raw column for a canonical field: explicit map first, then aliases."""
    column_set = set(columns)
    if field_map and canonical in field_map:
        mapped = clean_column_name(field_map[canonical])
        return mapped if mapped in column_set else None
    aliases = ALIASES.get(canonical, [canonical])
    for alias in aliases:
        key = clean_column_name(alias)
        if key in column_set:
            return key
    return None


def parse_flexible_date(value: Any, dayfirst: bool = True) -> str | None:
    """Parse common Indian/government date formats to an ISO date (YYYY-MM-DD).

    Accepts date/datetime/Timestamp, Excel serial numbers, YYYYMMDD, year-month
    strings and common delimited/named-month formats. Returns None if unparseable.
    Ambiguous numeric dates use the `dayfirst` setting (default True for India).
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.date().isoformat()
    if isinstance(value, datetime):  # includes pandas NaT, which subclasses datetime
        return None if pd.isna(value) else value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return None
        if 20000 <= float(value) <= 80000:  # Excel 1900 date system (1954-2119)
            return (datetime(1899, 12, 30) + timedelta(days=float(value))).date().isoformat()
        text = str(int(value)) if float(value).is_integer() else str(value)
    else:
        text = clean_text(value)
        if text is None:
            return None
        text = text.strip()

    # ISO date / timestamp (also handles trailing Z and offsets)
    try:
        candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
        return datetime.fromisoformat(candidate).date().isoformat()
    except ValueError:
        pass

    if re.fullmatch(r"\d{8}", text):
        try:
            return datetime.strptime(text, "%Y%m%d").date().isoformat()
        except ValueError:
            return None
    if re.fullmatch(r"\d{4}-\d{2}", text):
        return f"{text}-01"
    if re.fullmatch(r"\d{4}", text) and 1900 <= int(text) <= 2100:
        return f"{text}-01-01"

    date_part = text.split("T")[0].split(" ")[0] if "T" in text else text
    slash_formats = ["%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y",
                     "%d.%m.%Y", "%m.%d.%Y", "%d %m %Y", "%m %d %Y"]
    if not dayfirst:
        # Swap the day-first and month-first entries.
        for i in range(1, len(slash_formats) - 1, 2):
            slash_formats[i], slash_formats[i + 1] = slash_formats[i + 1], slash_formats[i]
    named_formats = ["%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%d-%B-%Y",
                     "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y"]
    for fmt in slash_formats + named_formats:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    if re.fullmatch(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", text):
        # A year-first numeric date that failed the strict formats above is invalid
        # (e.g. 2024-13-01); never let the loose fallback reinterpret it as day-first.
        return None
    try:
        parsed = pd.to_datetime(date_part, dayfirst=dayfirst, errors="raise")
        if pd.isna(parsed):
            return None
        return parsed.date().isoformat()
    except (ValueError, TypeError, OverflowError):
        return None


def parse_date_series(values: pd.Series, dayfirst: bool = True) -> pd.Series:
    """Parse a pandas Series of dates into ISO strings / None."""
    return pd.Series(
        [parse_flexible_date(v, dayfirst=dayfirst) for v in values.tolist()],
        index=values.index,
        dtype="object",
    )


def to_number(value: Any) -> float | None:
    """Coerce a value to a finite float, else None."""
    cleaned = clean_text(value)
    if cleaned is None:
        return None
    try:
        number = float(cleaned.replace(",", ""))
    except (ValueError, AttributeError):
        return None
    return number if math.isfinite(number) else None


def is_valid_latitude(value: float | None) -> bool:
    return value is not None and -90.0 <= value <= 90.0


def is_valid_longitude(value: float | None) -> bool:
    return value is not None and -180.0 <= value <= 180.0
