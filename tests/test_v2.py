"""Tests for the V2 client, using synthetic responses only."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone
from email.utils import format_datetime
from typing import TYPE_CHECKING, Any, ClassVar, Self
from unittest.mock import AsyncMock, Mock

import aiohttp
import pytest
import pytest_asyncio
from aiointercept import aiointercept

from aiosolaredge.v2 import (
    TOKEN_URL,
    AbstractAuth,
    AuthenticationError,
    BatteryEnergy,
    BatteryTelemetry,
    Consumption,
    Device,
    InvalidResponseError,
    MeterTelemetry,
    Overview,
    PermissionDeniedError,
    Production,
    RateLimitError,
    Reading,
    Resolution,
    Site,
    SolarEdgeV2,
    SolarEdgeV2ConnectionError,
    SolarEdgeV2Error,
    async_request_token,
)
from aiosolaredge.v2.http import _raise_for_status
from aiosolaredge.v2.models import ENERGY_UNITS, scaler

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

BASE = "https://monitoringapi.solaredge.com/v2/sites/123"
NOW = datetime(2026, 10, 25, 12, tzinfo=UTC)
START = NOW - timedelta(hours=2)


def url(path: str = "") -> re.Pattern[str]:
    """Match a site URL with any query string."""
    return re.compile(re.escape(BASE + path) + r"(?:\?.*)?$")


class Auth(AbstractAuth):
    def __init__(self, session: aiohttp.ClientSession) -> None:
        super().__init__(session)
        self.token = AsyncMock(return_value="synthetic-access")

    async def async_get_access_token(self) -> str:
        return await self.token()


@pytest_asyncio.fixture
async def session() -> AsyncIterator[aiohttp.ClientSession]:
    async with aiohttp.ClientSession() as session:
        yield session


@pytest.fixture
def auth(session: aiohttp.ClientSession) -> Auth:
    return Auth(session)


@pytest.fixture
def api(auth: Auth) -> SolarEdgeV2:
    return SolarEdgeV2(auth)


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
async def test_site(api: SolarEdgeV2, auth: Auth, mock: aiointercept) -> None:
    payload = {
        "siteId": 123,
        "name": "Home",
        "peakPower": 26.64,
        "installationDate": "2019-07-19T00:00:00Z",
        "activationStatus": "ACTIVE",
        "location": {"timezone": "America/Chicago", "city": "Houston"},
    }
    mock.get(url(), payload=payload)
    site = await api.site(123)
    assert site == Site(
        site_id=123,
        name="Home",
        peak_power=26640,
        timezone="America/Chicago",
        activation_status="ACTIVE",
        installation_date=datetime(2019, 7, 19, tzinfo=UTC),
        raw={},
    )
    assert site.raw == payload
    sent_url, request = sent(mock)
    assert request.kwargs["headers"]["Authorization"] == "Bearer synthetic-access"
    assert "api_key" not in str(sent_url)
    auth.token.assert_awaited_once()


@pytest.mark.asyncio
async def test_site_missing_fields(api: SolarEdgeV2, mock: aiointercept) -> None:
    mock.get(url(), payload={"siteId": "123", "location": None})
    assert await api.site("123") == Site(None, None, None, None, None, None, {})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,exception",
    [
        (401, AuthenticationError),
        (403, PermissionDeniedError),
        (404, SolarEdgeV2Error),
        (429, RateLimitError),
        (503, SolarEdgeV2ConnectionError),
    ],
)
async def test_http_errors_are_typed_and_redacted(
    mock: aiointercept, status: int, exception: type[SolarEdgeV2Error]
) -> None:
    # A session that raises on status must not hide the typed errors.
    async with aiohttp.ClientSession(raise_for_status=True) as session:
        api = SolarEdgeV2(Auth(session))
        mock.get(url(), status=status, body="synthetic-secret-echo")
        with pytest.raises(exception) as err:
            await api.site("123")
    assert err.value.http_status == status
    assert "synthetic-secret" not in str(err.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers,retry_after,monthly",
    [
        ({"Retry-After": "120", "x-ratelimit-remaining-month": "0"}, 120, True),
        ({"x-ratelimit-remaining-minute": "0"}, None, False),
        ({"Retry-After": "soon", "x-ratelimit-remaining-month": "5"}, None, False),
        ({"Retry-After": format_datetime(NOW, usegmt=True)}, 0, False),
        ({"Retry-After": "Sun, 25 Oct 2026 12:00:00 -0000"}, 0, False),
        ({"Retry-After": "Sun, 25 Oct 99999999999 12:00:00 GMT"}, None, False),
        ({"Retry-After": "inf"}, None, False),
        ({"Retry-After": "nan"}, None, False),
    ],
    ids=[
        "seconds-monthly",
        "minute",
        "unparsable",
        "past-date",
        "no-zone-date",
        "overflow-date",
        "inf",
        "nan",
    ],
)
async def test_rate_limit(
    api: SolarEdgeV2,
    mock: aiointercept,
    headers: dict[str, str],
    retry_after: float | None,
    monthly: bool,
) -> None:
    mock.get(url(), status=429, headers=headers)
    with pytest.raises(RateLimitError) as err:
        await api.site("123")
    assert err.value.retry_after == retry_after
    assert err.value.monthly_exhausted is monthly


@pytest.mark.asyncio
async def test_rate_limit_future_date(api: SolarEdgeV2, mock: aiointercept) -> None:
    later = datetime.now(UTC) + timedelta(hours=1)
    mock.get(url(), status=429, headers={"Retry-After": format_datetime(later)})
    with pytest.raises(RateLimitError) as err:
        await api.site("123")
    assert err.value.retry_after is not None
    assert 3500 < err.value.retry_after <= 3600


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exception",
    [
        aiohttp.ClientConnectionError("synthetic-secret"),
        TimeoutError(),
    ],
    ids=["client-error", "timeout"],
)
async def test_connection_errors(
    api: SolarEdgeV2, mock: aiointercept, exception: Exception
) -> None:
    mock.get(url(), exception=exception)
    with pytest.raises(SolarEdgeV2ConnectionError) as err:
        await api.site("123")
    assert err.value.http_status is None
    assert "synthetic-secret" not in str(err.value)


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
async def test_invalid_responses(
    api: SolarEdgeV2, mock: aiointercept, kwargs: dict[str, Any]
) -> None:
    mock.get(url(), **kwargs)
    with pytest.raises(InvalidResponseError):
        await api.site("123")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "site", ["../oauth2/token", "123?api_key=x", "", "1/2", chr(0x661), -1]
)
async def test_site_id_must_be_digits(
    api: SolarEdgeV2, auth: Auth, site: int | str
) -> None:
    with pytest.raises(ValueError):
        await api.site(site)
    auth.token.assert_not_awaited()


# OAuth token requests


@pytest.mark.asyncio
async def test_request_token_sends_json(
    session: aiohttp.ClientSession, mock: aiointercept
) -> None:
    token = {"access_token": "a", "refresh_token": "r", "expires_in": 7200}
    mock.post(TOKEN_URL, payload=token)
    data = {"grant_type": "refresh_token", "refresh_token": "r", "client_id": "c"}
    assert await async_request_token(session, data) == token
    assert sent(mock)[1].kwargs["json"] == data


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs,exception",
    [
        ({"status": 400, "payload": {"error": "invalid_grant"}}, AuthenticationError),
        ({"status": 401}, AuthenticationError),
        ({"status": 503}, SolarEdgeV2ConnectionError),
        ({"exception": aiohttp.ClientConnectionError()}, SolarEdgeV2ConnectionError),
        ({"body": "<html>", "content_type": "text/html"}, InvalidResponseError),
        ({"payload": {"token_type": "Bearer"}}, InvalidResponseError),
        ({"payload": {"access_token": "a"}}, InvalidResponseError),
        ({"payload": {"access_token": "a", "expires_in": True}}, InvalidResponseError),
        ({"payload": {"access_token": "a", "expires_in": 0}}, InvalidResponseError),
        (
            {
                "body": '{"access_token": "a", "expires_in": NaN}',
                "content_type": "application/json",
            },
            InvalidResponseError,
        ),
        (
            {
                "body": '{"access_token": "a", "expires_in": 1e400}',
                "content_type": "application/json",
            },
            InvalidResponseError,
        ),
        (
            {
                "body": '{"access_token": "a", "expires_in": 1' + "0" * 400 + "}",
                "content_type": "application/json",
            },
            InvalidResponseError,
        ),
    ],
    ids=[
        "bad-grant",
        "bad-client",
        "server",
        "connection",
        "html",
        "no-token",
        "no-expiry",
        "bool-expiry",
        "zero-expiry",
        "nan-expiry",
        "infinite-expiry",
        "huge-expiry",
    ],
)
async def test_request_token_errors(
    session: aiohttp.ClientSession,
    mock: aiointercept,
    kwargs: dict[str, Any],
    exception: type[SolarEdgeV2Error],
) -> None:
    mock.post(TOKEN_URL, **kwargs)
    with pytest.raises(exception):
        await async_request_token(session, {"grant_type": "refresh_token"})


# Lifetime energy


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "unit,factor", [("WH", 1), ("KWH", 1000), ("MWH", 1000000), ("GWH", 1000000000)]
)
async def test_lifetime_energy_units(
    api: SolarEdgeV2, mock: aiointercept, unit: str, factor: int
) -> None:
    mock.get(
        url("/lifetime-energy"),
        payload={"energy": 2, "unit": unit, "lastUpdateTime": "2026-10-25T12:00:00Z"},
    )
    assert await api.lifetime_energy("123") == Reading(2 * factor, NOW)


@pytest.mark.asyncio
async def test_lifetime_energy_keeps_null(api: SolarEdgeV2, mock: aiointercept) -> None:
    mock.get(
        url("/lifetime-energy"),
        payload={"energy": None, "unit": "WH", "lastUpdateTime": NOW.isoformat()},
    )
    assert await api.lifetime_energy("123") == Reading(None, NOW)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"energy": 1, "unit": "WH"},
        {"energy": 1, "unit": "JOULE", "lastUpdateTime": NOW.isoformat()},
        {"energy": 1, "unit": "WH", "lastUpdateTime": "2026-10-25T12:00:00"},
        {"energy": 1, "unit": "WH", "lastUpdateTime": "yesterday"},
        {"energy": 1e308, "unit": "KWH", "lastUpdateTime": NOW.isoformat()},
        *(
            {"energy": value, "unit": "WH", "lastUpdateTime": NOW.isoformat()}
            for value in (True, "4", 10**400, float("inf"))
        ),
    ],
    ids=[
        "missing-time",
        "unknown-unit",
        "naive-time",
        "bad-time",
        "overflow-after-unit",
        "bool",
        "string",
        "huge-int",
        "infinity",
    ],
)
async def test_lifetime_energy_invalid(
    api: SolarEdgeV2, mock: aiointercept, payload: dict[str, Any]
) -> None:
    mock.get(url("/lifetime-energy"), payload=payload)
    with pytest.raises(InvalidResponseError):
        await api.lifetime_energy("123")


# Power


@pytest.mark.asyncio
async def test_power_returns_sorted_samples_and_keeps_null(
    api: SolarEdgeV2, mock: aiointercept
) -> None:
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
        {"unit": "WH", "values": []},
        {"unit": "W"},
        {"unit": "W", "values": [{"value": 1}]},
        {"unit": "W", "values": ["x"]},
    ],
    ids=["energy-unit", "no-values", "no-timestamp", "not-a-sample"],
)
async def test_power_invalid(
    api: SolarEdgeV2, mock: aiointercept, payload: dict[str, Any]
) -> None:
    mock.get(url("/power"), payload=payload)
    with pytest.raises(InvalidResponseError):
        await api.power("123", START, NOW)


@pytest.mark.asyncio
async def test_window_must_be_timezone_aware(api: SolarEdgeV2, auth: Auth) -> None:
    with pytest.raises(ValueError):
        await api.power("123", START.replace(tzinfo=None), NOW)
    auth.token.assert_not_awaited()


# Overview


@pytest.mark.asyncio
async def test_overview_converts_sections_and_keeps_null(
    api: SolarEdgeV2, mock: aiointercept
) -> None:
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
                "toStorage": 1,
            },
            "consumption": {"unit": "WH", "total": None, "fromGrid": 4, "fromPv": 3},
        },
    )
    assert await api.overview("123", start, NOW) == Overview(
        production=Production(
            total=2000, to_grid=0, to_self_consumption=None, to_storage=1000, raw={}
        ),
        consumption=Consumption(
            total=None, from_grid=4, from_pv=3, from_storage=None, raw={}
        ),
        raw={},
    )
    # The caller's offset is sent as given, so local calendar days work.
    assert sent(mock)[0].query["from"] == "2026-10-25T00:00:00+02:00"


@pytest.mark.asyncio
async def test_overview_missing_sections(api: SolarEdgeV2, mock: aiointercept) -> None:
    mock.get(url("/overview"), payload={"production": None})
    assert await api.overview("123", START, NOW) == Overview(None, None, {})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [{"production": [1]}, {"consumption": {"total": 1}}],
    ids=["not-an-object", "no-unit"],
)
async def test_overview_invalid(
    api: SolarEdgeV2, mock: aiointercept, payload: dict[str, Any]
) -> None:
    mock.get(url("/overview"), payload=payload)
    with pytest.raises(InvalidResponseError):
        await api.overview("123", START, NOW)


# Inventory


@pytest.mark.asyncio
async def test_inventory_groups_devices_by_type(
    api: SolarEdgeV2, mock: aiointercept
) -> None:
    meter = {
        "type": "METER",
        "serialNumber": "M1",
        "name": "Consumption Meter",
        "manufacturer": None,
        "partNumber": None,
        "firmwareVersion": None,
        "connectedTo": "I1",
        "active": True,
        "meterType": "Consumption",
        "form": "physical",
        "parent": {"serialNumber": "I1", "type": "INVERTER"},
    }
    virtual = {"type": "METER", "serialNumber": None, "form": "virtual"}
    battery = {"type": "BATTERY", "serialNumber": "B1", "active": "yes"}
    mock.get(url("/devices"), payload=[meter, battery, virtual])
    inventory = await api.inventory("123")
    assert inventory.inverters == inventory.gateways == []
    assert inventory.meters == [
        Device(
            type="METER",
            serial_number="M1",
            name="Consumption Meter",
            manufacturer=None,
            part_number=None,
            firmware_version=None,
            connected_to="I1",
            active=True,
            meter_type="Consumption",
            form="physical",
            raw={},
        ),
        Device("METER", None, None, None, None, None, None, None, None, "virtual", {}),
    ]
    assert inventory.meters[0].raw == meter
    assert inventory.batteries[0].serial_number == "B1"
    assert inventory.batteries[0].active is None
    assert set(sent(mock)[0].query.getall("types")) == {
        "INVERTER",
        "METER",
        "BATTERY",
        "GATEWAY",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "devices",
    [
        {"type": "INVERTER"},
        ["not-a-device"],
        [{"serialNumber": "X1", "type": "OPTIMIZER"}],
        [{"serialNumber": "X1", "type": ["METER"]}],
    ],
    ids=["not-a-list", "not-a-device", "unrequested-type", "unhashable-type"],
)
async def test_inventory_invalid(
    api: SolarEdgeV2, mock: aiointercept, devices: Any
) -> None:
    mock.get(url("/devices"), payload=devices)
    with pytest.raises(InvalidResponseError):
        await api.inventory("123")


# Storage


BATTERY: dict[str, Any] = {
    "serialNumber": "B1",
    "unit": "WH",
    "lifetimeEnergyCharged": [],
    "lifetimeEnergyDischarged": [],
}


@pytest.mark.asyncio
async def test_storage_lifetime_energy(api: SolarEdgeV2, mock: aiointercept) -> None:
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
        "B1": BatteryEnergy(
            charged=[Reading(2000, early), Reading(5000, NOW)],
            discharged=[Reading(None, NOW)],
            raw={},
        )
    }
    query = sent(mock)[0].query
    assert (query["from"], query["to"]) == (START.isoformat(), NOW.isoformat())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "batteries",
    [
        None,
        ["B1"],
        [{"serialNumber": ""}],
        [BATTERY, BATTERY],
        [{"serialNumber": "B1", "unit": "WH", "lifetimeEnergyCharged": []}],
        [{**BATTERY, "unit": "JOULE"}],
    ],
    ids=[
        "missing",
        "not-a-battery",
        "blank-serial",
        "duplicate",
        "no-discharged",
        "unknown-unit",
    ],
)
async def test_storage_lifetime_energy_invalid(
    api: SolarEdgeV2, mock: aiointercept, batteries: Any
) -> None:
    mock.get(url("/storage/lifetime-energy"), payload={"batteries": batteries})
    with pytest.raises(InvalidResponseError):
        await api.storage_lifetime_energy("123", START, NOW)


# Energy


@pytest.mark.asyncio
async def test_energy(api: SolarEdgeV2, mock: aiointercept) -> None:
    mock.get(
        url("/energy"),
        payload={
            "period": {"from": START.isoformat(), "to": NOW.isoformat()},
            "unit": "KWH",
            "resolution": "DAY",
            "values": [
                {"timestamp": NOW.isoformat(), "value": None},
                {"timestamp": START.isoformat(), "value": 47.8},
            ],
        },
    )
    assert await api.energy("123", START, NOW, Resolution.DAY) == [
        Reading(47800, START),
        Reading(None, NOW),
    ]
    query = sent(mock)[0].query
    assert (query["from"], query["to"], query["resolution"]) == (
        START.isoformat(),
        NOW.isoformat(),
        "DAY",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [{"values": [{"timestamp": NOW.isoformat(), "value": 1}]}, {"unit": "WH"}],
    ids=["no-unit", "no-values"],
)
async def test_energy_invalid(
    api: SolarEdgeV2, mock: aiointercept, payload: dict[str, Any]
) -> None:
    mock.get(url("/energy"), payload=payload)
    with pytest.raises(InvalidResponseError):
        await api.energy("123", START, NOW, Resolution.TOTAL)


# Telemetry


def metric(unit: str | None, *values: float | None) -> dict[str, Any]:
    samples = [
        {"timestamp": (START + timedelta(minutes=15 * i)).isoformat(), "value": value}
        for i, value in enumerate(values)
    ]
    return {"values": samples} if unit is None else {"unit": unit, "values": samples}


def readings(*values: float | None) -> list[Reading]:
    return [
        Reading(value, START + timedelta(minutes=15 * i))
        for i, value in enumerate(values)
    ]


@pytest.mark.asyncio
async def test_meter_telemetry(api: SolarEdgeV2, mock: aiointercept) -> None:
    meter = {
        "productionPower": metric("W", 2500, None),
        "consumptionPower": metric("KW", 1.8),
        "exportPower": metric(None, 700),
    }
    mock.get(url("/meters/telemetry"), payload={"meters": {"M1": meter}})
    assert await api.meter_telemetry("123", START, NOW) == {
        "M1": MeterTelemetry(
            production_power=readings(2500, None),
            consumption_power=readings(1800),
            import_power=[],
            export_power=readings(700),
            raw={},
        )
    }
    assert sent(mock)[0].query["resolution"] == "QUARTER_HOUR"


@pytest.mark.asyncio
async def test_storage_telemetry(api: SolarEdgeV2, mock: aiointercept) -> None:
    battery = {
        "chargePower": metric("W", 300),
        "dischargePower": metric("W", 0),
        "stateOfEnergy": metric("%", 65),
    }
    mock.get(url("/storage/telemetry"), payload={"storage": {"B1": battery}})
    result = await api.storage_telemetry("123", START, NOW)
    assert result == {
        "B1": BatteryTelemetry(
            charge_power=readings(300),
            discharge_power=readings(0),
            state_of_energy=readings(65),
            raw={},
        )
    }
    assert result["B1"].raw == battery


@pytest.mark.asyncio
async def test_telemetry_empty_site(api: SolarEdgeV2, mock: aiointercept) -> None:
    mock.get(url("/meters/telemetry"), payload={"meters": {}})
    mock.get(url("/storage/telemetry"), payload={"storage": {}})
    assert await api.meter_telemetry("123", START, NOW) == {}
    assert await api.storage_telemetry("123", START, NOW) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "meters",
    [
        None,
        [],
        {"M1": "x"},
        {"": {}},
        {"M1": {"productionPower": [1]}},
        {"M1": {"productionPower": metric("KWH", 1)}},
        {"M1": {"productionPower": {"unit": ["W"], "values": []}}},
        {"M1": {"productionPower": {"unit": "W"}}},
    ],
    ids=[
        "missing",
        "list",
        "not-a-meter",
        "blank-serial",
        "not-a-metric",
        "energy-unit",
        "unhashable-unit",
        "no-values",
    ],
)
async def test_meter_telemetry_invalid(
    api: SolarEdgeV2, mock: aiointercept, meters: Any
) -> None:
    mock.get(url("/meters/telemetry"), payload={"meters": meters})
    with pytest.raises(InvalidResponseError):
        await api.meter_telemetry("123", START, NOW)


@pytest.mark.asyncio
async def test_power_converts_kilowatts(api: SolarEdgeV2, mock: aiointercept) -> None:
    mock.get(
        url("/power"),
        payload={"unit": "KW", "values": [{"timestamp": NOW.isoformat(), "value": 2}]},
    )
    assert await api.power("123", START, NOW) == [Reading(2000, NOW)]


@pytest.mark.asyncio
async def test_energy_accepts_resolution_string(
    api: SolarEdgeV2, auth: Auth, mock: aiointercept
) -> None:
    mock.get(url("/energy"), payload={"unit": "WH", "values": []})
    assert await api.energy("123", START, NOW, "MONTH") == []  # type: ignore[arg-type]
    assert sent(mock)[0].query["resolution"] == "MONTH"
    with pytest.raises(ValueError):
        await api.energy("123", START, NOW, "FORTNIGHT")  # type: ignore[arg-type]
    auth.token.assert_awaited_once()


@pytest.mark.asyncio
async def test_token_errors_carry_request_info(
    session: aiohttp.ClientSession, mock: aiointercept
) -> None:
    mock.post(TOKEN_URL, status=400)
    with pytest.raises(AuthenticationError) as err:
        await async_request_token(session, {"grant_type": "authorization_code"})
    assert err.value.request_info is not None
    assert str(err.value.request_info.url) == TOKEN_URL


@pytest.mark.asyncio
async def test_api_errors_do_not_carry_request_info(
    api: SolarEdgeV2, mock: aiointercept
) -> None:
    # The request info of an API call holds the bearer token.
    mock.get(url(), status=401)
    with pytest.raises(AuthenticationError) as err:
        await api.site("123")
    assert err.value.request_info is None


@pytest.mark.asyncio
async def test_site_descriptive_fields_are_lenient(
    api: SolarEdgeV2, mock: aiointercept
) -> None:
    mock.get(
        url(),
        payload={"siteId": True, "peakPower": "big", "installationDate": "soon"},
    )
    site = await api.site("123")
    assert (site.site_id, site.peak_power, site.installation_date) == (None, None, None)


@pytest.mark.parametrize("value", [10**400, float("inf"), float("nan"), 1e308])
def test_models_reject_values_json_cannot_carry(value: float) -> None:
    # orjson already rejects these at decode time; the models still guard
    # against them for callers building models from Python values.
    assert Site.from_api({"peakPower": value}).peak_power is None
    with pytest.raises(InvalidResponseError):
        scaler(ENERGY_UNITS, "GWH")(value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body", ['{"energy": NaN}', '{"energy": 1' + "0" * 400 + "}"], ids=["nan", "huge"]
)
async def test_non_standard_json_is_invalid(
    api: SolarEdgeV2, mock: aiointercept, body: str
) -> None:
    mock.get(url("/lifetime-energy"), body=body, content_type="application/json")
    with pytest.raises(InvalidResponseError):
        await api.lifetime_energy("123")


@pytest.mark.asyncio
async def test_rate_limit_monthly_from_body(
    api: SolarEdgeV2, mock: aiointercept
) -> None:
    # Seen live: monthly exhaustion with only the per-minute headers.
    mock.get(
        url(),
        status=429,
        headers={"x-ratelimit-remaining-minute": "7"},
        body="Monthly credit limit reached",
    )
    with pytest.raises(RateLimitError) as err:
        await api.site("123")
    assert err.value.monthly_exhausted is True
    assert "Monthly" not in str(err.value)


class _ChunkedContent:
    """Serve a body a few bytes per read, as a slow connection might."""

    def __init__(self, body: bytes, fail: bool = False) -> None:
        self._body = body
        self._fail = fail

    async def read(self, n: int) -> bytes:
        if self._fail:
            raise aiohttp.ClientPayloadError("dropped")
        chunk, self._body = self._body[: min(n, 3)], self._body[min(n, 3) :]
        return chunk


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "monthly"),
    [
        (_ChunkedContent(b"Monthly credit limit reached"), True),
        (_ChunkedContent(b"x", fail=True), False),
        (_ChunkedContent(b"x" * 5000 + b"monthly"), False),
    ],
    ids=["split-body", "failed-read", "past-limit"],
)
async def test_rate_limit_body_read(content: _ChunkedContent, monthly: bool) -> None:
    response = Mock(status=429, headers={}, content=content)
    with pytest.raises(RateLimitError) as err:
        await _raise_for_status(response, (401,), None)
    assert err.value.monthly_exhausted is monthly


@pytest.mark.asyncio
async def test_request_building_errors_propagate(
    session: aiohttp.ClientSession, mock: aiointercept
) -> None:
    # A caller bug (here a header with a newline) is not a bad response.
    class BadAuth(AbstractAuth):
        async def async_get_access_token(self) -> str:
            return "bad\r\ntoken"

    mock.get(url(), payload={})
    with pytest.raises(ValueError) as err:
        await SolarEdgeV2(BadAuth(session)).site("123")
    assert not isinstance(err.value, SolarEdgeV2Error)


@pytest.mark.asyncio
async def test_token_request_without_request_info() -> None:
    """A response object without request_info, as in test doubles, still works."""

    class Response:
        status = 200
        headers: ClassVar[dict[str, str]] = {}

        async def json(self, loads: Any = None) -> dict[str, Any]:
            return {"access_token": "a", "expires_in": 60}

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

    session = Mock(request=Mock(return_value=Response()))
    token = await async_request_token(session, {"grant_type": "refresh_token"})
    assert token == {"access_token": "a", "expires_in": 60}
