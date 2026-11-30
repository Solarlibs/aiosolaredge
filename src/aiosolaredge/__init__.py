from __future__ import annotations

__version__ = "1.0.2"

from .solaredge import SolarEdge
from .v2 import (
    AuthenticationError,
    InvalidResponseError,
    PermissionDeniedError,
    RateLimitError,
    Reading,
    SolarEdgeV2,
    SolarEdgeV2Error,
)

__all__ = [
    "AuthenticationError",
    "InvalidResponseError",
    "PermissionDeniedError",
    "RateLimitError",
    "Reading",
    "SolarEdge",
    "SolarEdgeV2",
    "SolarEdgeV2Error",
]
