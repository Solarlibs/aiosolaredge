"""
Client for the SolarEdge Monitoring API V2 (Basic, read-only).

Authentication uses OAuth 2. The library knows the SolarEdge endpoints and
request format (``AUTHORIZE_URL``, ``TOKEN_URL``, ``SCOPES`` and
``async_request_token``), but does not store or refresh tokens: subclass
``AbstractAuth`` and return a valid access token from
``async_get_access_token``.

Responses are parsed into typed models that keep the API's field names.
Energy is reported in Wh and power in W, whatever unit the API used.
"""

from __future__ import annotations

import asyncio
import math
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import partial
from operator import attrgetter
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout, ContentTypeError
from yarl import URL

BASE_URL = URL("https://monitoringapi.solaredge.com/v2")
AUTHORIZE_URL = "https://connect.solaredge.com/authorize"
TOKEN_URL = str(BASE_URL / "oauth2" / "token")
SCOPES = ("SITE_DATA", "DEVICE_DATA")

_ENERGY_FACTORS = {"WH": 1, "KWH": 1000, "MWH": 1000000, "GWH": 1000000000}
_POWER_FACTORS = {None: 1, "W": 1, "KW": 1000}
_PERCENT_FACTORS = {None: 1, "%": 1}
_DEVICE_TYPES = {
    "INVERTER": "inverters",
    "METER": "meters",
    "BATTERY": "batteries",
    "GATEWAY": "gateways",
}
_DEVICE_PARAMS = tuple(("types", kind) for kind in _DEVICE_TYPES)
_BY_TIMESTAMP = attrgetter("timestamp")


class SolarEdgeV2Error(Exception):
    """A request failed; the message never includes tokens or response bodies."""

    def __init__(self, message: str = "", *, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


class AuthenticationError(SolarEdgeV2Error):
    """The access token or OAuth grant was rejected; the user must sign in."""


class PermissionDeniedError(SolarEdgeV2Error):
    """The site, scope or subscription does not allow this request."""


class SolarEdgeV2ConnectionError(SolarEdgeV2Error):
    """SolarEdge could not be reached or had a server error; try again later."""


class InvalidResponseError(SolarEdgeV2Error):
    """The response did not have the documented shape."""


class RateLimitError(SolarEdgeV2Error):
    """The request was throttled; nothing is retried automatically."""

    def __init__(self, retry_after: float | None, monthly_exhausted: bool) -> None:
        super().__init__("SolarEdge quota exceeded", http_status=429)
        #: Seconds to wait before the next request, when SolarEdge said.
        self.retry_after = retry_after
        #: True when the monthly allowance, not a short-term limit, ran out.
        self.monthly_exhausted = monthly_exhausted


@dataclass(frozen=True, slots=True)
class Reading:
    """A value and the time it was reported for: energy in Wh, power in W."""

    value: float | None
    timestamp: datetime


@dataclass(frozen=True, slots=True)
class Site:
    """A site's details. ``raw`` holds the full API object."""

    site_id: int | None
    name: str | None
    peak_power: float | None
    timezone: str | None
    activation_status: str | None
    installation_date: datetime | None
    raw: dict[str, Any] = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class Device:
    """
    An inverter, meter, battery or gateway. ``raw`` holds the full API object.

    A physical meter is listed once per role (``meter_type``, e.g. FeedIn and
    Purchased), and virtual (calculated) meters have no serial number.
    """

    type: str
    serial_number: str | None
    name: str | None
    manufacturer: str | None
    part_number: str | None
    firmware_version: str | None
    connected_to: str | None
    active: bool | None
    meter_type: str | None
    form: str | None
    raw: dict[str, Any] = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class Inventory:
    """The site's devices by type."""

    inverters: list[Device]
    meters: list[Device]
    batteries: list[Device]
    gateways: list[Device]


@dataclass(frozen=True, slots=True)
class Production:
    """Energy produced in a time range, in Wh; None when not reported."""

    total: float | None
    to_grid: float | None
    to_self_consumption: float | None
    to_storage: float | None


@dataclass(frozen=True, slots=True)
class Consumption:
    """Energy consumed in a time range, in Wh; None when not reported."""

    total: float | None
    from_grid: float | None
    from_pv: float | None
    from_storage: float | None


@dataclass(frozen=True, slots=True)
class Overview:
    """Energy totals for a time range; a section is None when not reported."""

    production: Production | None
    consumption: Consumption | None


@dataclass(frozen=True, slots=True)
class MeterTelemetry:
    """A meter's power samples in W, oldest first. ``raw`` holds the API object."""

    production_power: list[Reading]
    consumption_power: list[Reading]
    import_power: list[Reading]
    export_power: list[Reading]
    raw: dict[str, Any] = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class BatteryTelemetry:
    """
    A battery's samples, oldest first. ``raw`` holds the API object.

    Power is in W; ``state_of_energy`` is the charge level in percent.
    """

    charge_power: list[Reading]
    discharge_power: list[Reading]
    state_of_energy: list[Reading]
    raw: dict[str, Any] = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class BatteryEnergy:
    """A battery's lifetime charged and discharged counters, oldest first."""

    charged: list[Reading]
    discharged: list[Reading]


class AbstractAuth(ABC):
    """
    Provide the session and access token for the client.

    Subclass it and return a valid access token from
    ``async_get_access_token``, refreshing it when needed.
    """

    def __init__(self, session: ClientSession) -> None:
        self.session = session

    @abstractmethod
    async def async_get_access_token(self) -> str:
        """Return a valid access token."""


async def async_request_token(
    session: ClientSession, data: Mapping[str, str], timeout: float = 30
) -> dict[str, Any]:
    """
    Send an OAuth token request and return the token.

    ``data`` holds the standard OAuth fields, such as ``grant_type``,
    ``code``, ``redirect_uri``, ``code_verifier`` or ``refresh_token``, plus
    ``client_id`` and ``client_secret``; SolarEdge takes them as JSON. A
    rejected code or refresh token raises ``AuthenticationError``.
    """
    status = None
    try:
        async with session.post(
            TOKEN_URL,
            json=dict(data),
            headers={"Accept": "application/json"},
            timeout=ClientTimeout(total=timeout),
            allow_redirects=False,
            raise_for_status=False,
        ) as response:
            status = response.status
            if status in (400, 401):
                raise AuthenticationError(
                    "SolarEdge token request rejected", http_status=status
                )
            _raise_for_status(status, response.headers)
            token = await response.json()
    except (ContentTypeError, ValueError):
        raise InvalidResponseError("Invalid JSON response") from None
    except (ClientError, TimeoutError, asyncio.TimeoutError):
        raise SolarEdgeV2ConnectionError(
            "Connection failed", http_status=status
        ) from None
    if not isinstance(token, dict) or not isinstance(token.get("access_token"), str):
        raise InvalidResponseError("Invalid token response")
    return token


def _raise_for_status(status: int, headers: Mapping[str, str]) -> None:
    if status == 200:
        return
    if status == 401:
        raise AuthenticationError("SolarEdge authentication rejected", http_status=401)
    if status == 403:
        raise PermissionDeniedError("SolarEdge access denied", http_status=403)
    if status == 429:
        raise RateLimitError(
            _retry_after(headers.get("Retry-After")),
            headers.get("x-ratelimit-remaining-month", "").strip() == "0",
        )
    if status >= 500:
        raise SolarEdgeV2ConnectionError("SolarEdge server error", http_status=status)
    raise SolarEdgeV2Error("SolarEdge request failed", http_status=status)


def _retry_after(value: str | None) -> float | None:
    """Parse Retry-After, which is either seconds or an HTTP date."""
    if not value:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max((when - datetime.now(timezone.utc)).total_seconds(), 0.0)


def _timestamp(value: Any) -> datetime:
    if isinstance(value, str) and value.endswith("Z"):
        # Python 3.10's fromisoformat does not accept the Z suffix.
        value = value[:-1] + "+00:00"
    try:
        result = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        raise InvalidResponseError("Invalid timestamp") from None
    if result.utcoffset() is None:
        raise InvalidResponseError("Timestamp has no timezone")
    return result


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidResponseError("Invalid value")
    try:
        result = float(value)
    except OverflowError:
        raise InvalidResponseError("Invalid value") from None
    if not math.isfinite(result):
        raise InvalidResponseError("Invalid value")
    return result


def _optional(value: Any) -> float | None:
    return None if value is None else _number(value)


def _energy(value: Any, unit: Any) -> float | None:
    """Convert an energy value to Wh, keeping null as None."""
    try:
        factor = _ENERGY_FACTORS[unit]
    except (KeyError, TypeError):
        raise InvalidResponseError("Invalid energy unit") from None
    number = _optional(value)
    return None if number is None else _number(number * factor)


def _text(data: Any, key: str) -> str | None:
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, str) else None


def _readings(samples: Any, convert: Callable[[Any], float | None]) -> list[Reading]:
    """Parse ``[{"timestamp": ..., "value": ...}]`` samples, oldest first."""
    if not isinstance(samples, list):
        raise InvalidResponseError("Invalid samples")
    try:
        readings = [
            Reading(convert(item["value"]), _timestamp(item["timestamp"]))
            for item in samples
        ]
    except (KeyError, TypeError):
        raise InvalidResponseError("Invalid sample") from None
    readings.sort(key=_BY_TIMESTAMP)
    return readings


def _metric(
    data: dict[str, Any], key: str, factors: Mapping[Any, int]
) -> list[Reading]:
    """Parse a ``{"unit": ..., "values": [...]}`` metric; missing means no samples."""
    metric = data.get(key)
    if metric is None:
        return []
    if not isinstance(metric, dict):
        raise InvalidResponseError("Invalid metric")
    unit = metric.get("unit")
    if not isinstance(unit, (str, type(None))) or unit not in factors:
        raise InvalidResponseError("Invalid metric unit")
    factor = factors[unit]

    def convert(value: Any) -> float | None:
        number = _optional(value)
        return None if number is None else _number(number * factor)

    return _readings(metric.get("values"), convert)


def _by_serial(data: Any) -> dict[str, dict[str, Any]]:
    """Validate a ``{serial: {...}}`` mapping."""
    if not isinstance(data, dict) or not all(
        isinstance(serial, str) and serial and isinstance(item, dict)
        for serial, item in data.items()
    ):
        raise InvalidResponseError("Unexpected response shape")
    return data


def _section(part: Any) -> Callable[[str], float | None] | None:
    """Return a field-to-Wh reader for an overview section, or None."""
    if part is None:
        return None
    if not isinstance(part, dict):
        raise InvalidResponseError("Invalid overview section")
    unit = part.get("unit")
    return lambda key: _energy(part.get(key), unit)


def _production(part: Any) -> Production | None:
    if (wh := _section(part)) is None:
        return None
    return Production(
        total=wh("total"),
        to_grid=wh("toGrid"),
        to_self_consumption=wh("toSelfConsumption"),
        to_storage=wh("toStorage"),
    )


def _consumption(part: Any) -> Consumption | None:
    if (wh := _section(part)) is None:
        return None
    return Consumption(
        total=wh("total"),
        from_grid=wh("fromGrid"),
        from_pv=wh("fromPv"),
        from_storage=wh("fromStorage"),
    )


def _device(item: Any) -> Device:
    kind = item.get("type") if isinstance(item, dict) else None
    if not isinstance(kind, str) or kind not in _DEVICE_TYPES:
        raise InvalidResponseError("Invalid inventory device")
    active = item.get("active")
    return Device(
        type=kind,
        serial_number=_text(item, "serialNumber"),
        name=_text(item, "name"),
        manufacturer=_text(item, "manufacturer"),
        part_number=_text(item, "partNumber"),
        firmware_version=_text(item, "firmwareVersion"),
        connected_to=_text(item, "connectedTo"),
        active=active if isinstance(active, bool) else None,
        meter_type=_text(item, "meterType"),
        form=_text(item, "form"),
        raw=item,
    )


def _window(start: datetime, end: datetime) -> dict[str, str]:
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("Timezone-aware times are required")
    return {"from": start.isoformat(), "to": end.isoformat()}


def _site_url(site_id: int | str) -> URL:
    site_id = str(site_id)
    if not site_id.isascii() or not site_id.isdecimal():
        raise ValueError("Site ID must contain ASCII digits only")
    return BASE_URL / "sites" / site_id


class SolarEdgeV2:
    """Read-only client for the sites the access token can reach."""

    def __init__(self, auth: AbstractAuth, timeout: float = 30) -> None:
        self._auth = auth
        self._timeout = ClientTimeout(total=timeout)

    async def _get(self, url: URL, params: Any = None) -> Any:
        token = await self._auth.async_get_access_token()
        status = None
        try:
            async with self._auth.session.get(
                url,
                headers={"Authorization": f"Bearer {token}"},
                params=params,
                timeout=self._timeout,
                allow_redirects=False,
                raise_for_status=False,
            ) as response:
                status = response.status
                _raise_for_status(status, response.headers)
                return await response.json()
        # ContentTypeError is a ClientError, but means a bad response, not a
        # connection failure.
        except (ContentTypeError, ValueError):
            raise InvalidResponseError("Invalid JSON response") from None
        # asyncio.TimeoutError is only an alias of TimeoutError from Python 3.11.
        except (ClientError, TimeoutError, asyncio.TimeoutError):
            raise SolarEdgeV2ConnectionError(
                "Connection failed", http_status=status
            ) from None

    async def _get_dict(self, url: URL, params: Any = None) -> dict[str, Any]:
        data = await self._get(url, params)
        if not isinstance(data, dict):
            raise InvalidResponseError("Unexpected response shape")
        return data

    async def site(self, site_id: int | str) -> Site:
        """Return the site's details."""
        data = await self._get_dict(_site_url(site_id))
        site = data.get("siteId")
        peak_power = data.get("peakPower")
        installed = data.get("installationDate")
        return Site(
            site_id=site if type(site) is int else None,
            name=_text(data, "name"),
            peak_power=_optional(peak_power),
            timezone=_text(data.get("location"), "timezone"),
            activation_status=_text(data, "activationStatus"),
            installation_date=None if installed is None else _timestamp(installed),
            raw=data,
        )

    async def lifetime_energy(self, site_id: int | str) -> Reading:
        """Return the site's lifetime production counter, in Wh."""
        data = await self._get_dict(_site_url(site_id) / "lifetime-energy")
        try:
            value = _energy(data["energy"], data["unit"])
            timestamp = _timestamp(data["lastUpdateTime"])
        except KeyError:
            raise InvalidResponseError("Invalid lifetime energy response") from None
        return Reading(value, timestamp)

    async def power(
        self, site_id: int | str, start: datetime, end: datetime
    ) -> list[Reading]:
        """
        Return the site's 15-minute average power samples, in W, oldest first.

        These are averages over each quarter hour, not instantaneous readings.
        A sample the API reports as null stays None.
        """
        data = await self._get_dict(
            _site_url(site_id) / "power",
            {**_window(start, end), "resolution": "QUARTER_HOUR", "unit": "W"},
        )
        if data.get("unit") != "W" or data.get("resolution") != "QUARTER_HOUR":
            raise InvalidResponseError("Unexpected power unit or resolution")
        return _readings(data.get("values"), _optional)

    async def energy(
        self, site_id: int | str, start: datetime, end: datetime, resolution: str
    ) -> list[Reading]:
        """
        Return the site's production energy per period, in Wh, oldest first.

        ``resolution`` is the API's period, such as ``"QUARTER_HOUR"``,
        ``"HOUR"``, ``"DAY"``, ``"MONTH"`` or ``"TOTAL"`` (one value for the
        whole range). Each reading's timestamp is the start of its period.
        """
        data = await self._get_dict(
            _site_url(site_id) / "energy",
            {**_window(start, end), "resolution": resolution},
        )
        return _readings(data.get("values"), partial(_energy, unit=data.get("unit")))

    async def meter_telemetry(
        self, site_id: int | str, start: datetime, end: datetime
    ) -> dict[str, MeterTelemetry]:
        """
        Return each meter's 15-minute power samples, keyed by meter serial.

        Sites without meters, or whose meters report nothing, return ``{}``.
        """
        data = await self._get_dict(
            _site_url(site_id) / "meters" / "telemetry",
            {**_window(start, end), "resolution": "QUARTER_HOUR"},
        )
        return {
            serial: MeterTelemetry(
                production_power=_metric(meter, "productionPower", _POWER_FACTORS),
                consumption_power=_metric(meter, "consumptionPower", _POWER_FACTORS),
                import_power=_metric(meter, "importPower", _POWER_FACTORS),
                export_power=_metric(meter, "exportPower", _POWER_FACTORS),
                raw=meter,
            )
            for serial, meter in _by_serial(data.get("meters")).items()
        }

    async def storage_telemetry(
        self, site_id: int | str, start: datetime, end: datetime
    ) -> dict[str, BatteryTelemetry]:
        """
        Return each battery's 15-minute samples, keyed by battery serial.

        Sites without batteries return ``{}``.
        """
        data = await self._get_dict(
            _site_url(site_id) / "storage" / "telemetry",
            {**_window(start, end), "resolution": "QUARTER_HOUR"},
        )
        return {
            serial: BatteryTelemetry(
                charge_power=_metric(battery, "chargePower", _POWER_FACTORS),
                discharge_power=_metric(battery, "dischargePower", _POWER_FACTORS),
                state_of_energy=_metric(battery, "stateOfEnergy", _PERCENT_FACTORS),
                raw=battery,
            )
            for serial, battery in _by_serial(data.get("storage")).items()
        }

    async def overview(
        self, site_id: int | str, start: datetime, end: datetime
    ) -> Overview:
        """
        Return the site's energy totals between two times, in Wh.

        Pass a start in the site's timezone (``Site.timezone``) to get
        calendar day, month or year totals.
        """
        data = await self._get_dict(
            _site_url(site_id) / "overview", _window(start, end)
        )
        return Overview(
            production=_production(data.get("production")),
            consumption=_consumption(data.get("consumption")),
        )

    async def inventory(self, site_id: int | str) -> Inventory:
        """Return the site's inverters, meters, batteries and gateways."""
        data = await self._get(_site_url(site_id) / "devices", _DEVICE_PARAMS)
        if not isinstance(data, list):
            raise InvalidResponseError("Unexpected response shape")
        groups: dict[str, list[Device]] = {key: [] for key in _DEVICE_TYPES.values()}
        for item in data:
            device = _device(item)
            groups[_DEVICE_TYPES[device.type]].append(device)
        return Inventory(**groups)

    async def storage_lifetime_energy(
        self, site_id: int | str, start: datetime, end: datetime
    ) -> dict[str, BatteryEnergy]:
        """Return each battery's lifetime energy counters, keyed by serial number."""
        data = await self._get_dict(
            _site_url(site_id) / "storage" / "lifetime-energy", _window(start, end)
        )
        batteries = data.get("batteries")
        if not isinstance(batteries, list):
            raise InvalidResponseError("Missing battery counters")
        result: dict[str, BatteryEnergy] = {}
        for battery in batteries:
            serial = battery.get("serialNumber") if isinstance(battery, dict) else None
            if not isinstance(serial, str) or not serial or serial in result:
                raise InvalidResponseError("Invalid battery identity")
            wh = partial(_energy, unit=battery.get("unit"))
            result[serial] = BatteryEnergy(
                charged=_readings(battery.get("lifetimeEnergyCharged"), wh),
                discharged=_readings(battery.get("lifetimeEnergyDischarged"), wh),
            )
        return result
