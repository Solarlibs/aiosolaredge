"""
Typed models for V2 responses.

Models keep the API's field names (in snake case) and structure. Energy is in
Wh and power in W, whatever unit the API used. Descriptive fields that are
missing or malformed become None; malformed measurements raise
``InvalidResponseError``. Models built from an API object keep it in ``raw``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from functools import partial
from operator import attrgetter
from typing import Any

from .exceptions import InvalidResponseError

ENERGY_UNITS = {"WH": 1, "KWH": 1000, "MWH": 1000000, "GWH": 1000000000}
POWER_UNITS = {None: 1, "W": 1, "KW": 1000}
PERCENT_UNITS = {None: 1, "%": 1}
DEVICE_TYPES = {
    "INVERTER": "inverters",
    "METER": "meters",
    "BATTERY": "batteries",
    "GATEWAY": "gateways",
}


class Resolution(str, Enum):
    """The period each value of an ``energy`` request covers."""

    QUARTER_HOUR = "QUARTER_HOUR"
    HOUR = "HOUR"
    DAY = "DAY"
    WEEK = "WEEK"
    MONTH = "MONTH"
    YEAR = "YEAR"
    TOTAL = "TOTAL"


@dataclass(frozen=True, slots=True)
class Reading:
    """A value and the time it was reported for: energy in Wh, power in W."""

    value: float | None
    timestamp: datetime


@dataclass(frozen=True, slots=True)
class Site:
    """A site's details."""

    site_id: int | None
    name: str | None
    peak_power: float | None
    timezone: str | None
    activation_status: str | None
    installation_date: datetime | None
    raw: dict[str, Any] = field(repr=False, compare=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Site:
        """Build a Site from the API object."""
        site_id = data.get("siteId")
        peak_power = data.get("peakPower")
        return cls(
            site_id=site_id if type(site_id) is int else None,
            name=_text(data, "name"),
            peak_power=(
                float(peak_power)
                if isinstance(peak_power, (int, float))
                and not isinstance(peak_power, bool)
                else None
            ),
            timezone=_text(data.get("location"), "timezone"),
            activation_status=_text(data, "activationStatus"),
            installation_date=_lenient_timestamp(data.get("installationDate")),
            raw=data,
        )


@dataclass(frozen=True, slots=True)
class Device:
    """
    An inverter, meter, battery or gateway.

    A physical meter is listed once per role (``meter_type``, e.g. FeedIn and
    Purchased). Virtual (calculated) meters have no serial number; identify
    them by ``meter_type``.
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

    @classmethod
    def from_api(cls, data: Any) -> Device:
        """Build a Device from the API object."""
        kind = data.get("type") if isinstance(data, dict) else None
        if not isinstance(kind, str) or kind not in DEVICE_TYPES:
            raise InvalidResponseError("Invalid inventory device")
        active = data.get("active")
        return cls(
            type=kind,
            serial_number=_text(data, "serialNumber"),
            name=_text(data, "name"),
            manufacturer=_text(data, "manufacturer"),
            part_number=_text(data, "partNumber"),
            firmware_version=_text(data, "firmwareVersion"),
            connected_to=_text(data, "connectedTo"),
            active=active if isinstance(active, bool) else None,
            meter_type=_text(data, "meterType"),
            form=_text(data, "form"),
            raw=data,
        )


@dataclass(frozen=True, slots=True)
class Inventory:
    """The site's devices by type."""

    inverters: list[Device]
    meters: list[Device]
    batteries: list[Device]
    gateways: list[Device]

    @classmethod
    def from_api(cls, data: Any) -> Inventory:
        """Build a Inventory from the API object."""
        if not isinstance(data, list):
            raise InvalidResponseError("Unexpected response shape")
        groups: dict[str, list[Device]] = {key: [] for key in DEVICE_TYPES.values()}
        for item in data:
            device = Device.from_api(item)
            groups[DEVICE_TYPES[device.type]].append(device)
        return cls(**groups)


@dataclass(frozen=True, slots=True)
class Production:
    """Energy produced in a time range, in Wh; None when not reported."""

    total: float | None
    to_grid: float | None
    to_self_consumption: float | None
    to_storage: float | None
    raw: dict[str, Any] = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class Consumption:
    """Energy consumed in a time range, in Wh; None when not reported."""

    total: float | None
    from_grid: float | None
    from_pv: float | None
    from_storage: float | None
    raw: dict[str, Any] = field(repr=False, compare=False)


_PRODUCTION_FIELDS = {
    "total": "total",
    "to_grid": "toGrid",
    "to_self_consumption": "toSelfConsumption",
    "to_storage": "toStorage",
}
_CONSUMPTION_FIELDS = {
    "total": "total",
    "from_grid": "fromGrid",
    "from_pv": "fromPv",
    "from_storage": "fromStorage",
}


@dataclass(frozen=True, slots=True)
class Overview:
    """Energy totals for a time range; a section is None when not reported."""

    production: Production | None
    consumption: Consumption | None
    raw: dict[str, Any] = field(repr=False, compare=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Overview:
        """Build a Overview from the API object."""
        return cls(
            production=_section(data.get("production"), Production, _PRODUCTION_FIELDS),
            consumption=_section(
                data.get("consumption"), Consumption, _CONSUMPTION_FIELDS
            ),
            raw=data,
        )


@dataclass(frozen=True, slots=True)
class BatteryEnergy:
    """A battery's lifetime charged and discharged counters, oldest first."""

    charged: list[Reading]
    discharged: list[Reading]
    raw: dict[str, Any] = field(repr=False, compare=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> BatteryEnergy:
        """Build a BatteryEnergy from the API object."""
        convert = scaler(ENERGY_UNITS, data.get("unit"))
        return cls(
            charged=readings(data.get("lifetimeEnergyCharged"), convert),
            discharged=readings(data.get("lifetimeEnergyDischarged"), convert),
            raw=data,
        )


@dataclass(frozen=True, slots=True)
class MeterTelemetry:
    """A meter's power samples in W, oldest first."""

    production_power: list[Reading]
    consumption_power: list[Reading]
    import_power: list[Reading]
    export_power: list[Reading]
    raw: dict[str, Any] = field(repr=False, compare=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> MeterTelemetry:
        """Build a MeterTelemetry from the API object."""
        return cls(
            production_power=_metric(data, "productionPower"),
            consumption_power=_metric(data, "consumptionPower"),
            import_power=_metric(data, "importPower"),
            export_power=_metric(data, "exportPower"),
            raw=data,
        )


@dataclass(frozen=True, slots=True)
class BatteryTelemetry:
    """A battery's samples, oldest first: power in W, charge level in percent."""

    charge_power: list[Reading]
    discharge_power: list[Reading]
    state_of_energy: list[Reading]
    raw: dict[str, Any] = field(repr=False, compare=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> BatteryTelemetry:
        """Build a BatteryTelemetry from the API object."""
        return cls(
            charge_power=_metric(data, "chargePower"),
            discharge_power=_metric(data, "dischargePower"),
            state_of_energy=_metric(data, "stateOfEnergy", PERCENT_UNITS),
            raw=data,
        )


def timestamp(value: Any) -> datetime:
    """Parse an ISO 8601 timestamp that must carry a timezone."""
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


def number(value: Any) -> float:
    """Return a finite number, or raise ``InvalidResponseError``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidResponseError("Invalid value")
    try:
        result = float(value)
    except OverflowError:
        raise InvalidResponseError("Invalid value") from None
    if not math.isfinite(result):
        raise InvalidResponseError("Invalid value")
    return result


def _scale(value: Any, factor: int) -> float | None:
    if value is None:
        return None
    result = number(value) * factor
    if not math.isfinite(result):
        raise InvalidResponseError("Invalid value")
    return result


def scaler(units: Mapping[Any, int], unit: Any) -> Callable[[Any], float | None]:
    """Return a converter from ``unit`` to Wh or W; None stays None."""
    try:
        factor = units[unit]
    except (KeyError, TypeError):
        raise InvalidResponseError("Invalid unit") from None
    return partial(_scale, factor=factor)


_BY_TIMESTAMP = attrgetter("timestamp")


def readings(samples: Any, convert: Callable[[Any], float | None]) -> list[Reading]:
    """Parse ``[{"timestamp": ..., "value": ...}]`` samples, oldest first."""
    if not isinstance(samples, list):
        raise InvalidResponseError("Invalid samples")
    try:
        result = [
            Reading(convert(item["value"]), timestamp(item["timestamp"]))
            for item in samples
        ]
    except (KeyError, TypeError):
        raise InvalidResponseError("Invalid sample") from None
    result.sort(key=_BY_TIMESTAMP)
    return result


def _metric(
    data: dict[str, Any], key: str, units: Mapping[Any, int] = POWER_UNITS
) -> list[Reading]:
    """Parse a ``{"unit": ..., "values": [...]}`` metric; missing means no samples."""
    metric = data.get(key)
    if metric is None:
        return []
    if not isinstance(metric, dict):
        raise InvalidResponseError("Invalid metric")
    return readings(metric.get("values"), scaler(units, metric.get("unit")))


def _section(part: Any, cls: Any, fields: dict[str, str]) -> Any:
    if part is None:
        return None
    if not isinstance(part, dict):
        raise InvalidResponseError("Invalid overview section")
    convert = scaler(ENERGY_UNITS, part.get("unit"))
    return cls(
        **{name: convert(part.get(key)) for name, key in fields.items()}, raw=part
    )


def _text(data: Any, key: str) -> str | None:
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, str) else None


def _lenient_timestamp(value: Any) -> datetime | None:
    try:
        return timestamp(value)
    except InvalidResponseError:
        return None
