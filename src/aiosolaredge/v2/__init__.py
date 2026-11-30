"""
Client for the SolarEdge Monitoring API V2 (Basic, read-only).

Authentication uses OAuth 2. The library knows the SolarEdge endpoints and
request format (``AUTHORIZE_URL``, ``TOKEN_URL``, ``SCOPE`` and
``async_request_token``) but does not store or refresh tokens: subclass
``AbstractAuth`` and return a valid access token from
``async_get_access_token``.
"""

from .client import SolarEdgeV2
from .exceptions import (
    AuthenticationError,
    InvalidResponseError,
    PermissionDeniedError,
    RateLimitError,
    SolarEdgeV2ConnectionError,
    SolarEdgeV2Error,
)
from .http import AUTHORIZE_URL, SCOPE, TOKEN_URL, AbstractAuth, async_request_token
from .models import (
    BatteryEnergy,
    BatteryTelemetry,
    Consumption,
    Device,
    Inventory,
    MeterTelemetry,
    Overview,
    Production,
    Reading,
    Resolution,
    Site,
)

__all__ = [
    "AUTHORIZE_URL",
    "SCOPE",
    "TOKEN_URL",
    "AbstractAuth",
    "AuthenticationError",
    "BatteryEnergy",
    "BatteryTelemetry",
    "Consumption",
    "Device",
    "InvalidResponseError",
    "Inventory",
    "MeterTelemetry",
    "Overview",
    "PermissionDeniedError",
    "Production",
    "RateLimitError",
    "Reading",
    "Resolution",
    "Site",
    "SolarEdgeV2",
    "SolarEdgeV2ConnectionError",
    "SolarEdgeV2Error",
    "async_request_token",
]
