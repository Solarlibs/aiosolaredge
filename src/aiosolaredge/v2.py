"""
Read-only client for the SolarEdge Basic Monitoring API V2.

The caller owns the OAuth token: it passes a coroutine that returns a valid
access token, and handles refresh and storage itself. Values come back as the
API reports them, converted to Wh and W. Daily deltas, totals and other
derived values are left to the caller.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout, ContentTypeError
from yarl import URL

BASE_URL = URL("https://monitoringapi.solaredge.com/v2")
ENERGY_FACTORS = {"WH": 1, "KWH": 1000, "MWH": 1000000, "GWH": 1000000000}
DEVICE_TYPES = {
    "inverters": "INVERTER",
    "meters": "METER",
    "batteries": "BATTERY",
    "gateways": "GATEWAY",
}
_DEVICE_KEYS = {kind: key for key, kind in DEVICE_TYPES.items()}
_DEVICE_PARAMS = tuple(("types", kind) for kind in DEVICE_TYPES.values())
_DEVICE_FIELDS = (
    "serialNumber",
    "manufacturer",
    "model",
    "firmware",
    "nameplate",
    "type",
    "active",
    "meterType",
    "form",
)
_QUOTA_HEADERS = tuple(
    f"x-ratelimit-{field}-{axis}"
    for axis in ("minute", "month", "second")
    for field in ("limit", "remaining")
)


class SolarEdgeV2Error(Exception):
    """A request failed; the message never includes tokens or response bodies."""

    def __init__(self, message: str = "", *, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


class AuthenticationError(SolarEdgeV2Error):
    """The access token was rejected."""


class PermissionDeniedError(SolarEdgeV2Error):
    """The site, scope or subscription does not allow this request."""


class InvalidResponseError(SolarEdgeV2Error):
    """The response did not have the documented shape."""


class RateLimitError(SolarEdgeV2Error):
    """The request was throttled; nothing is retried automatically."""

    def __init__(self, retry_after: str | None, quota: dict[str, int]) -> None:
        super().__init__("SolarEdge quota exceeded", http_status=429)
        self.retry_after = retry_after
        self.quota = quota

    @property
    def monthly_exhausted(self) -> bool:
        """Return True when the monthly quota, not a short-term one, ran out."""
        return self.quota.get("x-ratelimit-remaining-month") == 0


@dataclass(frozen=True, slots=True)
class Reading:
    """A value and the time the API reported it for, in Wh or W."""

    value: float | None
    timestamp: datetime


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
    if not math.isfinite(result) or result < 0:
        raise InvalidResponseError("Invalid value")
    return result


def _energy(value: Any, unit: Any) -> float | None:
    """Convert an energy value to Wh, keeping null as None."""
    try:
        factor = ENERGY_FACTORS[unit]
    except (KeyError, TypeError):
        raise InvalidResponseError("Invalid energy unit") from None
    return None if value is None else _number(_number(value) * factor)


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
    readings.sort(key=lambda reading: reading.timestamp)
    return readings


def _power(value: Any) -> float | None:
    return None if value is None else _number(value)


def _window(start: datetime, end: datetime) -> dict[str, str]:
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("Timezone-aware times are required")
    return {"from": start.isoformat(), "to": end.isoformat()}


def _site_url(site_id: str) -> URL:
    if not site_id.isascii() or not site_id.isdecimal():
        raise ValueError("Site ID must contain ASCII digits only")
    return BASE_URL / "sites" / site_id


def _quota(headers: Mapping[str, str]) -> dict[str, int]:
    quota = {}
    for key in _QUOTA_HEADERS:
        try:
            value = int(headers.get(key, ""))
        except ValueError:
            continue
        if value >= 0:
            quota[key] = value
    return quota


class SolarEdgeV2:
    """Read-only client for one or more sites the token can access."""

    def __init__(
        self,
        session: ClientSession,
        access_token: Callable[[], Awaitable[str]],
        timeout: float = 30,
    ) -> None:
        self._session = session
        self._access_token = access_token
        self._timeout = ClientTimeout(total=timeout)

    async def _get(self, url: URL, params: Any = None) -> Any:
        token = await self._access_token()
        status = None
        try:
            async with self._session.get(
                url,
                headers={"Authorization": f"Bearer {token}"},
                params=params,
                timeout=self._timeout,
                allow_redirects=False,
                raise_for_status=False,
            ) as response:
                status = response.status
                if status == 401:
                    raise AuthenticationError(
                        "SolarEdge authentication rejected", http_status=status
                    )
                if status == 403:
                    raise PermissionDeniedError(
                        "SolarEdge access denied", http_status=status
                    )
                if status == 429:
                    raise RateLimitError(
                        response.headers.get("Retry-After"), _quota(response.headers)
                    )
                if status != 200:
                    raise SolarEdgeV2Error(
                        "SolarEdge request failed", http_status=status
                    )
                return await response.json()
        # ContentTypeError is a ClientError, but means a bad response, not a
        # connection failure.
        except (ContentTypeError, ValueError):
            raise InvalidResponseError("Invalid JSON response") from None
        # asyncio.TimeoutError is only an alias of TimeoutError from Python 3.11.
        except (ClientError, TimeoutError, asyncio.TimeoutError):
            raise SolarEdgeV2Error("Connection failed", http_status=status) from None

    async def _get_dict(self, url: URL, params: Any = None) -> dict[str, Any]:
        data = await self._get(url, params)
        if not isinstance(data, dict):
            raise InvalidResponseError("Unexpected response shape")
        return data

    async def site(self, site_id: str) -> dict[str, Any]:
        """Return the site details."""
        return await self._get_dict(_site_url(site_id))

    async def lifetime_energy(self, site_id: str) -> Reading:
        """Return the site's lifetime production counter, in Wh."""
        data = await self._get_dict(_site_url(site_id) / "lifetime-energy")
        try:
            value = _energy(data["energy"], data["unit"])
            timestamp = _timestamp(data["lastUpdateTime"])
        except KeyError:
            raise InvalidResponseError("Invalid lifetime energy response") from None
        if value is None:
            raise InvalidResponseError("Missing lifetime energy")
        return Reading(value, timestamp)

    async def power(
        self, site_id: str, start: datetime, end: datetime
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
        return _readings(data.get("values"), _power)

    async def overview(
        self, site_id: str, start: datetime, end: datetime
    ) -> dict[str, dict[str, float | None] | None]:
        """
        Return the site's energy totals between two times, in Wh.

        The result has ``production`` and ``consumption`` sections that map the
        API's field names (``total``, ``toGrid``, ``fromGrid``, ...) to values.
        A section the API leaves out or reports as null is None.
        """
        data = await self._get_dict(
            _site_url(site_id) / "overview", _window(start, end)
        )
        result: dict[str, dict[str, float | None] | None] = {}
        for section in ("production", "consumption"):
            part = data.get(section)
            if part is None:
                result[section] = None
                continue
            if not isinstance(part, dict):
                raise InvalidResponseError("Invalid overview section")
            unit = part.get("unit")
            result[section] = {
                field: _energy(value, unit)
                for field, value in part.items()
                if field != "unit"
            }
        return result

    async def inventory(self, site_id: str) -> dict[str, list[dict[str, Any]]]:
        """
        Return the site's inverters, meters, batteries and gateways.

        A physical meter is listed once per role (``meterType``, e.g. FeedIn
        and Purchased), and virtual (calculated) meters have no serial number.
        Every other device has a unique serial number.
        """
        data = await self._get(_site_url(site_id) / "devices", _DEVICE_PARAMS)
        if not isinstance(data, list):
            raise InvalidResponseError("Unexpected response shape")
        result: dict[str, list[dict[str, Any]]] = {key: [] for key in DEVICE_TYPES}
        seen: set[tuple[Any, ...]] = set()
        for item in data:
            if not isinstance(item, dict):
                raise InvalidResponseError("Invalid inventory device")
            kind = item.get("type")
            key = _DEVICE_KEYS.get(kind) if isinstance(kind, str) else None
            serial = item.get("serialNumber")
            meter_type = item.get("meterType")
            if kind == "METER" and not (
                isinstance(meter_type, str) and meter_type.strip()
            ):
                raise InvalidResponseError("Invalid inventory device")
            virtual_meter = kind == "METER" and item.get("form") == "virtual"
            if not (isinstance(serial, str) and serial) and not (
                virtual_meter and serial is None
            ):
                raise InvalidResponseError("Invalid inventory device")
            identity = (kind, serial, meter_type if kind == "METER" else None)
            if key is None or identity in seen:
                raise InvalidResponseError("Unexpected or duplicate inventory device")
            seen.add(identity)
            result[key].append(
                {field: item[field] for field in _DEVICE_FIELDS if field in item}
            )
        return result

    async def storage_lifetime_energy(
        self, site_id: str, start: datetime, end: datetime
    ) -> dict[str, dict[str, list[Reading]]]:
        """
        Return each battery's lifetime charged and discharged counters, in Wh.

        Keyed by battery serial number. Each battery has ``charged`` and
        ``discharged`` lists of samples, oldest first.
        """
        data = await self._get_dict(
            _site_url(site_id) / "storage" / "lifetime-energy", _window(start, end)
        )
        batteries = data.get("batteries")
        if not isinstance(batteries, list):
            raise InvalidResponseError("Missing battery counters")
        result: dict[str, dict[str, list[Reading]]] = {}
        for battery in batteries:
            serial = battery.get("serialNumber") if isinstance(battery, dict) else None
            if not isinstance(serial, str) or not serial.strip() or serial in result:
                raise InvalidResponseError("Invalid battery identity")
            energy = partial(_energy, unit=battery.get("unit"))
            result[serial] = {
                "charged": _readings(battery.get("lifetimeEnergyCharged"), energy),
                "discharged": _readings(
                    battery.get("lifetimeEnergyDischarged"), energy
                ),
            }
        return result
