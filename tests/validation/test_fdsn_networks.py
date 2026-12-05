"""FDSNNetworkServiceTest port."""

from __future__ import annotations

import json
from datetime import date

import pytest

from seismic_response.validation import TemporaryNetworkLookupError
from seismic_response.validation.fdsn_networks import (
    DEFAULT_URL,
    URL_ENV,
    FDSNNetworkService,
    parse_networks,
    resolve_url,
    select_start_year,
)

from .helpers import NETWORKS_5D_JSON


def select(body: str, code: str, day: str):
    return select_start_year(json.loads(body)["networks"], code, date.fromisoformat(day))


def service_for(networks_server, handler, max_retries=0):
    server = networks_server(handler)
    return FDSNNetworkService(server.url, max_retries, 0), server


# select_start_year


def test_selects_examples_from_spec():
    assert select(NETWORKS_5D_JSON, "5D", "2020-12-25") == 2009
    assert select(NETWORKS_5D_JSON, "5D", "2025-12-25") == 2021


def test_selects_latest_epoch():
    assert select(NETWORKS_5D_JSON, "5D", "2026-10-01") == 2026


def test_start_date_exactly_on_epoch_start_qualifies():
    assert select(NETWORKS_5D_JSON, "5D", "2021-01-01") == 2021
    assert select(NETWORKS_5D_JSON, "5D", "2026-01-01") == 2026


def test_day_before_epoch_start_uses_previous_epoch():
    assert select(NETWORKS_5D_JSON, "5D", "2020-12-31") == 2009


def test_after_all_end_dates_still_uses_most_recent_start():
    assert select(NETWORKS_5D_JSON, "5D", "2030-01-01") == 2026


def test_order_of_entries_does_not_matter():
    body = json.dumps({"networks": [
        {"fdsn_code": "5D", "start_date": "2026-01-01"},
        {"fdsn_code": "5D", "start_date": "2009-01-01"},
        {"fdsn_code": "5D", "start_date": "2021-01-01"},
    ]})  # fmt: skip
    assert select(body, "5D", "2025-12-25") == 2021


def test_before_all_epochs_returns_none():
    assert select(NETWORKS_5D_JSON, "5D", "2008-12-31") is None


def test_empty_list_returns_none():
    assert select('{"networks": []}', "5D", "2020-01-01") is None


def test_ignores_bad_and_foreign_entries():
    body = json.dumps({"networks": [
        {"fdsn_code": "5D", "start_date": None},
        {"fdsn_code": "5D", "start_date": "not-a-date"},
        {"fdsn_code": "5D"},
        {"fdsn_code": "6D", "start_date": "2020-01-01"},
        "garbage",
        {"fdsn_code": "5D", "start_date": "2009-01-01"},
    ]})  # fmt: skip
    assert select(body, "5D", "2020-06-01") == 2009


def test_accepts_datetime_formatted_start_date():
    body = '{"networks": [{"fdsn_code": "5D", "start_date": "2021-01-01T00:00:00"}]}'
    assert select(body, "5D", "2022-01-01") == 2021


def test_code_comparison_ignores_case():
    body = '{"networks": [{"fdsn_code": "xa", "start_date": "2021-01-01"}]}'
    assert select(body, "XA", "2022-01-01") == 2021


def test_select_without_inputs():
    assert select_start_year(None, "5D", date(2020, 1, 1)) is None
    assert select_start_year([], "5D", None) is None


# parse_networks


def test_parse_rejects_invalid_json():
    with pytest.raises(TemporaryNetworkLookupError):
        parse_networks("<html>", "5D")


@pytest.mark.parametrize("body", ['{"foo": []}', '{"networks": "x"}', "[1, 2]"])
def test_parse_rejects_unexpected_shape(body):
    with pytest.raises(TemporaryNetworkLookupError):
        parse_networks(body, "5D")


# network_epochs and start_year over HTTP


def test_start_year_queries_service_with_code(networks_server):
    service, server = service_for(networks_server, lambda code: (200, NETWORKS_5D_JSON))
    assert service.start_year("5D", date(2020, 12, 25)) == 2009
    assert service.start_year("5D", date(2025, 12, 25)) == 2021
    assert server.calls == ["5D"]


def test_no_qualifying_epoch_raises(networks_server):
    service, _ = service_for(networks_server, lambda code: (200, NETWORKS_5D_JSON))
    with pytest.raises(TemporaryNetworkLookupError):
        service.start_year("5D", date(2008, 6, 1))


@pytest.mark.parametrize("status", [204, 404])
def test_no_content_and_not_found_are_empty(networks_server, status):
    service, _ = service_for(networks_server, lambda code: (status, None))
    assert service.network_epochs("9Q") == []
    with pytest.raises(TemporaryNetworkLookupError):
        service.start_year("9Q", date(2025, 1, 1))


def test_error_status_raises(networks_server):
    service, _ = service_for(networks_server, lambda code: (400, "bad"))
    with pytest.raises(TemporaryNetworkLookupError):
        service.network_epochs("5D")


def test_retries_transient_status_then_succeeds(networks_server):
    attempts = []

    def handler(code):
        attempts.append(code)
        return (503, None) if len(attempts) < 3 else (200, NETWORKS_5D_JSON)

    service, _ = service_for(networks_server, handler, max_retries=5)
    assert service.start_year("5D", date(2025, 12, 25)) == 2021
    assert len(attempts) == 3


def test_gives_up_after_max_retries(networks_server):
    service, server = service_for(networks_server, lambda code: (500, None), max_retries=2)
    with pytest.raises(TemporaryNetworkLookupError, match="500"):
        service.network_epochs("5D")
    assert len(server.calls) == 3


def test_failures_are_cached_per_code(networks_server):
    service, server = service_for(networks_server, lambda code: (500, None), max_retries=1)
    for _ in range(3):
        with pytest.raises(TemporaryNetworkLookupError, match="500"):
            service.network_epochs("5D")
    assert server.calls == ["5D", "5D"]
    with pytest.raises(TemporaryNetworkLookupError):
        service.network_epochs("XA")
    assert server.calls == ["5D", "5D", "XA", "XA"]


def test_connection_failure_raises_after_retries(networks_server):
    service, server = service_for(networks_server, lambda code: (200, NETWORKS_5D_JSON), 1)
    server.stop()
    with pytest.raises(TemporaryNetworkLookupError):
        service.network_epochs("5D")


def test_url_with_query_string(networks_server):
    server = networks_server(lambda code: (200, NETWORKS_5D_JSON))
    service = FDSNNetworkService(server.url + "?format=json", 0, 0)
    assert service.network_epochs("5D")
    assert server.calls == ["5D"]


def test_retry_sleeps_with_backoff(networks_server, monkeypatch):
    delays = []
    monkeypatch.setattr("seismic_response.validation.fdsn_networks.time.sleep", delays.append)
    server = networks_server(lambda code: (503, None))
    service = FDSNNetworkService(server.url, 2, 0.25)
    with pytest.raises(TemporaryNetworkLookupError):
        service.network_epochs("5D")
    assert delays == [0.25, 0.5]


def test_url_override_from_environment(monkeypatch):
    monkeypatch.setenv(URL_ENV, "http://example.invalid/query")
    assert resolve_url() == "http://example.invalid/query"
    assert FDSNNetworkService().base_url == "http://example.invalid/query"
    monkeypatch.delenv(URL_ENV)
    assert resolve_url() == DEFAULT_URL
