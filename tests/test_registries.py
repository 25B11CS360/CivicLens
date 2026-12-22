"""Tests for reviewed department and location registries."""

from __future__ import annotations

import json

import pytest

from civiclens.registries import DepartmentRegistry, LocationRegistry, RegistryError


def test_department_aliases_resolve_to_reviewed_ids(departments: DepartmentRegistry):
    assert departments.resolve("PWD") == "DEP-PWD"
    assert departments.resolve("public works") == "DEP-PWD"
    assert departments.resolve("  Roads & Buildings ") == "DEP-PWD"
    assert departments.resolve("Health Department") == "DEP-HLT"
    assert departments.resolve("medical & health") == "DEP-HLT"
    assert departments.resolve("school education") == "DEP-EDU"
    assert departments.resolve("Adoni Municipality") == "DEP-MUN"
    assert departments.resolve("irrigation") == "DEP-WTR"
    assert departments.resolve("budget") == "DEP-FIN"
    assert departments.resolve("DEP-HLT") == "DEP-HLT"


def test_unknown_departments_are_never_guessed(departments: DepartmentRegistry):
    for value in ["Police Department", "Health Department Please", "", None, "PWD extra", "not a department"]:
        assert departments.resolve(value) is None, value
    # Exact reviewed aliases still resolve; near-matches never do.
    assert departments.resolve("health & family welfare") == "DEP-HLT"
    assert departments.resolve("health and family welfare department") is None


def test_department_require_and_all(departments: DepartmentRegistry):
    entry = departments.require("DEP-EDU")
    assert entry["name"] == "Education Department"
    assert len(departments.all()) == 6
    with pytest.raises(RegistryError, match="Unknown department_id"):
        departments.require("DEP-NOPE")


def test_department_registry_rejects_duplicates_and_alias_collisions():
    with pytest.raises(RegistryError, match="Duplicate department_id"):
        DepartmentRegistry([
            {"department_id": "DEP-A", "name": "Alpha"},
            {"department_id": "DEP-A", "name": "Again"},
        ])
    with pytest.raises(RegistryError, match="Each department needs"):
        DepartmentRegistry([{"department_id": "DEP-A"}])
    with pytest.raises(RegistryError, match="maps to both"):
        DepartmentRegistry([
            {"department_id": "DEP-A", "name": "Alpha", "aliases": ["shared"]},
            {"department_id": "DEP-B", "name": "Beta", "aliases": ["Shared!"]},
        ])


def test_location_aliases_and_pincodes(locations: LocationRegistry):
    assert locations.resolve("Adoni") == "LOC-AP-KUR-ADONI"
    assert locations.resolve("adoni, kurnool") == "LOC-AP-KUR-ADONI"
    assert locations.resolve("ADONI TOWN") == "LOC-AP-KUR-ADONI"
    assert locations.resolve("Adoni municipality") == "LOC-AP-KUR-ADONI"
    assert locations.resolve("Adoni mandal") == "LOC-AP-KUR-ADONI"
    assert locations.resolve("Kurnool") is None
    assert locations.resolve("Adoni Karnataka") is None
    assert locations.resolve_pincode("518301") == "LOC-AP-KUR-ADONI"
    assert locations.resolve_pincode("518302") == "LOC-AP-KUR-ADONI"
    assert locations.resolve_pincode("518303") is None
    assert locations.resolve_pincode("") is None


def test_location_bbox_checks(locations: LocationRegistry):
    assert locations.within_bbox("LOC-AP-KUR-ADONI", 15.626, 77.272) is True
    assert locations.within_bbox("LOC-AP-KUR-ADONI", 15.60, 77.30) is True  # inside
    assert locations.within_bbox("LOC-AP-KUR-ADONI", 15.70, 77.27) is False  # north and outside
    assert locations.within_bbox("LOC-AP-KUR-ADONI", 15.63, 77.50) is False  # east of bounds
    assert locations.within_bbox("LOC-AP-KUR-ADONI", None, 77.27) is None
    assert locations.within_bbox("LOC-AP-KUR-ADONI", 15.63, None) is None
    assert locations.within_bbox("LOC-UNKNOWN", 15.63, 77.27) is None
    # The registered bbox matches the supplied archive metadata (west, south, east, north).
    entry = locations.require("LOC-AP-KUR-ADONI")
    assert entry["bbox"] == [77.2323701, 15.5861417, 77.3123701, 15.6661417]
    assert entry["pincodes"] == ["518301", "518302"]


def test_location_without_bbox_returns_none_for_bounds():
    registry = LocationRegistry([{"location_id": "LOC-X", "name": "Somewhere"}])
    assert registry.within_bbox("LOC-X", 10.0, 76.0) is None
    assert registry.get("LOC-X")["country"] == "India"
    with pytest.raises(RegistryError, match="Unknown location_id"):
        registry.require("LOC-Y")


def test_location_registry_rejects_duplicate_pincodes_and_aliases():
    with pytest.raises(RegistryError, match="Pincode 518301"):
        LocationRegistry([
            {"location_id": "LOC-A", "name": "Alpha", "pincodes": ["518301"]},
            {"location_id": "LOC-B", "name": "Beta", "pincodes": ["518301"]},
        ])
    with pytest.raises(RegistryError, match="maps to both"):
        LocationRegistry([
            {"location_id": "LOC-A", "name": "Adoni"},
            {"location_id": "LOC-B", "name": "Beta", "aliases": ["adoni"]},
        ])
    with pytest.raises(RegistryError, match="Duplicate location_id"):
        LocationRegistry([
            {"location_id": "LOC-A", "name": "Alpha"},
            {"location_id": "LOC-A", "name": "Again"},
        ])


def test_registries_load_from_json_files(tmp_path):
    (tmp_path / "departments.json").write_text(json.dumps({
        "departments": [{"department_id": "D1", "name": "One", "short_name": "O"}],
    }), encoding="utf-8")
    (tmp_path / "locations.json").write_text(json.dumps({
        "locations": [{"location_id": "L1", "name": "Place", "pincodes": ["500001"]}],
    }), encoding="utf-8")
    dept_registry = DepartmentRegistry.load(tmp_path / "departments.json")
    loc_registry = LocationRegistry.load(tmp_path / "locations.json")
    assert dept_registry.get("D1")["short_name"] == "O"
    assert loc_registry.resolve("place") == "L1"
    assert loc_registry.resolve_pincode("500001") == "L1"
