"""Tests for the V2 client, using synthetic responses only."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock

import aiohttp
import pytest
import pytest_asyncio
from aiointercept import aiointercept

from aiosolaredge import (
    AuthenticationError,
    InvalidResponseError,
    PermissionDeniedError,
    RateLimitError,
    Reading,
    SolarEdgeV2,
    SolarEdgeV2Error,
)

BASE = "https://monitoringapi.solaredge.com/v2/sites/123"
NOW = datetime(2026, 10, 25, 12, tzinfo=timezone.utc)
START = NOW - timedelta(hours=2)


def url(path: str = "") -> re.Pattern[str]:
    """Match a site URL with any query string."""
    return re.compile(re.escape(BASE + path) + r"(?:\?.*)?$")


@pytest.fixture
def token() -> AsyncMock:
    return AsyncMock(return_value="synthetic-access")


@pytest_asyncio.fixture
async def session() -> AsyncIterator[aiohttp.ClientSession]:
    async with aiohttp.ClientSession() as session:
        yield session


@pytest.fixture
def api(session: aiohttp.ClientSession, token: AsyncMock) -> SolarEdgeV2:
    return SolarEdgeV2(session, token)


@pytest_asyncio.fixture
async def mock() -> AsyncIterator[aiointercept]:
    async with aiointercept(mock_external_urls=True) as mock:
        yield mock


def sent(mock: aiointercept) -> tuple[Any, Any]:
    """Return the URL and request of the only request sent."""
    ((_method, sent_url), requests), *_ = mock.requests.items()
    return sent_url, requests[0]


# Transport and errors


@pytest.mark.asyncio
async def test_site_sends_bearer_token(api, token, mock):
    mock.get(url(), payload={"id": 123, "name": "Home"})
    assert await api.site("123") == {"id": 123, "name": "Home"}
    sent_url, request = sent(mock)
    assert request.kwargs["headers"]["Authorization"] == "Bearer synthetic-access"
    assert "api_key" not in str(sent_url)
    token.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,exception",
    [
        (401, AuthenticationError),
        (403, PermissionDeniedError),
        (429, RateLimitError),
        (503, SolarEdgeV2Error),
    ],
)
async def test_http_errors_are_typed_and_redacted(token, mock, status, exception):
    # A session that raises on status must not hide the typed errors.
    async with aiohttp.ClientSession(raise_for_status=True) as session:
        api = SolarEdgeV2(session, token)
        mock.get(url(), status=status, body="synthetic-secret-echo")
        with pytest.raises(exception) as err:
            await api.site("123")
    assert err.value.http_status == status
    assert "synthetic-secret" not in str(err.value)


@pytest.mark.asyncio
async def test_rate_limit_keeps_allowlisted_quota_headers(api, mock):
    mock.get(
        url(),
        status=429,
        headers={
            "Retry-After": "120",
            "x-ratelimit-remaining-month": "0",
            "x-ratelimit-limit-month": "2000",
            "x-ratelimit-remaining-minute": "not-a-number",
            "x-ratelimit-limit-second": "-1",
            "X-Private-Token": "synthetic-private",
        },
    )
    with pytest.raises(RateLimitError) as err:
        await api.site("123")
    assert err.value.retry_after == "120"
    assert err.value.quota == {
        "x-ratelimit-remaining-month": 0,
        "x-ratelimit-limit-month": 2000,
    }
    assert err.value.monthly_exhausted is True
    assert "synthetic-private" not in str(vars(err.value))


@pytest.mark.asyncio
async def test_rate_limit_minute_quota_is_not_monthly(api, mock):
    mock.get(url(), status=429, headers={"x-ratelimit-remaining-minute": "0"})
    with pytest.raises(RateLimitError) as err:
        await api.site("123")
    assert err.value.retry_after is None
    assert err.value.monthly_exhausted is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exception", [aiohttp.ClientConnectionError("synthetic-secret"), TimeoutError()]
)
async def test_connection_errors(api, mock, exception):
    mock.get(url(), exception=exception)
    with pytest.raises(SolarEdgeV2Error, match="Connection failed") as err:
        await api.site("123")
    assert err.value.http_status is None


@pytest.mark.asyncio
async def test_asyncio_timeout_is_a_connection_error(api, mock):
    # asyncio.TimeoutError is a separate class on Python 3.10.
    mock.get(url(), exception=asyncio.TimeoutError())
    with pytest.raises(SolarEdgeV2Error, match="Connection failed"):
        await api.site("123")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs",
    [
        {"body": "<html>maintenance</html>", "content_type": "text/html"},
        {"body": "{not json", "content_type": "application/json"},
        {"payload": [1, 2]},
    ],
    ids=["html", "malformed-json", "not-an-object"],
)
async def test_invalid_responses(api, mock, kwargs):
    mock.get(url(), **kwargs)
    with pytest.raises(InvalidResponseError):
        await api.site("123")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "site", ["../oauth2/token", "123?api_key=x", "", "1/2", "\u0661"]
)
async def test_site_id_must_be_digits(api, token, site):
    with pytest.raises(ValueError):
        await api.site(site)
    token.assert_not_awaited()


def test_timeout_is_configurable(session, token):
    assert SolarEdgeV2(session, token, timeout=5)._timeout.total == 5


# Lifetime energy


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "unit,factor", [("WH", 1), ("KWH", 1000), ("MWH", 1000000), ("GWH", 1000000000)]
)
async def test_lifetime_energy_units(api, mock, unit, factor):
    mock.get(
        url("/lifetime-energy"),
        payload={"energy": 2, "unit": unit, "lastUpdateTime": "2026-10-25T12:00:00Z"},
    )
    assert await api.lifetime_energy("123") == Reading(2 * factor, NOW)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"energy": 1, "unit": "WH"},
        {"energy": None, "unit": "WH", "lastUpdateTime": NOW.isoformat()},
        {"energy": 1, "unit": "JOULE", "lastUpdateTime": NOW.isoformat()},
        {"energy": 1, "unit": "WH", "lastUpdateTime": "2026-10-25T12:00:00"},
        {"energy": 1, "unit": "WH", "lastUpdateTime": "yesterday"},
        {"energy": 1e308, "unit": "KWH", "lastUpdateTime": NOW.isoformat()},
        *(
            {"energy": value, "unit": "WH", "lastUpdateTime": NOW.isoformat()}
            for value in (True, -1, "4", 10**400)
        ),
    ],
    ids=[
        "missing-time",
        "null",
        "unknown-unit",
        "naive-time",
        "bad-time",
        "overflow-after-unit",
        "bool",
        "negative",
        "string",
        "huge-int",
    ],
)
async def test_lifetime_energy_invalid(api, mock, payload):
    mock.get(url("/lifetime-energy"), payload=payload)
    with pytest.raises(InvalidResponseError):
        await api.lifetime_energy("123")


# Power


@pytest.mark.asyncio
async def test_power_returns_sorted_samples_and_keeps_null(api, mock):
    mock.get(
        url("/power"),
        payload={
            "unit": "W",
            "resolution": "QUARTER_HOUR",
            "values": [
                {"timestamp": NOW.isoformat(), "value": None},
                {"timestamp": (NOW - timedelta(minutes=15)).isoformat(), "value": 250},
            ],
        },
    )
    assert await api.power("123", START, NOW) == [
        Reading(250, NOW - timedelta(minutes=15)),
        Reading(None, NOW),
    ]
    query = sent(mock)[0].query
    assert query["from"] == START.isoformat()
    assert query["to"] == NOW.isoformat()
    assert query["resolution"] == "QUARTER_HOUR"
    assert query["unit"] == "W"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"unit": "KW", "resolution": "QUARTER_HOUR", "values": []},
        {"unit": "W", "resolution": "HOUR", "values": []},
        {"unit": "W", "resolution": "QUARTER_HOUR"},
        {"unit": "W", "resolution": "QUARTER_HOUR", "values": [{"value": 1}]},
        {"unit": "W", "resolution": "QUARTER_HOUR", "values": ["x"]},
    ],
    ids=["unit", "resolution", "no-values", "no-timestamp", "not-a-sample"],
)
async def test_power_invalid(api, mock, payload):
    mock.get(url("/power"), payload=payload)
    with pytest.raises(InvalidResponseError):
        await api.power("123", START, NOW)


@pytest.mark.asyncio
async def test_window_must_be_timezone_aware(api, token):
    with pytest.raises(ValueError):
        await api.power("123", START.replace(tzinfo=None), NOW)
    token.assert_not_awaited()


# Overview


@pytest.mark.asyncio
async def test_overview_converts_sections_and_keeps_null(api, mock):
    start = datetime(2026, 10, 25, tzinfo=timezone(timedelta(hours=2)))
    mock.get(
        url("/overview"),
        payload={
            "siteId": 123,
            "production": {
                "unit": "KWH",
                "total": 2,
                "toGrid": 0,
                "toSelfConsumption": None,
            },
            "consumption": {"unit": "WH", "total": None, "fromGrid": 4},
        },
    )
    assert await api.overview("123", start, NOW) == {
        "production": {"total": 2000, "toGrid": 0, "toSelfConsumption": None},
        "consumption": {"total": None, "fromGrid": 4},
    }
    # The caller's offset is sent as given, so local calendar days work.
    assert sent(mock)[0].query["from"] == "2026-10-25T00:00:00+02:00"


@pytest.mark.asyncio
async def test_overview_missing_sections(api, mock):
    mock.get(url("/overview"), payload={"production": None})
    assert await api.overview("123", START, NOW) == {
        "production": None,
        "consumption": None,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [{"production": [1]}, {"production": {"total": 1}}],
    ids=["not-an-object", "no-unit"],
)
async def test_overview_invalid(api, mock, payload):
    mock.get(url("/overview"), payload=payload)
    with pytest.raises(InvalidResponseError):
        await api.overview("123", START, NOW)


# Inventory


@pytest.mark.asyncio
async def test_inventory_requests_all_types_and_keeps_known_fields(api, mock):
    mock.get(
        url("/devices"),
        payload=[
            {"serialNumber": "B1", "type": "BATTERY", "model": "x", "owner": "ME"}
        ],
    )
    data = await api.inventory("123")
    assert data == {
        "inverters": [],
        "meters": [],
        "batteries": [{"serialNumber": "B1", "type": "BATTERY", "model": "x"}],
        "gateways": [],
    }
    assert set(sent(mock)[0].query.getall("types")) == {
        "INVERTER",
        "METER",
        "BATTERY",
        "GATEWAY",
    }


@pytest.mark.asyncio
async def test_inventory_virtual_and_multi_role_meters(api, mock):
    """One physical meter is listed per role; virtual meters have no serial."""
    meters: list[dict[str, Any]] = [
        {"serialNumber": None, "meterType": "SelfConsumption", "form": "virtual"},
        {"serialNumber": "M1", "meterType": "FeedIn", "form": "physical"},
        {"serialNumber": "M1", "meterType": "Purchased", "form": "physical"},
        {"serialNumber": None, "meterType": "Consumption", "form": "virtual"},
    ]
    mock.get(
        url("/devices"),
        payload=[
            {"serialNumber": "I1", "type": "INVERTER", "connectedTo": None},
            *({**meter, "type": "METER", "connectedTo": "I1"} for meter in meters),
        ],
    )
    data = await api.inventory("123")
    assert data["inverters"] == [{"serialNumber": "I1", "type": "INVERTER"}]
    assert data["meters"] == [{**meter, "type": "METER"} for meter in meters]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "devices",
    [
        {"type": "INVERTER"},
        ["not-a-device"],
        [{"serialNumber": "X1", "type": "OPTIMIZER"}],
        [{"serialNumber": "X1", "type": ["METER"]}],
        [{"serialNumber": "M1", "type": "METER", "meterType": ["FeedIn"]}],
        [{"serialNumber": None, "type": "METER", "meterType": "FeedIn"}],
        [{"serialNumber": "", "type": "METER", "meterType": "X", "form": "virtual"}],
        [{"serialNumber": None, "type": "BATTERY", "form": "virtual"}],
        [
            {"serialNumber": "M1", "type": "METER", "meterType": "FeedIn"},
            {"serialNumber": "M1", "type": "METER", "meterType": "FeedIn"},
        ],
        [
            {"serialNumber": "I1", "type": "INVERTER"},
            {"serialNumber": "I1", "type": "INVERTER"},
        ],
    ],
    ids=[
        "not-a-list",
        "not-a-device",
        "unrequested-type",
        "unhashable-type",
        "bad-meter-role",
        "physical-meter-without-serial",
        "virtual-meter-empty-serial",
        "battery-without-serial",
        "same-meter-role-twice",
        "same-inverter-twice",
    ],
)
async def test_inventory_rejects_ambiguous_devices(api, mock, devices):
    mock.get(url("/devices"), payload=devices)
    with pytest.raises(InvalidResponseError):
        await api.inventory("123")


# Storage


@pytest.mark.asyncio
async def test_storage_lifetime_energy(api, mock):
    early = NOW - timedelta(minutes=15)
    mock.get(
        url("/storage/lifetime-energy"),
        payload={
            "batteries": [
                {
                    "serialNumber": "B1",
                    "unit": "KWH",
                    "lifetimeEnergyCharged": [
                        {"timestamp": NOW.isoformat(), "value": 5},
                        {"timestamp": early.isoformat(), "value": 2},
                    ],
                    "lifetimeEnergyDischarged": [
                        {"timestamp": NOW.isoformat(), "value": None}
                    ],
                }
            ]
        },
    )
    assert await api.storage_lifetime_energy("123", START, NOW) == {
        "B1": {
            "charged": [Reading(2000, early), Reading(5000, NOW)],
            "discharged": [Reading(None, NOW)],
        }
    }
    query = sent(mock)[0].query
    assert (query["from"], query["to"]) == (START.isoformat(), NOW.isoformat())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "batteries",
    [
        None,
        ["B1"],
        [{"serialNumber": " "}],
        [
            {"serialNumber": "B1", "lifetimeEnergyCharged": []},
            {"serialNumber": "B1", "lifetimeEnergyCharged": []},
        ],
        [{"serialNumber": "B1", "lifetimeEnergyCharged": []}],
    ],
    ids=["missing", "not-a-battery", "blank-serial", "duplicate", "no-discharged"],
)
async def test_storage_lifetime_energy_invalid(api, mock, batteries):
    mock.get(url("/storage/lifetime-energy"), payload={"batteries": batteries})
    with pytest.raises(InvalidResponseError):
        await api.storage_lifetime_energy("123", START, NOW)
