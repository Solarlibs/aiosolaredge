"""HTTP transport and OAuth token requests for the V2 API."""

from __future__ import annotations

import asyncio
import math
from abc import ABC, abstractmethod
from collections.abc import Mapping
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout, ContentTypeError
from yarl import URL

from .exceptions import (
    AuthenticationError,
    InvalidResponseError,
    PermissionDeniedError,
    RateLimitError,
    SolarEdgeV2ConnectionError,
    SolarEdgeV2Error,
)

BASE_URL = URL("https://monitoringapi.solaredge.com/v2")
AUTHORIZE_URL = "https://connect.solaredge.com/authorize"
TOKEN_URL = str(BASE_URL / "oauth2" / "token")
#: The OAuth scope to request, ready for the ``scope`` authorize parameter.
SCOPE = "SITE_DATA DEVICE_DATA"

_TOKEN_TIMEOUT = ClientTimeout(total=30)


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

    async def get(self, url: URL, params: Any, timeout: ClientTimeout) -> Any:
        """Send an authenticated GET and return the decoded JSON."""
        token = await self.async_get_access_token()
        return await _request(
            self.session,
            "GET",
            url,
            timeout=timeout,
            headers={"Authorization": f"Bearer {token}"},
            params=params,
        )


async def async_request_token(
    session: ClientSession, data: Mapping[str, str]
) -> dict[str, Any]:
    """
    Send an OAuth token request and return the token.

    ``data`` holds the standard OAuth fields, such as ``grant_type``,
    ``code``, ``redirect_uri``, ``code_verifier`` or ``refresh_token``, plus
    ``client_id`` and ``client_secret``; SolarEdge takes them as JSON. A
    rejected code or refresh token raises ``AuthenticationError``. Errors from
    a response carry ``request_info`` for OAuth helpers that need it.
    """
    token = await _request(
        session,
        "POST",
        URL(TOKEN_URL),
        timeout=_TOKEN_TIMEOUT,
        json=dict(data),
        auth_statuses=(400, 401),
        with_request_info=True,
    )
    if not isinstance(token, dict) or not isinstance(token.get("access_token"), str):
        raise InvalidResponseError("Invalid token response")
    return token


async def _request(
    session: ClientSession,
    method: str,
    url: URL,
    *,
    timeout: ClientTimeout,
    auth_statuses: tuple[int, ...] = (401,),
    with_request_info: bool = False,
    **kwargs: Any,
) -> Any:
    """Send a request and return the decoded JSON, mapping every failure."""
    status = None
    request_info = None
    try:
        async with session.request(
            method,
            url,
            timeout=timeout,
            allow_redirects=False,
            raise_for_status=False,
            **kwargs,
        ) as response:
            status = response.status
            if with_request_info:
                request_info = response.request_info
            _raise_for_status(response, auth_statuses, request_info)
            return await response.json()
    # ContentTypeError is a ClientError, but means a bad response, not a
    # connection failure.
    except (ContentTypeError, ValueError):
        raise InvalidResponseError(
            "Invalid JSON response", http_status=status, request_info=request_info
        ) from None
    # asyncio.TimeoutError is only an alias of TimeoutError from Python 3.11.
    except (ClientError, TimeoutError, asyncio.TimeoutError):
        raise SolarEdgeV2ConnectionError(
            "Connection failed", http_status=status, request_info=request_info
        ) from None


def _raise_for_status(
    response: Any, auth_statuses: tuple[int, ...], request_info: Any
) -> None:
    status: int = response.status
    if status == 200:
        return
    if status in auth_statuses:
        raise AuthenticationError(
            "SolarEdge authentication rejected",
            http_status=status,
            request_info=request_info,
        )
    if status == 403:
        raise PermissionDeniedError(
            "SolarEdge access denied", http_status=status, request_info=request_info
        )
    if status == 429:
        headers = response.headers
        raise RateLimitError(
            _retry_after(headers.get("Retry-After")),
            headers.get("x-ratelimit-remaining-month", "").strip() == "0",
            request_info=request_info,
        )
    error = SolarEdgeV2ConnectionError if status >= 500 else SolarEdgeV2Error
    raise error(
        "SolarEdge request failed", http_status=status, request_info=request_info
    )


def _retry_after(value: str | None) -> float | None:
    """Parse Retry-After, which is either seconds or an HTTP date."""
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        pass
    else:
        return max(seconds, 0.0) if math.isfinite(seconds) else None
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max((when - datetime.now(timezone.utc)).total_seconds(), 0.0)


__all__ = [
    "AUTHORIZE_URL",
    "BASE_URL",
    "SCOPE",
    "TOKEN_URL",
    "AbstractAuth",
    "async_request_token",
]
