"""Shared fixtures for the CivicLens test-suite."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from civiclens.pipeline import DataIntegrator  # noqa: E402
from civiclens.registries import DepartmentRegistry, LocationRegistry  # noqa: E402


@pytest.fixture(scope="session")
def project_root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def departments(project_root: Path) -> DepartmentRegistry:
    return DepartmentRegistry.load(project_root / "config" / "departments.json")


@pytest.fixture(scope="session")
def locations(project_root: Path) -> LocationRegistry:
    return LocationRegistry.load(project_root / "config" / "locations.json")


@pytest.fixture(scope="session")
def demo_run(tmp_path_factory, project_root: Path) -> dict:
    """Build the supplied Adoni pilot data into an isolated temp directory once per session."""
    out = tmp_path_factory.mktemp("civiclens_demo")
    integrator = DataIntegrator.from_config(
        root=project_root,
        config_dir="config",
        today=datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc),
        db_path=out / "civiclens.db",
        export_dir=out / "exports",
    )
    run = integrator.run()
    return {"run": run, "db": out / "civiclens.db", "exports": out / "exports"}


@pytest.fixture(scope="session")
def client(demo_run):
    from fastapi.testclient import TestClient

    from civiclens.api import create_app

    with TestClient(create_app(demo_run["db"])) as test_client:
        yield test_client
