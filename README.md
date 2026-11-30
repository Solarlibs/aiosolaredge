# Asyncio SolarEdge

<p align="center">
  <a href="https://github.com/Solarlibs/aiosolaredge/actions/workflows/ci.yml?query=branch%3Amain">
    <img src="https://img.shields.io/github/actions/workflow/status/Solarlibs/aiosolaredge/ci.yml?branch=main&label=CI&logo=github&style=flat-square" alt="CI Status" >
  </a>
  <a href="https://aiosolaredge.readthedocs.io">
    <img src="https://img.shields.io/readthedocs/aiosolaredge.svg?logo=read-the-docs&logoColor=fff&style=flat-square" alt="Documentation Status">
  </a>
  <a href="https://codecov.io/gh/Solarlibs/aiosolaredge">
    <img src="https://img.shields.io/codecov/c/github/Solarlibs/aiosolaredge.svg?logo=codecov&logoColor=fff&style=flat-square" alt="Test coverage percentage">
  </a>
</p>
<p align="center">
  <a href="https://python-poetry.org/">
    <img src="https://img.shields.io/badge/packaging-poetry-299bd7?style=flat-square&logo=data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAA4AAAASCAYAAABrXO8xAAAACXBIWXMAAAsTAAALEwEAmpwYAAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAJJSURBVHgBfZLPa1NBEMe/s7tNXoxW1KJQKaUHkXhQvHgW6UHQQ09CBS/6V3hKc/AP8CqCrUcpmop3Cx48eDB4yEECjVQrlZb80CRN8t6OM/teagVxYZi38+Yz853dJbzoMV3MM8cJUcLMSUKIE8AzQ2PieZzFxEJOHMOgMQQ+dUgSAckNXhapU/NMhDSWLs1B24A8sO1xrN4NECkcAC9ASkiIJc6k5TRiUDPhnyMMdhKc+Zx19l6SgyeW76BEONY9exVQMzKExGKwwPsCzza7KGSSWRWEQhyEaDXp6ZHEr416ygbiKYOd7TEWvvcQIeusHYMJGhTwF9y7sGnSwaWyFAiyoxzqW0PM/RjghPxF2pWReAowTEXnDh0xgcLs8l2YQmOrj3N7ByiqEoH0cARs4u78WgAVkoEDIDoOi3AkcLOHU60RIg5wC4ZuTC7FaHKQm8Hq1fQuSOBvX/sodmNJSB5geaF5CPIkUeecdMxieoRO5jz9bheL6/tXjrwCyX/UYBUcjCaWHljx1xiX6z9xEjkYAzbGVnB8pvLmyXm9ep+W8CmsSHQQY77Zx1zboxAV0w7ybMhQmfqdmmw3nEp1I0Z+FGO6M8LZdoyZnuzzBdjISicKRnpxzI9fPb+0oYXsNdyi+d3h9bm9MWYHFtPeIZfLwzmFDKy1ai3p+PDls1Llz4yyFpferxjnyjJDSEy9CaCx5m2cJPerq6Xm34eTrZt3PqxYO1XOwDYZrFlH1fWnpU38Y9HRze3lj0vOujZcXKuuXm3jP+s3KbZVra7y2EAAAAAASUVORK5CYII=" alt="Poetry">
  </a>
  <a href="https://github.com/astral-sh/ruff">
    <img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json&style=flat-square" alt="Ruff">
  </a>
  <a href="https://github.com/pre-commit/pre-commit">
    <img src="https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit&logoColor=white&style=flat-square" alt="pre-commit">
  </a>
</p>
<p align="center">
  <a href="https://pypi.org/project/aiosolaredge/">
    <img src="https://img.shields.io/pypi/v/aiosolaredge.svg?logo=python&logoColor=fff&style=flat-square" alt="PyPI Version">
  </a>
  <img src="https://img.shields.io/pypi/pyversions/aiosolaredge.svg?style=flat-square&logo=python&amp;logoColor=fff" alt="Supported Python versions">
  <img src="https://img.shields.io/pypi/l/aiosolaredge.svg?style=flat-square" alt="License">
</p>

---

**Documentation**: <a href="https://aiosolaredge.readthedocs.io" target="_blank">https://aiosolaredge.readthedocs.io </a>

**Source Code**: <a href="https://github.com/Solarlibs/aiosolaredge" target="_blank">https://github.com/Solarlibs/aiosolaredge </a>

---

Asyncio SolarEdge

## Installation

Install this via pip (or your favourite package manager):

`pip install aiosolaredge`

## Monitoring API V2

`aiosolaredge.v2` is a read-only client for the SolarEdge Monitoring API V2
(Basic). SolarEdge retired the V1 API keys; V2 uses OAuth 2. The V1 client,
`aiosolaredge.SolarEdge`, is unchanged.

The library holds all of the API protocol: URLs, request parameters, the OAuth
token request, units and error responses. Your code supplies the HTTP session
and a valid access token, and stores and refreshes the token.

```python
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import aiohttp

from aiosolaredge.v2 import AbstractAuth, Resolution, SolarEdgeV2


class Auth(AbstractAuth):
    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        super().__init__(session)
        self._token = token

    async def async_get_access_token(self) -> str:
        return self._token  # Refresh it here when it expires.


async def main(session: aiohttp.ClientSession, token: str, site_id: int) -> None:
    api = SolarEdgeV2(Auth(session, token))

    # Once, at setup: these change rarely.
    site = await api.site(site_id)
    devices = await api.inventory(site_id)

    # Each poll.
    now = datetime.now(ZoneInfo(site.timezone or "UTC"))
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    lifetime = await api.lifetime_energy(site_id)
    today = await api.overview(site_id, midnight, now)
    meters = await api.meter_telemetry(site_id, now - timedelta(hours=1), now)
    per_day = await api.energy(
        site_id, midnight - timedelta(days=6), now, Resolution.DAY
    )
```

| Call                                           | Returns                                                                                   |
| ---------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `site(site_id)`                                | `Site`: the site's details, including its `timezone`                                      |
| `inventory(site_id)`                           | `Inventory`: `inverters`, `meters`, `batteries` and `gateways` as `Device` objects        |
| `lifetime_energy(site_id)`                     | `Reading`: the lifetime production counter in Wh, with the time SolarEdge last updated it |
| `overview(site_id, start, end)`                | `Overview`: `production` and `consumption` totals in Wh for the range                     |
| `energy(site_id, start, end, resolution)`      | `list[Reading]`: production in Wh per `Resolution` period                                 |
| `power(site_id, start, end)`                   | `list[Reading]`: site production as 15-minute averages in W; the newest is often `None`   |
| `meter_telemetry(site_id, start, end)`         | `dict[serial, MeterTelemetry]`: production, consumption, import and export power in W     |
| `storage_telemetry(site_id, start, end)`       | `dict[serial, BatteryTelemetry]`: charge and discharge power in W, charge level in %      |
| `storage_lifetime_energy(site_id, start, end)` | `dict[serial, BatteryEnergy]`: lifetime charged and discharged counters in Wh             |

- Energy is always in Wh and power in W, whatever unit the API used. A value the
  API reports as null is `None`, never 0. Lists of readings are oldest first.
- Times must be timezone-aware. The offset is sent as given, so a start at
  midnight in `Site.timezone` gives calendar-day totals.
- Models keep the full API object in `raw`, so fields the library does not map
  yet are still reachable.
- SolarEdge allows 10 calls a minute per application, plus a monthly allowance.
  Nothing is retried automatically.

Errors are subclasses of `SolarEdgeV2Error` and never include the token or the
response body:

| Exception                    | Meaning                                                                                                    | In Home Assistant                                                                          |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| `AuthenticationError`        | The token or OAuth grant was rejected; the user must sign in again                                         | `ConfigEntryAuthFailed`                                                                    |
| `PermissionDeniedError`      | The site, scope or subscription does not allow the request                                                 | `ConfigEntryError`                                                                         |
| `RateLimitError`             | Throttled; `retry_after` is seconds to wait, `monthly_exhausted` is set when the month's allowance ran out | `UpdateFailed(retry_after=err.retry_after)`; raise a repair issue when `monthly_exhausted` |
| `SolarEdgeV2ConnectionError` | Unreachable, timed out or a server error                                                                   | `UpdateFailed`                                                                             |
| `InvalidResponseError`       | The response did not have the documented shape                                                             | `UpdateFailed`                                                                             |
| `SolarEdgeV2Error` (other)   | Any other error response, such as an unknown site                                                          | `UpdateFailed`                                                                             |

## Using V2 in a Home Assistant integration

Home Assistant integrations must not contain protocol code; with this library
the integration only connects it to Home Assistant's OAuth and update helpers.

### 1. OAuth

Each user creates a **Site Access** application in the
[SolarEdge Developer Console](https://developer.solaredge.com/), enables the
`SITE_DATA` and `DEVICE_DATA` scopes, and registers the redirect URI. The
integration uses application credentials with `AUTHORIZE_URL` and `TOKEN_URL`
from `aiosolaredge.v2`, and an implementation that requests `SCOPE`, uses PKCE
and sends token requests through `async_request_token`, because SolarEdge's
token endpoint takes JSON rather than a form:

```python
from typing import Any

from aiohttp import ClientResponseError
from homeassistant.exceptions import OAuth2TokenRequestConnectionError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import (
    LocalOAuth2ImplementationWithPkce,
)
from homeassistant.helpers.oauth2 import raise_mapped_token_error

from aiosolaredge.v2 import SCOPE, SolarEdgeV2Error, async_request_token


class SolarEdgeOAuth2Implementation(LocalOAuth2ImplementationWithPkce):
    @property
    def extra_authorize_data(self) -> dict[str, Any]:
        return {**super().extra_authorize_data, "scope": SCOPE}

    async def _token_request(self, data: dict[str, Any]) -> dict[str, Any]:
        data = {
            **data,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }
        session = async_get_clientsession(self.hass)
        try:
            return await async_request_token(session, data)
        except SolarEdgeV2Error as err:
            if (
                err.request_info is None
                or err.http_status is None
                or err.http_status < 400
            ):
                # No response, or a successful status with an unusable body.
                raise OAuth2TokenRequestConnectionError(domain=self.domain) from err
            # Home Assistant maps the status: 4xx starts reauthentication,
            # 429 and 5xx are retried.
            raise_mapped_token_error(
                ClientResponseError(err.request_info, (), status=err.http_status),
                self.domain,
            )
```

SolarEdge does not send the OAuth `state` parameter back on the redirect, and
Home Assistant's built-in OAuth callback rejects a redirect without it. The
integration therefore needs its own callback view that finds the flow another
way, for example from a cookie set when the user starts signing in, as
[home-assistant/core#187939](https://github.com/home-assistant/core/pull/187939)
does.

### 2. Auth and client

Pass Home Assistant's shared session and let its OAuth helper keep the token
valid:

```python
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2Session

from aiosolaredge.v2 import AbstractAuth, SolarEdgeV2


class SolarEdgeAuth(AbstractAuth):
    def __init__(self, hass: HomeAssistant, oauth_session: OAuth2Session) -> None:
        super().__init__(async_get_clientsession(hass))
        self._oauth_session = oauth_session

    async def async_get_access_token(self) -> str:
        await self._oauth_session.async_ensure_token_valid()
        return self._oauth_session.token["access_token"]


api = SolarEdgeV2(SolarEdgeAuth(hass, oauth_session))
```

In the coordinator, map errors as in the table above.

### 3. From results to sensors

| Sensor                                      | Source                                                                                                                |
| ------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Lifetime energy                             | `lifetime_energy()`; `total_increasing`, Wh                                                                           |
| Energy today / this month / this year       | `overview(start, now).production.total`, with `start` at local midnight, the 1st, or 1 January in `Site.timezone`     |
| Imported, exported, self-consumed, consumed | `overview(...)`: `consumption.from_grid`, `production.to_grid`, `production.to_self_consumption`, `consumption.total` |
| Current power flow                          | the newest non-`None` sample of each `meter_telemetry(now - 1 hour, now)` series¹                                     |
| Battery power and charge level              | the newest non-`None` sample of each `storage_telemetry(now - 1 hour, now)` series                                    |
| Battery charged / discharged today          | `storage_lifetime_energy(midnight, now)`: last minus first sample of each counter                                     |
| Devices                                     | `inventory()`: key by `Device.serial_number`, or by `Device.meter_type` for virtual meters, which have no serial      |

¹ When no meter reports a non-`None` `production_power` sample (including sites
whose `meter_telemetry` is `{}`, or whose meters only report import and
export), use the newest non-`None` sample of `power(now - 1 hour, now)` for
production instead.

A value is `None` when the site does not report it, such as consumption on a
site without a consumption meter; show it as unavailable rather than 0.

## Contributors ✨

Thanks goes to these wonderful people ([emoji key](https://allcontributors.org/docs/en/emoji-key)):

<!-- prettier-ignore-start -->
<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->
<!-- markdownlint-disable -->
<!-- markdownlint-enable -->
<!-- ALL-CONTRIBUTORS-LIST:END -->
<!-- prettier-ignore-end -->

This project follows the [all-contributors](https://github.com/all-contributors/all-contributors) specification. Contributions of any kind welcome!

## Credits

This package was created with
[Copier](https://copier.readthedocs.io/) and the
[browniebroke/pypackage-template](https://github.com/browniebroke/pypackage-template)
project template.
