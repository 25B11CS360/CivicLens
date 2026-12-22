"""REST API connector for data.gov.in resources with pagination and snapshot fallback."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

DEFAULT_BASE_URL = "https://api.data.gov.in/resource"
USER_AGENT = "CivicLens-Data-Integration/1.0"
RESOURCE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")


class ConnectorError(RuntimeError):
    """Connector failure with a message that never contains the API key."""


@dataclass
class FetchResult:
    records: list[dict[str, Any]]
    pages: int
    total: int
    cached: bool = False
    source_url: str = ""
    snapshot_path: str | None = None
    warnings: list[str] = field(default_factory=list)


class DataGovInConnector:
    """Collect records from `https://api.data.gov.in/resource/{resource_id}`.

    The API key is sent as a query parameter (as required by data.gov.in), never
    printed, logged or written to cache. Pagination follows offset/limit with
    duplicate-page and total-count guards. On failure, the latest complete
    snapshot for the resource is used if one exists.
    """

    def __init__(
        self,
        resource_id: str,
        api_key: str | None = None,
        api_key_env: str = "DATA_GOV_IN_API_KEY",
        base_url: str = DEFAULT_BASE_URL,
        page_size: int = 1000,
        max_records: int | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        extra_params: dict[str, Any] | None = None,
        cache_dir: str | Path | None = None,
        session: requests.Session | None = None,
        sleep=time.sleep,
    ) -> None:
        if not RESOURCE_ID_PATTERN.fullmatch(str(resource_id or "")):
            raise ConnectorError("Invalid data.gov.in resource_id")
        if not 1 <= int(page_size) <= 1000:
            raise ConnectorError("page_size for data.gov.in must be between 1 and 1000")
        if not str(base_url).startswith(("https://", "http://")):
            raise ConnectorError("base_url must be an http(s) URL")
        self.resource_id = str(resource_id)
        self.api_key_env = api_key_env
        self._api_key = api_key if api_key is not None else os.getenv(api_key_env)
        self.base_url = str(base_url).rstrip("/")
        self.page_size = int(page_size)
        self.max_records = int(max_records) if max_records is not None else None
        if self.max_records is not None and self.max_records < 1:
            raise ConnectorError("max_records must be positive when set")
        self.timeout_seconds = float(timeout_seconds)
        self.max_retries = max(1, int(max_retries))
        self.extra_params = dict(extra_params or {})
        reserved = {"api-key", "format", "offset", "limit"}
        clashes = sorted(key for key in self.extra_params if str(key).lower() in reserved)
        if clashes:
            raise ConnectorError(f"extra_params must not override reserved parameter(s): {', '.join(clashes)}")
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.session = session
        self.sleep = sleep

    @property
    def source_url(self) -> str:
        return f"{self.base_url}/{quote(self.resource_id, safe='')}"

    @property
    def snapshot_path(self) -> Path | None:
        if self.cache_dir is None:
            return None
        return self.cache_dir / f"datagov_{self.resource_id}.json"

    def _api_key_value(self) -> str:
        key = (self._api_key or "").strip()
        if not key:
            raise ConnectorError(
                f"Missing data.gov.in API key. Set {self.api_key_env} (see .env.example); "
                "the key is never stored in source configuration."
            )
        return key

    def _get_json(self, params: dict[str, Any]) -> dict[str, Any]:
        own_session = self.session is None
        http = self.session or requests.Session()
        last_status: int | None = None
        try:
            for attempt in range(self.max_retries):
                delay = 0.5 * (2 ** attempt)
                try:
                    response = http.get(self.source_url, params=params, timeout=self.timeout_seconds,
                                        headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
                    if response.status_code == 429 or response.status_code >= 500:
                        last_status = response.status_code
                        retry_after = response.headers.get("Retry-After")
                        if retry_after and str(retry_after).replace(".", "", 1).isdigit():
                            delay = min(float(retry_after), 10.0)
                        if attempt + 1 < self.max_retries:
                            self.sleep(delay)
                            continue
                        raise ConnectorError(f"data.gov.in returned HTTP {response.status_code} after {self.max_retries} attempt(s)")
                    if response.status_code >= 400:
                        # Do not include the request URL: it contains the API key.
                        raise ConnectorError(f"data.gov.in returned HTTP {response.status_code} for resource {self.resource_id}")
                    try:
                        payload = response.json()
                    except ValueError as exc:
                        raise ConnectorError("data.gov.in returned a non-JSON response") from exc
                    if not isinstance(payload, dict):
                        raise ConnectorError("data.gov.in returned an unexpected JSON payload")
                    return payload
                except ConnectorError:
                    raise
                except requests.RequestException as exc:
                    # Only expose the exception class; request URLs can contain the API key.
                    if attempt + 1 < self.max_retries:
                        self.sleep(delay)
                        continue
                    raise ConnectorError(
                        f"data.gov.in request failed ({type(exc).__name__}) after {self.max_retries} attempt(s)"
                    ) from None
            raise ConnectorError(f"data.gov.in request failed (HTTP {last_status})")
        finally:
            if own_session:
                http.close()

    def _read_snapshot(self) -> list[dict[str, Any]] | None:
        path = self.snapshot_path
        if path is None or not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            records = payload.get("records")
            if isinstance(records, list):
                return [r for r in records if isinstance(r, dict)]
        except (OSError, json.JSONDecodeError, AttributeError):
            return None
        return None

    def _write_snapshot(self, records: list[dict[str, Any]], total: int, pages: int) -> None:
        path = self.snapshot_path
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "resource_id": self.resource_id,
            "source_url": self.source_url,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "total": total,
            "pages": pages,
            "records": records,
        }
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)

    def _fetch_live(self) -> FetchResult:
        key = self._api_key_value()
        collected: list[dict[str, Any]] = []
        offset = 0
        pages = 0
        total = 0
        seen_page_signatures: set[str] = set()
        hard_page_guard = 10_000

        while pages < hard_page_guard:
            remaining = None if self.max_records is None else self.max_records - len(collected)
            if remaining is not None and remaining <= 0:
                break
            limit = self.page_size if remaining is None else min(self.page_size, remaining)
            params: dict[str, Any] = {
                "api-key": key,
                "format": "json",
                "offset": offset,
                "limit": limit,
            }
            for extra_key, extra_value in self.extra_params.items():
                if extra_value is not None:
                    params[str(extra_key)] = extra_value

            payload = self._get_json(params)
            pages += 1
            raw_records = payload.get("records")
            if not isinstance(raw_records, list):
                raise ConnectorError("data.gov.in response has no 'records' list")
            records = [record for record in raw_records if isinstance(record, dict)]
            try:
                total = int(payload.get("total", total) or total)
            except (TypeError, ValueError):
                total = total

            if not records:
                break
            signature = f"{len(records)}:" + json.dumps(records[0], sort_keys=True, default=str)
            if signature in seen_page_signatures:
                raise ConnectorError("data.gov.in pagination returned a repeated page; stopped to avoid duplicates")
            seen_page_signatures.add(signature)
            collected.extend(records)
            offset += len(raw_records)
            if self.max_records is not None and len(collected) >= self.max_records:
                collected = collected[: self.max_records]
                break
            if len(raw_records) < limit:
                break
            if total and len(collected) >= total:
                break

        self._write_snapshot(collected, total or len(collected), pages)
        return FetchResult(
            records=collected,
            pages=pages,
            total=total or len(collected),
            cached=False,
            source_url=self.source_url,
            snapshot_path=str(self.snapshot_path) if self.snapshot_path else None,
        )

    def fetch(self) -> FetchResult:
        """Fetch all pages, falling back to the last complete snapshot on failure."""
        try:
            return self._fetch_live()
        except ConnectorError as exc:
            cached = self._read_snapshot()
            if cached is None:
                raise
            if self.max_records is not None:
                cached = cached[: self.max_records]
            return FetchResult(
                records=cached,
                pages=0,
                total=len(cached),
                cached=True,
                source_url=self.source_url,
                snapshot_path=str(self.snapshot_path) if self.snapshot_path else None,
                warnings=[f"Live data.gov.in fetch failed ({exc}); used the last complete cached snapshot."],
            )
