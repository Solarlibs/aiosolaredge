"""Errors raised by the V2 client."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aiohttp import RequestInfo


class SolarEdgeV2Error(Exception):
    """
    A request failed; the message never includes tokens or response bodies.

    ``http_status`` is the response status, when there was a response.
    ``request_info`` is set only for token requests (which carry no bearer
    token), so an OAuth helper can map the failure itself.
    """

    def __init__(
        self,
        message: str = "",
        *,
        http_status: int | None = None,
        request_info: RequestInfo | None = None,
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.request_info = request_info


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

    def __init__(
        self,
        retry_after: float | None,
        monthly_exhausted: bool,
        *,
        request_info: RequestInfo | None = None,
    ) -> None:
        super().__init__(
            "SolarEdge quota exceeded", http_status=429, request_info=request_info
        )
        #: Seconds to wait before the next request, when SolarEdge said.
        self.retry_after = retry_after
        #: True when the monthly allowance, not a short-term limit, ran out.
        self.monthly_exhausted = monthly_exhausted
