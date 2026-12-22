# CivicLens — Unified Data Collection & Integration Module

A demo-ready Python + Pandas + REST API module that collects civic datasets from
files and APIs, cleans and standardises them, links them through **reviewed
department and location IDs**, and exposes the result through a REST API and a
browser console.

> **Provenance first:** the bundled Adoni pilot data is an **OpenStreetMap sample**
> (ODbL 1.0), **not** an official government extract. Department and location
> links are reviewed dataset-level mappings, and the source supplies no update
> dates, so freshness is reported as `unknown`. The console says this on the
> overview page and the API repeats it in `/docs` and dataset notes.

![Overview console](screenshots/overview-1440.png)

More captures: [`screenshots/quality-1440.png`](screenshots/quality-1440.png),
[`screenshots/explorer-1440.png`](screenshots/explorer-1440.png),
[`screenshots/overview-full.png`](screenshots/overview-full.png).

---

## Quickstart

Requires Python 3.11+ (developed and tested on Python 3.14, Windows PowerShell).

```powershell
pip install -r requirements.txt

# 1. Import, clean, standardise, link, write SQLite + exports
python -m civiclens build

# 2. Start the API + console
python -m civiclens serve
```

Then open:

| URL | What it is |
| --- | --- |
| <http://127.0.0.1:8000/> | CivicLens integration console (overview, map, quality, records) |
| <http://127.0.0.1:8000/docs> | Interactive OpenAPI documentation |
| <http://127.0.0.1:8000/api/health> | Service and latest-run health check |

Alternative ASGI entry point: `uvicorn app:app --host 127.0.0.1 --port 8000`.

Other CLI commands:

```powershell
python -m civiclens status                    # summarise the latest build
python -m civiclens build --only adoni_roads  # rebuild one dataset
python -m civiclens build --quiet             # hide per-source warnings
python -m civiclens serve --reload --port 8010
```

A build replaces `data/processed/civiclens.db` atomically and refreshes every
export; API responses are sent with `Cache-Control: no-store` so a rebuild is
visible on the next page refresh.

---

## What the module does

```
config/ + data/raw/ + URLs + data.gov.in
        │
        ▼
loaders.py      CSV / XLSX / JSON / JSONL / GeoJSON / HTTP download with retries + cache
connectors.py   data.gov.in REST connector (pagination, retries, snapshot fallback)
        │
        ▼
pipeline.py     clean → standardise → validate → dedupe → quarantine → link → score
        │            normalize.py + registries.py
        ▼
store.py        SQLite (single source of truth for the API) + CSV/JSON/GeoJSON exports
        │
        ▼
api.py          FastAPI REST endpoints + headers + static console
web/            Dependency-free HTML/CSS/JS console (no build step)
```

### Project layout

| Path | Purpose |
| --- | --- |
| `civiclens/normalize.py` | Text, identifier, column, pincode, flexible-date, coordinate and number normalisation |
| `civiclens/loaders.py` | File and HTTP loaders for CSV, Excel (`.xlsx`/`.xlsm`), JSON, JSON Lines and GeoJSON |
| `civiclens/connectors.py` | `DataGovInConnector` for `api.data.gov.in` resources |
| `civiclens/registries.py` | Reviewed department and location registries (IDs, aliases, pincodes, bounding boxes) |
| `civiclens/pipeline.py` | `DataIntegrator` — the end-to-end build |
| `civiclens/store.py` | SQLite writer, export writer, read/query layer |
| `civiclens/api.py` | FastAPI app factory and endpoints |
| `civiclens/cli.py` | `build`, `status`, `serve` commands |
| `config/departments.json` | Six reviewed departments with aliases |
| `config/locations.json` | Adoni pilot location: aliases, pincodes, centre, bounding box |
| `config/sources.json` | Active reviewed sources (the three Adoni OSM files) |
| `config/sources.datagov.example.json` | Disabled template for a data.gov.in resource |
| `config/sources.upload.example.json` | Disabled template for an HTTP-hosted municipal file |
| `data/raw/adoni_datasets/` | Supplied OpenStreetMap sample (GeoJSON + CSV + `metadata.json`) |
| `data/processed/` | Built database and exports |
| `web/` | Console UI (`index.html`, `styles.css`, `app.js`) |
| `tests/` | 210 pytest tests |
| `screenshots/` | Verified UI captures at 1440px |

---

## Data model and join keys

Every clean record carries **two reviewed foreign keys**, so later CivicLens
modules (dashboard, map, quality, budgets, API) can join without guessing:

| Key | Example | Registry |
| --- | --- | --- |
| `department_id` | `DEP-PWD`, `DEP-HLT`, `DEP-EDU`, `DEP-MUN`, `DEP-WTR`, `DEP-FIN` | `config/departments.json` |
| `location_id` | `LOC-AP-KUR-ADONI` | `config/locations.json` |
| `record_id` | `adoni_hospitals:13260754781` | `dataset_id:source_record_id` |
| `source_record_id` | `13260754781` (OSM id) or `H-…` if generated | — |

Mappings are configured **per source, after review** — there is no fuzzy
matching of unknown departments or places. A source must name a registered
`department_id` and `location_id`; an unknown ID fails that source cleanly and
never guesses.

Canonical record fields:

`record_id`, `dataset_id`, `source_record_id`, `department_id`, `location_id`,
`name`, `category`, `address`, `pincode`, `latitude`, `longitude`, `status`,
`source_updated_at`, `start_date`, `end_date`, `source_created_at`,
`completeness_pct`, `flags`, `metrics`, `geometry`, `generated_id`, `ingested_at`,
`source_row_number`.

In SQLite geometry is stored as a JSON string; the API returns it parsed (a
GeoJSON geometry object or `null`). Source-specific attributes such as `phone`,
`lanes`, `surface` and `opening_hours` live in `metrics` and are also flattened
into CSV/JSON exports.

### Storage

SQLite (`data/processed/civiclens.db`) is used for a zero-config demo. The
schema, stable IDs and registry tables allow a later move to PostgreSQL without
changing the API contract. The database is written to a temporary file and
swapped in atomically.

---

## Adding data sources

All sources live in `config/sources.json`. Copy the relevant template from
`config/sources.datagov.example.json` or `config/sources.upload.example.json`.

### 1. Local CSV / Excel / JSON / GeoJSON

```json
{
  "dataset_id": "my_municipal_works",
  "title": "Municipal works register",
  "enabled": true,
  "path": "data/raw/my_municipal_works.xlsx",
  "source_format": "xlsx",
  "sheet_name": 0,
  "department_id": "DEP-MUN",
  "location_id": "LOC-AP-KUR-ADONI",
  "source_name": "Example Municipality",
  "license": "Verify on the portal",
  "update_frequency_days": 30,
  "id_strategy": "auto",
  "field_map": { "name": "work_name", "category": "work_type", "source_updated_at": "last_updated" },
  "required": ["category", "latitude", "longitude"],
  "recommended": ["name", "status"],
  "quality_fields": ["name", "category", "status", "source_updated_at", "latitude", "longitude"],
  "date_dayfirst": true
}
```

Then `python -m civiclens build --only my_municipal_works`.

### 2. HTTP-hosted municipal file

Use `"url": "https://…"` instead of `"path"`, with optional `source_format`
(inferred from the URL suffix if omitted). Downloads use bounded retries and
fall back to the last good copy in `data/raw/_cache/` if the live request fails.

### 3. data.gov.in REST resource

```json
{
  "dataset_id": "my_datagov_dataset",
  "title": "Example data.gov.in resource",
  "enabled": true,
  "connector": "data_gov_in",
  "resource_id": "REPLACE-WITH-RESOURCE-ID",
  "api_key_env": "DATA_GOV_IN_API_KEY",
  "page_size": 1000,
  "max_records": 50000,
  "update_frequency_days": 30,
  "department_id": "DEP-MUN",
  "location_id": "LOC-AP-KUR-ADONI",
  "source_updated_at": "2026-01-31",
  "field_map": { "source_record_id": "id", "name": "name", "category": "type", "latitude": "lat", "longitude": "lon" },
  "required": ["source_record_id", "category", "latitude", "longitude"],
  "quality_fields": ["name", "category", "latitude", "longitude"]
}
```

Set the key **in the process environment** — never in `config/sources.json`:

```powershell
$env:DATA_GOV_IN_API_KEY = "your-key-here"
python -m civiclens build --only my_datagov_dataset
```

`.env.example` documents the variable; the app does not auto-load `.env`
files, so export it in your shell or load it in your process manager.
A different variable name can be set with `api_key_env`.

Connector behaviour:

- sends `api-key`, `format=json`, `offset`, `limit`; follows pages until `total`
  is reached, a short page arrives, or `max_records` is hit;
- retries `429`/`5xx` with exponential backoff and respects `Retry-After`;
- guards against repeated pages and clamps `max_records`;
- never writes the key to URLs stored in the database, cache snapshots,
  warnings, error messages or reports (only the exception class is exposed);
- caches each complete fetch to `data/raw/_cache/api/datagov_<resource_id>.json`
  **without the key**, and uses that snapshot when a later live fetch fails or
  the key is missing (recording a visible warning).

> **Current demo status:** no live data.gov.in resource has been ingested —
> no key or resource ID was supplied for the pilot. Connector behaviour is
> covered by tests with mocked HTTP sessions only.

### Source configuration reference

| Key | Meaning |
| --- | --- |
| `dataset_id` | Stable slug `^[a-z][a-z0-9_]{1,79}$`; prefix of every `record_id` |
| `path` / `url` / `connector` + `resource_id` | Exactly one input |
| `source_format` | `csv`, `xlsx`, `xlsm`, `json`, `jsonl` or `geojson` (inferred from suffix when omitted) |
| `sheet_name` | Excel sheet name or index (default `0`) |
| `department_id`, `location_id` | Required reviewed registry IDs |
| `field_map` | Explicit canonical-field → raw-column map; authoritative when present |
| `required` | Fields that quarantine a row when missing/invalid |
| `recommended` | Missing values are reported as gaps, never quarantined |
| `quality_fields` | Fields averaged into completeness; explicit `[]` is rejected |
| `exclude_metrics` | Raw columns not to carry into `metrics` |
| `id_strategy` | `source` (default in examples), `hash`, or `auto` |
| `date_dayfirst` | Interpret ambiguous numeric dates day-first (default `true`, for India) |
| `update_frequency_days` | Expected refresh cycle used for freshness |
| `source_updated_at` | Optional dataset-level publish date if the file has no date column |
| `source_name`, `source_url`, `license`, `sector`, `notes` | Provenance shown in UI/API/exports |
| `cache_snapshot`, `page_size`, `max_records`, `timeout_seconds`, `max_retries`, `extra_params` | Connector/download tuning; `extra_params` may not override `api-key`, `format`, `offset`, `limit` |

---

## Cleaning, validation and quality rules

- **Text & identifiers:** trim and collapse whitespace; placeholder tokens
  (`""`, `-`, `--`, `N/A`, `NA`, `null`, `None`, `nan`, …) become missing;
  Excel `.0` suffixes are stripped from IDs, pincodes and coordinates.
- **Headers:** every header becomes lower `snake_case`; duplicates get `_2`, `_3` suffixes.
- **Categories:** slugified (`Community Health Centre` → `community_health_centre`).
- **Pincodes:** 6 digits (or 5 digits zero-padded); `518301`/`518302` are
  registered for Adoni. Invalid non-empty values are kept and flagged
  `invalid_pincode`.
- **Dates:** standardised to ISO `YYYY-MM-DD`. Accepts ISO timestamps, `DD/MM/YYYY`
  and `DD-MM-YYYY` (day-first by default, `date_dayfirst: false` for month-first),
  named months, `YYYYMMDD`, `YYYY-MM`, years and Excel serials. Unparseable
  values become `None` rather than being guessed; invalid ISO-like dates such as
  `2024-13-01` are never silently reinterpreted. Unparseable non-empty values
  are flagged
  `invalid_date:<field>`.
- **Coordinates:** parsed as finite numbers and range-checked (latitude
  −90..90, longitude −180..180). Non-numeric → `invalid_coordinate:<field>`;
  out-of-range → `coordinate_out_of_range:<field>`. Optional coordinates outside
  the registered bounding box are kept and flagged `outside_expected_bounds`.
- **Required fields:** missing/invalid required coordinates or dates, or any
  missing `required` field, send the row to **quarantine** with reasons, the
  original raw payload and the source row number (`2`-based for CSV/Excel,
  `1`-based otherwise). Quarantined rows never enter `records`.
- **Duplicates:** rows are grouped by record ID. Exact duplicates are dropped;
  conflicting rows sharing an ID keep the **most complete** row and the dataset
  records how many conflicts occurred. `id_strategy: "hash"` derives a stable
  `H-…` ID from row content; `"auto"` uses the source ID when present and hashes
  otherwise.
- **Completeness:** percentage of `quality_fields` filled per record; dataset
  completeness is the mean of clean records. Fields below 80% are listed as
  gaps (`complete` ≥ 80, `partial` ≥ 50, `sparse` < 50).
- **Freshness:** uses the configured `source_updated_at` or the latest clean
  record date against `update_frequency_days` → `fresh`, `overdue`, or
  `unknown` (explicit warning when no date is supplied).
- **GeoJSON:** geometry is retained for every feature. Points give
  `latitude`/`longitude`; LineString/MultiLineString give start/mid/end
  coordinates, with the mid-point used for the map join and a warning that
  geometry is retained in full. Polygons are kept without invented coordinates.
- **CSV exports:** UTF-8 with BOM; values starting with `=`, `+`, `-`, `@`, tab
  or carriage return are prefixed with `'` to neutralise spreadsheet formula
  injection (the stored/API values remain unchanged).
- **Failure isolation:** a bad source is recorded as `status: "failed"` with a
  sanitised error and warning; healthy sources still build. The CLI exits `1`
  when any selected source failed.
- **Registries:** duplicate IDs, duplicate pincodes and alias collisions are
  rejected at load time (`RegistryError`). Unknown aliases resolve to `None`.

---

## REST API

Base URL `http://127.0.0.1:8000`. Full schema at `/docs`.

| Method & path | Description |
| --- | --- |
| `GET /api/health` | Status, version, latest run ID, record count |
| `GET /api/overview` | KPIs, datasets with quality summary, departments, freshness counts |
| `GET /api/departments` | All reviewed departments with record counts and aliases |
| `GET /api/departments/{department_id}` | Department profile: datasets, locations, categories |
| `GET /api/locations` | Reviewed locations with bounds, pincodes and counts |
| `GET /api/locations/{location_id}` | Single location |
| `GET /api/locations/{location_id}/profile` | Joined view: departments, datasets, categories |
| `GET /api/datasets?department_id=&location_id=` | Datasets with quality, freshness and provenance |
| `GET /api/datasets/{dataset_id}` | Full dataset detail including per-field stats and warnings |
| `GET /api/map?location_id=` | All linked records with geometry (roads simplified to ≤ 14 vertices) |
| `GET /api/records?dataset_id=&department_id=&location_id=&category=&q=&limit=&offset=` | Paginated record explorer; `q` searches name/category/address/IDs (LIKE wildcards escaped); `limit` 1–500 |
| `GET /api/records/{record_id}` | Full detail for one record (`dataset:source_id`) |
| `GET /api/quality` | Quality summary, per-dataset fields, top gaps, alerts, quarantined sample |
| `GET /api/rejected?dataset_id=&limit=&offset=` | Quarantined rows with reasons and raw payload |
| `GET /api/export/records.csv` | Filtered CSV (same filters as `/api/records`, no paging); `X-Record-Count` header |
| `GET /api/export/records.json` | `{count, exported_at, records}` for the same filters |
| `GET /api/export/geojson/{dataset_id}.geojson` | GeoJSON FeatureCollection of one dataset |
| `GET /` and `GET /static/*` | Console UI and assets |
| `GET /docs`, `GET /openapi.json` | API docs and schema |

Unknown departments, datasets, locations, records or GeoJSON dataset names return
`404`; invalid query parameters return `422`; a missing/unbuilt database returns
`503` with a hint to run `python -m civiclens build`. Responses carry
`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: strict-origin-when-cross-origin`; `/api/*` is `no-store`.

### Build exports (`data/processed/`)

| File | Contents |
| --- | --- |
| `civiclens.db` | SQLite database (latest complete run) |
| `records.csv` / `records.json` | All clean records with canonical + metric columns |
| `rejected_records.csv` | Quarantined rows (dataset, row number, reasons, raw JSON) |
| `field_completeness.csv` | Per-dataset, per-field fill rates and status |
| `dataset_summary.csv` | One row per dataset with counts, completeness, freshness |
| `integration_report.json` | Machine-readable run report (schema version `1.0`) |
| `geojson/<dataset_id>.geojson` | Clean export retaining original full geometry |

---

## Console UI

A single-page, dependency-free console served by FastAPI at `/`:

- **Overview:** KPI cards, dataset cards, freshness and provenance, an SVG map
  of Adoni (pan/zoom, layer toggles, hover cards, click-through to record details,
  records outside the registered bounds called out), department cards and the
  integration funnel.
- **Data quality:** completeness tiles, per-dataset field tables, alerts, the
  weakest fields and the quarantine panel.
- **Record explorer:** debounced search, dataset/department/category filters,
  pagination, record drawer with full attributes, metrics, flags and geometry,
  copy-JSON, and filtered CSV/JSON exports.
- Tabs are deep-linkable (`#overview`, `#quality`, `#explorer`) and the UI
  clearly separates "available" fields from "missing" gaps.

All API-supplied text is escaped before rendering and URLs are validated. The UI
is verified in headless Chrome at 1440px; at narrow widths the explorer table
scrolls inside its own container.

---

## Current Adoni pilot results

Built from the supplied `adoni_datasets.zip` OpenStreetMap sample
(`data/raw/adoni_datasets/`):

| Dataset | Department | Location | Records | Completeness | Source date / freshness |
| --- | --- | --- | ---: | ---: | --- |
| `adoni_roads` | `DEP-PWD` | `LOC-AP-KUR-ADONI` | 2,101 | 28.35% | not supplied / `unknown` |
| `adoni_hospitals` | `DEP-HLT` | `LOC-AP-KUR-ADONI` | 40 | 42.71% | not supplied / `unknown` |
| `adoni_schools` | `DEP-EDU` | `LOC-AP-KUR-ADONI` | 12 | 36.67% | not supplied / `unknown` |
| **Total** | 3 active departments | 1 location | **2,153** | **28.66%** | 3 datasets unknown |

- Raw records 2,153 → clean records 2,153; duplicates removed 0; quarantined 0.
- 33 tracked quality fields: 22 below 80% (1 partial, 21 sparse), 11 complete.
- 12 road features fall outside the archive's own bounding box; they are kept
  for transparency and flagged `outside_expected_bounds`.
- 4 schools/colleges have no name in the source; `name` is recommended rather
  than required for that dataset, so they are retained and reported as a gap.
- 2,046 road features have no name (road class is the required category).
- Road categories include OSM variants `service` and `services`; both are kept
  as separate slugs because no category thesaurus merge has been reviewed.
- 40 hospitals and 12 schools have Point geometry; 2,101 roads have LineString
  geometry retained in full, with a mid-point coordinate used for map joins.

### Provenance and limitations

- **This is not official government data.** The three datasets are
  OpenStreetMap contributions (© OpenStreetMap contributors, ODbL 1.0) supplied
  as a hackathon sample; dataset titles, notes and the console banner state this.
- **No official attributes should be inferred.** Absence of a field means the
  field was not present in the source, not that the facility lacks it.
- **Freshness is unknown.** The archive contains no publish/update date;
  `source_updated_at` is `null`, `freshness_status` is `unknown`, and the
  quality view raises an explicit alert instead of inventing a date.
- **Mappings are dataset-level and reviewed.** `PWD`/`Health`/`Education` are
  the CivicLens department registry entries chosen for roads, health facilities
  and educational facilities; they do not imply endorsement or ownership by
  those departments.
- **The bounding box is the archive's metadata box.** A small number of road
  geometries extend beyond it; they are flagged rather than dropped.
- **No live data.gov.in ingestion.** The REST connector is implemented and
  tested with mocked responses; enabling an official resource requires a real
  `resource_id`, an API key in the environment, and a review of its field map,
  licence and update cycle.
- **Pilot scope is one town (Adoni, Kurnool district, Andhra Pradesh).** Other
  departments in the registry (Municipal Administration, Water Resources,
  Finance & Budget) have zero records until their sources are onboarded.

---

## Tests

```powershell
python -m pytest
```

210 tests cover:

- `tests/test_normalize.py` — missing tokens, text/ID/column cleanup, categories,
  pincodes, flexible dates (including invalid ISO-like dates and Excel serials),
  column lookup, numbers, coordinate bounds.
- `tests/test_loaders.py` — CSV encodings/delimiters/headers, Excel sheets and
  errors, JSON envelopes, JSON Lines, GeoJSON flattening and geometry, HTTP
  download retries, cache fallback and URL validation.
- `tests/test_connectors.py` — pagination, `max_records`, configuration guards,
  env/API keys, retries and `Retry-After`, sanitised errors, repeated-page guard,
  snapshot write/fallback/corruption.
- `tests/test_registries.py` — alias resolution, no guessing for unknown values,
  pincodes, bounding boxes, collision/duplicate validation.
- `tests/test_pipeline.py` — end-to-end cleaning, dedupe/conflicts, quarantine,
  date/pincode/coordinate flags, bounds, freshness, ID strategies, GeoJSON
  geometry, Excel round-trip, failure isolation, `--only`/disabled handling,
  mocked data.gov.in ingestion with key hygiene, and the bundled Adoni build.
- `tests/test_api.py` — every endpoint against a freshly built Adoni database,
  filters/search/pagination, exports (CSV/JSON/GeoJSON), CSV formula
  neutralisation, validation errors, 404s, headers, static UI, OpenAPI schema
  and the missing-database `503`.

Tests never call the live internet and never use a real API key; the Adoni build
is run once per session into a temporary directory.

---

## Design notes

- **Why GeoJSON is the demo source of truth:** it carries geometry needed by the
  map while still containing attributes; the CSV/Excel/JSON loaders are supported
  and tested separately. The supplied per-dataset CSV copies are not loaded to
  avoid duplicating the same features.
- **Why dataset-level mapping:** the supplied files have no department or
  location columns. Guessing from names would be unreliable; reviewed mappings
  in `config/sources.json` are explicit and visible in the UI/API.
- **Why SQLite:** zero-configuration demo that can be replaced by PostgreSQL
  later; all access goes through `CivicLensStore`.
- **Dependency set:** `pandas`, `openpyxl`, `fastapi`, `uvicorn[standard]`,
  `requests`, `httpx` (tests), `pytest`.
