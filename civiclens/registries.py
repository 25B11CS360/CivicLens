"""Reviewed department and location master-data registries."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .normalize import normalize_key


class RegistryError(ValueError):
    """Invalid master-data configuration."""


class DepartmentRegistry:
    def __init__(self, departments: list[dict[str, Any]]) -> None:
        self._departments: dict[str, dict[str, Any]] = {}
        self._aliases: dict[str, str] = {}
        for item in departments:
            department_id = str(item.get("department_id", "")).strip()
            name = str(item.get("name", "")).strip()
            if not department_id or not name:
                raise RegistryError("Each department needs department_id and name")
            if department_id in self._departments:
                raise RegistryError(f"Duplicate department_id: {department_id}")
            entry = {
                "department_id": department_id,
                "name": name,
                "short_name": str(item.get("short_name") or name),
                "sector": str(item.get("sector") or ""),
                "aliases": list(item.get("aliases") or []),
            }
            self._departments[department_id] = entry
            for alias in [department_id, name, entry["short_name"], *entry["aliases"]]:
                key = normalize_key(alias)
                if not key:
                    continue
                existing = self._aliases.get(key)
                if existing and existing != department_id:
                    raise RegistryError(f"Department alias '{alias}' maps to both {existing} and {department_id}")
                self._aliases[key] = department_id

    @classmethod
    def load(cls, path: str | Path) -> "DepartmentRegistry":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(payload.get("departments", []))

    def resolve(self, value: Any) -> str | None:
        """Resolve a reviewed alias to a department_id; unknown names return None."""
        return self._aliases.get(normalize_key(value))

    def get(self, department_id: str) -> dict[str, Any] | None:
        return self._departments.get(department_id)

    def require(self, department_id: str) -> dict[str, Any]:
        entry = self.get(department_id)
        if entry is None:
            raise RegistryError(f"Unknown department_id '{department_id}' (add it to config/departments.json)")
        return entry

    def all(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._departments.values()]


class LocationRegistry:
    def __init__(self, locations: list[dict[str, Any]]) -> None:
        self._locations: dict[str, dict[str, Any]] = {}
        self._aliases: dict[str, str] = {}
        self._pincodes: dict[str, str] = {}
        for item in locations:
            location_id = str(item.get("location_id", "")).strip()
            name = str(item.get("name", "")).strip()
            if not location_id or not name:
                raise RegistryError("Each location needs location_id and name")
            if location_id in self._locations:
                raise RegistryError(f"Duplicate location_id: {location_id}")
            entry = {
                "location_id": location_id,
                "name": name,
                "type": str(item.get("type") or "location"),
                "mandal": str(item.get("mandal") or ""),
                "district": str(item.get("district") or ""),
                "state": str(item.get("state") or ""),
                "country": str(item.get("country") or "India"),
                "pincodes": [str(p) for p in (item.get("pincodes") or [])],
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "bbox": item.get("bbox"),
                "aliases": list(item.get("aliases") or []),
                "notes": item.get("notes"),
            }
            self._locations[location_id] = entry
            candidates = [
                location_id,
                name,
                f"{name}, {entry['district']}" if entry["district"] else "",
                f"{name}, {entry['state']}" if entry["state"] else "",
                f"{name} {entry['type']}",
                *entry["aliases"],
            ]
            for alias in candidates:
                key = normalize_key(alias)
                if not key:
                    continue
                existing = self._aliases.get(key)
                if existing and existing != location_id:
                    raise RegistryError(f"Location alias '{alias}' maps to both {existing} and {location_id}")
                self._aliases[key] = location_id
            for pincode in entry["pincodes"]:
                existing = self._pincodes.get(pincode)
                if existing and existing != location_id:
                    raise RegistryError(f"Pincode {pincode} maps to both {existing} and {location_id}")
                self._pincodes[pincode] = location_id

    @classmethod
    def load(cls, path: str | Path) -> "LocationRegistry":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(payload.get("locations", []))

    def resolve(self, value: Any) -> str | None:
        """Resolve an exact reviewed location alias; unknown names return None."""
        return self._aliases.get(normalize_key(value))

    def resolve_pincode(self, pincode: Any) -> str | None:
        return self._pincodes.get(str(pincode).strip())

    def get(self, location_id: str) -> dict[str, Any] | None:
        return self._locations.get(location_id)

    def require(self, location_id: str) -> dict[str, Any]:
        entry = self.get(location_id)
        if entry is None:
            raise RegistryError(f"Unknown location_id '{location_id}' (add it to config/locations.json)")
        return entry

    def within_bbox(self, location_id: str, latitude: float | None, longitude: float | None) -> bool | None:
        """Check [west, south, east, north]; None when no bbox or coordinates are absent."""
        entry = self.get(location_id)
        if not entry or not entry.get("bbox") or latitude is None or longitude is None:
            return None
        try:
            west, south, east, north = [float(v) for v in entry["bbox"]]
        except (TypeError, ValueError):
            return None
        return west <= longitude <= east and south <= latitude <= north

    def all(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._locations.values()]
