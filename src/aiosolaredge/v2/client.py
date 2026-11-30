"""The V2 client: one method per Basic Monitoring endpoint."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from aiohttp import ClientTimeout

from .exceptions import InvalidResponseError
from .http import BASE_URL, AbstractAuth
from .models import (
    DEVICE_TYPES,
    ENERGY_UNITS,
    POWER_UNITS,
    BatteryEnergy,
    BatteryTelemetry,
    Inventory,
    MeterTelemetry,
    Overview,
    Reading,
    Resolution,
    Site,
    readings,
    scaler,
    timestamp,
)

if TYPE_CHECKING:
    from datetime import datetime

    from yarl import URL

_DEVICE_PARAMS = tuple(("types", kind) for kind in DEVICE_TYPES)


class SolarEdgeV2:
    """Read-only client for the sites the access token can reach."""

    def __init__(self, auth: AbstractAuth, timeout: float = 30) -> None:
        self._auth = auth
        self._timeout = ClientTimeout(total=timeout)

    async def _get(self, url: URL, params: Any = None) -> Any:
        return await self._auth.get(url, params, self._timeout)

    async def _get_dict(self, url: URL, params: Any = None) -> dict[str, Any]:
        data = await self._get(url, params)
        if not isinstance(data, dict):
            raise InvalidResponseError("Unexpected response shape")
        return data

    async def _by_serial(
        self, url: URL, start: datetime, end: datetime, key: str
    ) -> dict[str, dict[str, Any]]:
        """Fetch a 15-minute telemetry response keyed by device serial."""
        data = await self._get_dict(url, _window(start, end, "QUARTER_HOUR"))
        devices = data.get(key)
        if not isinstance(devices, dict) or not all(
            isinstance(serial, str) and serial and isinstance(item, dict)
            for serial, item in devices.items()
        ):
            raise InvalidResponseError("Unexpected response shape")
        return devices

    async def site(self, site_id: int | str) -> Site:
        """Return the site's details."""
        return Site.from_api(await self._get_dict(_site_url(site_id)))

    async def inventory(self, site_id: int | str) -> Inventory:
        """Return the site's inverters, meters, batteries and gateways."""
        return Inventory.from_api(
            await self._get(_site_url(site_id) / "devices", _DEVICE_PARAMS)
        )

    async def lifetime_energy(self, site_id: int | str) -> Reading:
        """Return the site's lifetime production counter, in Wh."""
        data = await self._get_dict(_site_url(site_id) / "lifetime-energy")
        try:
            value = scaler(ENERGY_UNITS, data["unit"])(data["energy"])
            updated = timestamp(data["lastUpdateTime"])
        except KeyError:
            raise InvalidResponseError("Invalid lifetime energy response") from None
        return Reading(value, updated)

    async def energy(
        self,
        site_id: int | str,
        start: datetime,
        end: datetime,
        resolution: Resolution,
    ) -> list[Reading]:
        """
        Return the site's production energy per period, in Wh, oldest first.

        Each reading's timestamp is the start of its period;
        ``Resolution.TOTAL`` returns one reading for the whole range.
        """
        data = await self._get_dict(
            _site_url(site_id) / "energy",
            _window(start, end, Resolution(resolution).value),
        )
        return readings(data.get("values"), scaler(ENERGY_UNITS, data.get("unit")))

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
            {**_window(start, end, "QUARTER_HOUR"), "unit": "W"},
        )
        return readings(data.get("values"), scaler(POWER_UNITS, data.get("unit")))

    async def overview(
        self, site_id: int | str, start: datetime, end: datetime
    ) -> Overview:
        """
        Return the site's energy totals between two times, in Wh.

        Pass a start in the site's timezone (``Site.timezone``) to get
        calendar day, month or year totals.
        """
        return Overview.from_api(
            await self._get_dict(_site_url(site_id) / "overview", _window(start, end))
        )

    async def meter_telemetry(
        self, site_id: int | str, start: datetime, end: datetime
    ) -> dict[str, MeterTelemetry]:
        """
        Return each meter's 15-minute power samples, keyed by meter serial.

        Sites without meters, or whose meters report nothing, return ``{}``.
        """
        meters = await self._by_serial(
            _site_url(site_id) / "meters" / "telemetry", start, end, "meters"
        )
        return {serial: MeterTelemetry.from_api(m) for serial, m in meters.items()}

    async def storage_telemetry(
        self, site_id: int | str, start: datetime, end: datetime
    ) -> dict[str, BatteryTelemetry]:
        """
        Return each battery's 15-minute samples, keyed by battery serial.

        Sites without batteries return ``{}``.
        """
        batteries = await self._by_serial(
            _site_url(site_id) / "storage" / "telemetry", start, end, "storage"
        )
        return {serial: BatteryTelemetry.from_api(b) for serial, b in batteries.items()}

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
            result[serial] = BatteryEnergy.from_api(battery)
        return result


def _window(
    start: datetime, end: datetime, resolution: str | None = None
) -> dict[str, str]:
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("Timezone-aware times are required")
    params = {"from": start.isoformat(), "to": end.isoformat()}
    if resolution is not None:
        params["resolution"] = resolution
    return params


def _site_url(site_id: int | str) -> URL:
    site_id = str(site_id)
    if not site_id.isascii() or not site_id.isdecimal():
        raise ValueError("Site ID must contain ASCII digits only")
    return BASE_URL / "sites" / site_id
