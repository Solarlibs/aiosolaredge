from __future__ import annotations

__version__ = "1.0.2"

from .solaredge import SolarEdge
from .v2 import AbstractAuth, SolarEdgeV2, SolarEdgeV2Error

__all__ = ["AbstractAuth", "SolarEdge", "SolarEdgeV2", "SolarEdgeV2Error"]
