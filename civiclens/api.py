"""FastAPI service and REST endpoints for the integrated CivicLens data layer."""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .store import CivicLensStore, StoreError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
DEFAULT_DB = PROJECT_ROOT / "data" / "processed" / "civiclens.db"


def _csv_safe(value: Any) -> Any:
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + value
    return value


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_app(db_path: str | Path | None = None) -> FastAPI:
    selected_db = db_path or os.getenv("CIVICLENS_DB") or DEFAULT_DB
    store = CivicLensStore(selected_db)

    app = FastAPI(
        title="CivicLens Data Integration API",
        version=__version__,
        description=(
            "Unified data collection and integration module for CivicLens. "
            "Records are joined by reviewed department and location IDs and retain full provenance. "
            "Supplied Adoni records are an OpenStreetMap sample, not official government statistics."
        ),
        docs_url="/docs",
        redoc_url=None,
    )
    app.state.store = store
    app.state.db_path = str(selected_db)

    @app.exception_handler(StoreError)
    async def store_error_handler(_: Request, exc: StoreError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # Rebuilds replace the SQLite database in place, so API data and the shell must
        # never be served from a stale browser cache. Static files revalidate via ETag.
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        index_file = WEB_DIR / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Dashboard UI is not installed")
        return FileResponse(index_file, media_type="text/html; charset=utf-8")

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, Any]:
        run = store.latest_run()
        if run is None:
            raise StoreError("The database has no completed integration run. Run: python -m civiclens build")
        return {"status": "ok", "version": __version__, "run_id": run["run_id"],
                "finished_at": run["finished_at"], "records": store.overview()["kpis"]["records"],
                "database": Path(store.db_path).name}

    @app.get("/api/overview", tags=["integration"])
    def overview() -> dict[str, Any]:
        return store.overview()

    @app.get("/api/departments", tags=["master data"])
    def departments() -> dict[str, Any]:
        return store.list_departments()

    @app.get("/api/departments/{department_id}", tags=["master data"])
    def department_detail(department_id: str) -> dict[str, Any]:
        detail = store.department_detail(department_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=f"Department '{department_id}' not found")
        return detail

    @app.get("/api/locations", tags=["master data"])
    def locations() -> dict[str, Any]:
        return store.list_locations()

    @app.get("/api/locations/{location_id}", tags=["master data"])
    def location_detail(location_id: str) -> dict[str, Any]:
        location = next((item for item in store.list_locations()["items"] if item["location_id"] == location_id), None)
        if location is None:
            raise HTTPException(status_code=404, detail=f"Location '{location_id}' not found")
        return location

    @app.get("/api/locations/{location_id}/profile", tags=["integration"])
    def location_profile(location_id: str) -> dict[str, Any]:
        profile = store.location_profile(location_id)
        if profile is None:
            raise HTTPException(status_code=404, detail=f"Location '{location_id}' not found")
        return profile

    @app.get("/api/datasets", tags=["datasets"])
    def datasets(
        department_id: str | None = Query(default=None, max_length=80),
        location_id: str | None = Query(default=None, max_length=80),
    ) -> dict[str, Any]:
        return store.list_datasets(department_id=department_id, location_id=location_id)

    @app.get("/api/datasets/{dataset_id}", tags=["datasets"])
    def dataset_detail(dataset_id: str) -> dict[str, Any]:
        dataset = store.get_dataset(dataset_id)
        if dataset is None:
            raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found")
        return dataset

    @app.get("/api/map", tags=["integration"])
    def map_records(location_id: str | None = Query(default=None, max_length=80)) -> dict[str, Any]:
        data = store.map_data(location_id=location_id)
        if data is None:
            raise HTTPException(status_code=404, detail="Location not found")
        return data

    @app.get("/api/records", tags=["records"])
    def records(
        dataset_id: str | None = Query(default=None, max_length=80),
        department_id: str | None = Query(default=None, max_length=80),
        location_id: str | None = Query(default=None, max_length=80),
        category: str | None = Query(default=None, max_length=120),
        q: str | None = Query(default=None, max_length=120),
        limit: int = Query(default=50, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        return store.list_records(
            dataset_id=dataset_id, department_id=department_id, location_id=location_id,
            category=category, q=q, limit=limit, offset=offset,
        )

    # Fixed export routes are declared before the dynamic record route.
    @app.get("/api/export/records.csv", tags=["exports"])
    def export_records_csv(
        dataset_id: str | None = Query(default=None, max_length=80),
        department_id: str | None = Query(default=None, max_length=80),
        location_id: str | None = Query(default=None, max_length=80),
        category: str | None = Query(default=None, max_length=120),
        q: str | None = Query(default=None, max_length=120),
    ) -> Response:
        items = store.export_records(dataset_id=dataset_id, department_id=department_id, location_id=location_id,
                                     category=category, q=q)
        canonical = [
            "record_id", "dataset_id", "source_record_id", "department_id", "location_id", "name",
            "category", "address", "pincode", "latitude", "longitude", "status", "source_updated_at",
            "start_date", "end_date", "completeness_pct", "flags", "generated_id", "ingested_at",
        ]
        metric_columns: list[str] = []
        seen: set[str] = set()
        for item in items:
            for key in item["metrics"]:
                if key not in seen:
                    seen.add(key)
                    metric_columns.append(key)
        buffer = io.StringIO()
        buffer.write("\ufeff")
        writer = csv.writer(buffer)
        writer.writerow(canonical + metric_columns)
        for item in items:
            row = [
                item["record_id"], item["dataset_id"], item["source_record_id"], item["department_id"],
                item["location_id"], item["name"], item["category"], item["address"], item["pincode"],
                item["latitude"], item["longitude"], item["status"], item["source_updated_at"],
                item["start_date"], item["end_date"], item["completeness_pct"], ";".join(item["flags"]),
                item["generated_id"], item["ingested_at"],
                *[item["metrics"].get(column) for column in metric_columns],
            ]
            writer.writerow([_csv_safe(value) for value in row])
        return Response(
            content=buffer.getvalue().encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="civiclens_records.csv"',
                     "X-Record-Count": str(len(items))},
        )

    @app.get("/api/export/records.json", tags=["exports"])
    def export_records_json(
        dataset_id: str | None = Query(default=None, max_length=80),
        department_id: str | None = Query(default=None, max_length=80),
        location_id: str | None = Query(default=None, max_length=80),
        category: str | None = Query(default=None, max_length=120),
        q: str | None = Query(default=None, max_length=120),
    ) -> Response:
        items = store.export_records(dataset_id=dataset_id, department_id=department_id, location_id=location_id,
                                     category=category, q=q)
        payload = {"count": len(items), "exported_at": _now(), "records": items}
        return Response(
            content=json.dumps(payload, ensure_ascii=False),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="civiclens_records.json"'},
        )

    @app.get("/api/export/geojson/{dataset_id}.geojson", tags=["exports"])
    def export_geojson(dataset_id: str) -> Response:
        if store.get_dataset(dataset_id) is None:
            raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found")
        items = store.export_records(dataset_id=dataset_id)
        features = []
        for item in items:
            if not item["geometry"]:
                continue
            features.append({
                "type": "Feature", "id": item["record_id"], "geometry": item["geometry"],
                "properties": {
                    key: item[key] for key in (
                        "record_id", "source_record_id", "dataset_id", "department_id", "location_id",
                        "name", "category", "address", "pincode", "latitude", "longitude", "status",
                        "source_updated_at", "completeness_pct", "flags", "metrics",
                    )
                },
            })
        collection = {"type": "FeatureCollection", "name": dataset_id, "features": features}
        return Response(
            content=json.dumps(collection, ensure_ascii=False),
            media_type="application/geo+json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{dataset_id}.geojson"'},
        )

    @app.get("/api/records/{record_id}", tags=["records"])
    def record_detail(record_id: str) -> dict[str, Any]:
        record = store.get_record(record_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Record '{record_id}' not found")
        return record

    @app.get("/api/quality", tags=["quality"])
    def quality() -> dict[str, Any]:
        return store.quality_report()

    @app.get("/api/rejected", tags=["quality"])
    def rejected(
        dataset_id: str | None = Query(default=None, max_length=80),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        return store.rejected_records(dataset_id=dataset_id, limit=limit, offset=offset)

    return app


app = create_app()
