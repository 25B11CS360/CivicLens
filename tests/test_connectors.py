"""Tests for the data.gov.in REST connector: pagination, guards, retries, caching and key hygiene."""

from __future__ import annotations

import json

import pytest
import requests

from civiclens.connectors import ConnectorError, DataGovInConnector

KEY = "SUPER-SECRET-KEY-123"
BASE = "https://api.data.gov.in/resource"


class FakeResponse:
    def __init__(self, status_code: int = 200, payload=None, headers: dict | None = None, json_error: bool = False):
        self.status_code = status_code
        self._payload = payload
        self._json_error = json_error
        self.headers = headers or {}

    def json(self):
        if self._json_error:
            raise ValueError("not json")
        return self._payload


class RoutingSession:
    """Session that answers by inspecting the request parameters."""

    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict] = []

    def get(self, url, params=None, timeout=None, headers=None):
        call = {"url": url, "params": dict(params or {}), "timeout": timeout, "headers": headers or {}}
        self.calls.append(call)
        result = self.handler(call, len(self.calls))
        if isinstance(result, Exception):
            raise result
        return result


def make_connector(session, **overrides) -> DataGovInConnector:
    options = {
        "resource_id": "abc-123",
        "api_key": KEY,
        "page_size": 2,
        "max_retries": 3,
        "session": session,
        "sleep": lambda _: None,
    }
    options.update(overrides)
    return DataGovInConnector(**options)


def paged_handler(pages: dict[int, dict]):
    def handler(call, _):
        offset = int(call["params"]["offset"])
        return FakeResponse(200, pages[offset])
    return handler


# ------------------------------------------------------------------ happy paths
def test_paginates_until_total_is_reached():
    session = RoutingSession(paged_handler({
        0: {"total": "3", "records": [{"id": "1"}, {"id": "2"}]},
        2: {"total": "3", "records": [{"id": "3"}]},
    }))
    result = make_connector(session).fetch()
    assert [record["id"] for record in result.records] == ["1", "2", "3"]
    assert (result.pages, result.total, result.cached) == (2, 3, False)
    assert result.source_url == f"{BASE}/abc-123"  # the key is never part of the URL
    assert KEY not in result.source_url
    first, second = session.calls
    assert first["url"] == f"{BASE}/abc-123"
    assert first["params"] == {"api-key": KEY, "format": "json", "offset": 0, "limit": 2}
    assert second["params"]["offset"] == 2 and second["params"]["limit"] == 2
    assert first["headers"]["Accept"] == "application/json"
    assert first["timeout"] == 30.0


def test_stops_when_total_reached_even_if_page_is_full():
    session = RoutingSession(paged_handler({
        0: {"total": 2, "records": [{"id": "1"}, {"id": "2"}]},
        2: {"total": 2, "records": [{"id": "3"}]},
    }))
    result = make_connector(session).fetch()
    assert len(result.records) == 2
    assert len(session.calls) == 1


def test_stops_on_short_page_without_total():
    session = RoutingSession(paged_handler({
        0: {"records": [{"id": "1"}, {"id": "2"}]},
        2: {"records": [{"id": "3"}]},
    }))
    result = make_connector(session).fetch()
    assert [record["id"] for record in result.records] == ["1", "2", "3"]
    assert result.total == 3


def test_max_records_limits_the_last_page_request():
    session = RoutingSession(paged_handler({
        0: {"total": "10", "records": [{"id": "1"}, {"id": "2"}]},
        2: {"total": "10", "records": [{"id": "3"}, {"id": "4"}]},
    }))
    result = make_connector(session, max_records=3).fetch()
    assert [record["id"] for record in result.records] == ["1", "2", "3"]
    assert [call["params"]["limit"] for call in session.calls] == [2, 1]
    assert [call["params"]["offset"] for call in session.calls] == [0, 2]


def test_first_page_empty_returns_empty_result():
    session = RoutingSession(paged_handler({0: {"total": 0, "records": []}}))
    result = make_connector(session).fetch()
    assert result.records == [] and result.pages == 1 and result.total == 0


def test_extra_params_are_sent_but_cannot_override_reserved_keys():
    session = RoutingSession(paged_handler({0: {"total": 1, "records": [{"id": "1"}]}}))
    connector = make_connector(session, extra_params={"filters[state]": "Andhra Pradesh", "ignored": None})
    connector.fetch()
    params = session.calls[0]["params"]
    assert params["filters[state]"] == "Andhra Pradesh"
    assert "ignored" not in params
    for reserved in ("api-key", "format", "offset", "limit"):
        with pytest.raises(ConnectorError, match="reserved"):
            make_connector(session, extra_params={reserved: "x"})


# ------------------------------------------------------------------ configuration validation
@pytest.mark.parametrize("resource_id", ["", "../etc/passwd", "abc/def", "abc?x=1", " abc", "a" * 201, "x" * 200 + "!"])
def test_invalid_resource_ids_are_rejected(resource_id):
    with pytest.raises(ConnectorError, match="Invalid data.gov.in resource_id"):
        DataGovInConnector(resource_id, api_key=KEY)


@pytest.mark.parametrize("resource_id", ["abc-123", "9ef84268-d588-465a-a308-a864a43d0070", "a.b_c-1"])
def test_valid_resource_ids_are_accepted(resource_id):
    assert DataGovInConnector(resource_id, api_key=KEY).resource_id == resource_id


def test_configuration_bounds():
    with pytest.raises(ConnectorError, match="page_size"):
        DataGovInConnector("abc-123", api_key=KEY, page_size=0)
    with pytest.raises(ConnectorError, match="page_size"):
        DataGovInConnector("abc-123", api_key=KEY, page_size=1001)
    with pytest.raises(ConnectorError, match="max_records"):
        DataGovInConnector("abc-123", api_key=KEY, max_records=0)
    with pytest.raises(ConnectorError, match="base_url"):
        DataGovInConnector("abc-123", api_key=KEY, base_url="ftp://api.data.gov.in/resource")


# ------------------------------------------------------------------ API key handling
def test_missing_api_key_fails_before_any_request(monkeypatch):
    monkeypatch.delenv("DATA_GOV_IN_API_KEY", raising=False)
    session = RoutingSession(paged_handler({0: {"records": []}}))
    connector = DataGovInConnector("abc-123", session=session)
    with pytest.raises(ConnectorError, match="DATA_GOV_IN_API_KEY"):
        connector.fetch()
    assert session.calls == []


def test_api_key_can_come_from_a_custom_environment_variable(monkeypatch):
    monkeypatch.delenv("DATA_GOV_IN_API_KEY", raising=False)
    monkeypatch.setenv("MY_DATA_KEY", KEY)
    session = RoutingSession(paged_handler({0: {"total": 1, "records": [{"id": "1"}]}}))
    connector = DataGovInConnector("abc-123", api_key_env="MY_DATA_KEY", session=session)
    connector.fetch()
    assert session.calls[0]["params"]["api-key"] == KEY


def test_explicit_api_key_wins_over_environment(monkeypatch):
    monkeypatch.setenv("DATA_GOV_IN_API_KEY", "ENV-KEY")
    session = RoutingSession(paged_handler({0: {"total": 1, "records": [{"id": "1"}]}}))
    make_connector(session, api_key="EXPLICIT-KEY").fetch()
    assert session.calls[0]["params"]["api-key"] == "EXPLICIT-KEY"


# ------------------------------------------------------------------ retries and sanitised errors
def test_retries_server_errors_then_succeeds():
    def handler(call, attempt):
        if attempt == 1:
            return FakeResponse(500)
        return FakeResponse(200, {"total": 1, "records": [{"id": "1"}]})

    sleeps: list[float] = []
    session = RoutingSession(handler)
    result = make_connector(session, sleep=sleeps.append).fetch()
    assert [record["id"] for record in result.records] == ["1"]
    assert result.pages == 1
    assert len(session.calls) == 2
    assert sleeps == [0.5]


def test_retry_after_header_is_respected_and_capped():
    def handler(call, attempt):
        if attempt == 1:
            return FakeResponse(429, headers={"Retry-After": "30"})
        return FakeResponse(200, {"total": 1, "records": [{"id": "1"}]})

    sleeps: list[float] = []
    make_connector(RoutingSession(handler), sleep=sleeps.append).fetch()
    assert sleeps == [10.0]


def test_exhausted_server_errors_raise_sanitised_error():
    sleeps: list[float] = []
    session = RoutingSession(lambda call, attempt: FakeResponse(503))
    connector = make_connector(session, sleep=sleeps.append)
    with pytest.raises(ConnectorError) as excinfo:
        connector.fetch()
    message = str(excinfo.value)
    assert "HTTP 503 after 3 attempt(s)" in message
    assert KEY not in message and "api-key" not in message
    assert len(session.calls) == 3
    assert sleeps == [0.5, 1.0]


def test_client_errors_are_not_retried_and_do_not_leak_key():
    session = RoutingSession(lambda call, attempt: FakeResponse(403))
    with pytest.raises(ConnectorError) as excinfo:
        make_connector(session).fetch()
    message = str(excinfo.value)
    assert "HTTP 403 for resource abc-123" in message
    assert KEY not in message and "api-key" not in message
    assert len(session.calls) == 1


def test_network_exception_details_are_never_exposed():
    def handler(call, attempt):
        raise requests.ConnectionError(f"failed calling {call['url']}?api-key={KEY}")

    sleeps: list[float] = []
    session = RoutingSession(handler)
    with pytest.raises(ConnectorError) as excinfo:
        make_connector(session, sleep=sleeps.append).fetch()
    message = str(excinfo.value)
    assert "ConnectionError" in message and "3 attempt(s)" in message
    assert KEY not in message and "api-key" not in message
    assert len(session.calls) == 3 and sleeps == [0.5, 1.0]
    assert excinfo.value.__suppress_context__ is True


def test_non_json_and_unexpected_payloads_are_rejected():
    session = RoutingSession(lambda call, attempt: FakeResponse(200, json_error=True))
    with pytest.raises(ConnectorError, match="non-JSON response"):
        make_connector(session).fetch()
    session = RoutingSession(lambda call, attempt: FakeResponse(200, ["not", "a", "dict"]))
    with pytest.raises(ConnectorError, match="unexpected JSON payload"):
        make_connector(session).fetch()
    session = RoutingSession(lambda call, attempt: FakeResponse(200, {"total": 1}))
    with pytest.raises(ConnectorError, match="no 'records' list"):
        make_connector(session).fetch()


def test_repeated_page_guard_stops_infinite_pagination():
    def handler(call, attempt):
        offset = int(call["params"]["offset"])
        if offset == 0:
            return FakeResponse(200, {"total": "4", "records": [{"id": "1"}, {"id": "2"}]})
        return FakeResponse(200, {"total": "4", "records": [{"id": "1"}, {"id": "9"}]})

    session = RoutingSession(handler)
    with pytest.raises(ConnectorError, match="repeated page"):
        make_connector(session).fetch()
    assert len(session.calls) == 2


# ------------------------------------------------------------------ snapshots
def test_snapshot_is_written_without_key_and_used_when_live_fetch_fails(tmp_path):
    live = RoutingSession(paged_handler({
        0: {"total": "2", "records": [{"id": "1"}, {"id": "2"}]},
    }))
    result = make_connector(live, cache_dir=tmp_path).fetch()
    snapshot = tmp_path / "datagov_abc-123.json"
    assert result.cached is False
    assert result.snapshot_path == str(snapshot)
    text = snapshot.read_text(encoding="utf-8")
    assert KEY not in text and "api-key" not in text
    payload = json.loads(text)
    assert payload["resource_id"] == "abc-123"
    assert payload["total"] == 2 and payload["pages"] == 1
    assert payload["records"] == [{"id": "1"}, {"id": "2"}]

    failing = RoutingSession(lambda call, attempt: FakeResponse(503))
    cached = make_connector(failing, cache_dir=tmp_path).fetch()
    assert cached.cached is True
    assert cached.records == [{"id": "1"}, {"id": "2"}]
    assert cached.pages == 0 and cached.total == 2
    assert len(cached.warnings) == 1
    assert "cached snapshot" in cached.warnings[0] and "503" in cached.warnings[0]
    assert KEY not in cached.warnings[0]
    assert len(failing.calls) == 3


def test_snapshot_fallback_respects_max_records(tmp_path):
    live = RoutingSession(paged_handler({
        0: {"total": "3", "records": [{"id": "1"}, {"id": "2"}]},
        2: {"total": "3", "records": [{"id": "3"}]},
    }))
    make_connector(live, cache_dir=tmp_path).fetch()
    failing = RoutingSession(lambda call, attempt: FakeResponse(500))
    cached = make_connector(failing, cache_dir=tmp_path, max_records=2).fetch()
    assert cached.cached is True
    assert [record["id"] for record in cached.records] == ["1", "2"]


def test_snapshot_is_used_when_api_key_is_missing(tmp_path, monkeypatch):
    live = RoutingSession(paged_handler({0: {"total": 1, "records": [{"id": "1"}]}}))
    make_connector(live, cache_dir=tmp_path).fetch()
    monkeypatch.delenv("DATA_GOV_IN_API_KEY", raising=False)
    failing = RoutingSession(lambda call, attempt: FakeResponse(200, {"records": []}))
    connector = make_connector(failing, cache_dir=tmp_path, api_key=None)
    cached = connector.fetch()
    assert cached.cached is True
    assert cached.records == [{"id": "1"}]
    assert "Missing data.gov.in API key" in cached.warnings[0]
    assert KEY not in cached.warnings[0]
    assert failing.calls == []


def test_failure_without_snapshot_raises_and_corrupt_snapshot_is_ignored(tmp_path):
    failing = RoutingSession(lambda call, attempt: FakeResponse(503))
    with pytest.raises(ConnectorError):
        make_connector(failing, cache_dir=tmp_path).fetch()
    snapshot = tmp_path / "datagov_abc-123.json"
    snapshot.write_text("{broken", encoding="utf-8")
    failing_again = RoutingSession(lambda call, attempt: FakeResponse(503))
    with pytest.raises(ConnectorError):
        make_connector(failing_again, cache_dir=tmp_path).fetch()
    snapshot.write_text(json.dumps({"records": "not-a-list"}), encoding="utf-8")
    with pytest.raises(ConnectorError):
        make_connector(RoutingSession(lambda call, attempt: FakeResponse(503)), cache_dir=tmp_path).fetch()


def test_snapshot_drops_non_dict_records_and_refreshes_on_success(tmp_path):
    live = RoutingSession(paged_handler({0: {"total": 1, "records": [{"id": "1"}]}}))
    make_connector(live, cache_dir=tmp_path).fetch()
    snapshot = tmp_path / "datagov_abc-123.json"
    snapshot.write_text(json.dumps({"records": [{"id": "old"}, "junk", 5]}), encoding="utf-8")
    cached = make_connector(RoutingSession(lambda call, attempt: FakeResponse(503)), cache_dir=tmp_path).fetch()
    assert cached.cached is True and cached.records == [{"id": "old"}]

    refreshed = RoutingSession(paged_handler({0: {"total": 1, "records": [{"id": "new"}]}}))
    fresh = make_connector(refreshed, cache_dir=tmp_path).fetch()
    assert fresh.cached is False and fresh.records == [{"id": "new"}]
    assert json.loads(snapshot.read_text(encoding="utf-8"))["records"] == [{"id": "new"}]
