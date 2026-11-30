# Asyncio SolarEdge

<p align="center">
  <a href="https://github.com/bdraco/aiosolaredge/actions/workflows/ci.yml?query=branch%3Amain">
    <img src="https://img.shields.io/github/actions/workflow/status/bdraco/aiosolaredge/ci.yml?branch=main&label=CI&logo=github&style=flat-square" alt="CI Status" >
  </a>
  <a href="https://aiosolaredge.readthedocs.io">
    <img src="https://img.shields.io/readthedocs/aiosolaredge.svg?logo=read-the-docs&logoColor=fff&style=flat-square" alt="Documentation Status">
  </a>
  <a href="https://codecov.io/gh/bdraco/aiosolaredge">
    <img src="https://img.shields.io/codecov/c/github/bdraco/aiosolaredge.svg?logo=codecov&logoColor=fff&style=flat-square" alt="Test coverage percentage">
  </a>
</p>
<p align="center">
  <a href="https://python-poetry.org/">
    <img src="https://img.shields.io/badge/packaging-poetry-299bd7?style=flat-square&logo=data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAA4AAAASCAYAAABrXO8xAAAACXBIWXMAAAsTAAALEwEAmpwYAAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAJJSURBVHgBfZLPa1NBEMe/s7tNXoxW1KJQKaUHkXhQvHgW6UHQQ09CBS/6V3hKc/AP8CqCrUcpmop3Cx48eDB4yEECjVQrlZb80CRN8t6OM/teagVxYZi38+Yz853dJbzoMV3MM8cJUcLMSUKIE8AzQ2PieZzFxEJOHMOgMQQ+dUgSAckNXhapU/NMhDSWLs1B24A8sO1xrN4NECkcAC9ASkiIJc6k5TRiUDPhnyMMdhKc+Zx19l6SgyeW76BEONY9exVQMzKExGKwwPsCzza7KGSSWRWEQhyEaDXp6ZHEr416ygbiKYOd7TEWvvcQIeusHYMJGhTwF9y7sGnSwaWyFAiyoxzqW0PM/RjghPxF2pWReAowTEXnDh0xgcLs8l2YQmOrj3N7ByiqEoH0cARs4u78WgAVkoEDIDoOi3AkcLOHU60RIg5wC4ZuTC7FaHKQm8Hq1fQuSOBvX/sodmNJSB5geaF5CPIkUeecdMxieoRO5jz9bheL6/tXjrwCyX/UYBUcjCaWHljx1xiX6z9xEjkYAzbGVnB8pvLmyXm9ep+W8CmsSHQQY77Zx1zboxAV0w7ybMhQmfqdmmw3nEp1I0Z+FGO6M8LZdoyZnuzzBdjISicKRnpxzI9fPb+0oYXsNdyi+d3h9bm9MWYHFtPeIZfLwzmFDKy1ai3p+PDls1Llz4yyFpferxjnyjJDSEy9CaCx5m2cJPerq6Xm34eTrZt3PqxYO1XOwDYZrFlH1fWnpU38Y9HRze3lj0vOujZcXKuuXm3jP+s3KbZVra7y2EAAAAAASUVORK5CYII=" alt="Poetry">
  </a>
  <a href="https://github.com/ambv/black">
    <img src="https://img.shields.io/badge/code%20style-black-000000.svg?style=flat-square" alt="black">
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

**Source Code**: <a href="https://github.com/bdraco/aiosolaredge" target="_blank">https://github.com/bdraco/aiosolaredge </a>

---

Asyncio SolarEdge

## Installation

Install this via pip (or your favourite package manager):

`pip install aiosolaredge`

## Monitoring API V2

`SolarEdgeV2` is a read-only client for the SolarEdge Monitoring API V2
(Basic). SolarEdge retired the V1 API keys; V2 uses OAuth 2. The V1 client,
`SolarEdge`, is unchanged.

The library handles the API protocol: URLs, request parameters, the OAuth token
request format, units and error responses. Your code supplies the HTTP session
and a valid access token, and stores and refreshes the token.

```python
import aiohttp
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiosolaredge import AbstractAuth, SolarEdgeV2


class Auth(AbstractAuth):
    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        super().__init__(session)
        self._token = token

    async def async_get_access_token(self) -> str:
        return self._token  # Refresh it here when it expires.


async def main(session: aiohttp.ClientSession, token: str, site_id: int) -> None:
    api = SolarEdgeV2(Auth(session, token))
    site = await api.site(site_id)
    now = datetime.now(ZoneInfo(site.timezone or "UTC"))
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    lifetime = await api.lifetime_energy(site_id)  # Reading, in Wh
    today = await api.overview(site_id, midnight, now)  # Overview, in Wh
    power = await api.power(site_id, now - timedelta(hours=1), now)  # [Reading], W
    devices = await api.inventory(site_id)  # Inventory of Device objects
    batteries = await api.storage_lifetime_energy(site_id, midnight, now)
```

| Call                                           | Returns                                                                                   |
| ---------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `site(site_id)`                                | `Site`: name, peak power, timezone, activation status; `raw` has the full API object      |
| `lifetime_energy(site_id)`                     | `Reading`: the lifetime production counter in Wh, with the time SolarEdge last updated it |
| `power(site_id, start, end)`                   | `list[Reading]`: 15-minute average power in W, oldest first; the newest is often `None`   |
| `overview(site_id, start, end)`                | `Overview`: `production` and `consumption` totals in Wh for the range                     |
| `inventory(site_id)`                           | `Inventory`: `inverters`, `meters`, `batteries`, `gateways` as `Device` objects           |
| `storage_lifetime_energy(site_id, start, end)` | `dict[serial, BatteryEnergy]`: lifetime charged and discharged counters in Wh             |
| `energy(site_id, start, end, resolution)`      | `list[Reading]`: production in Wh per period (`"DAY"`, `"MONTH"`, `"TOTAL"`, ...)         |
| `meter_telemetry(site_id, start, end)`         | `dict[serial, MeterTelemetry]`: production, consumption, import and export power in W     |
| `storage_telemetry(site_id, start, end)`       | `dict[serial, BatteryTelemetry]`: charge and discharge power in W, charge level in %      |

- Energy is always in Wh and power in W, whatever unit the API used. A value the
  API reports as null is `None`, never 0.
- Times must be timezone-aware. The offset is sent as given, so a start at
  midnight in `Site.timezone` gives calendar-day totals.
- `power` samples are averages over each quarter hour, not instantaneous power.
- Errors are subclasses of `SolarEdgeV2Error`, and never include the token or
  the response body:

| Exception                    | Meaning                                                                                              |
| ---------------------------- | ---------------------------------------------------------------------------------------------------- |
| `AuthenticationError`        | The token or OAuth grant was rejected; the user must sign in again                                   |
| `PermissionDeniedError`      | The site, scope or subscription does not allow the request                                           |
| `RateLimitError`             | Throttled. `retry_after` is seconds to wait; `monthly_exhausted` means the month's allowance ran out |
| `SolarEdgeV2ConnectionError` | SolarEdge could not be reached, timed out or had a server error                                      |
| `InvalidResponseError`       | The response did not have the documented shape                                                       |

Nothing is retried automatically. SolarEdge allows 10 calls a minute per
application, plus a monthly allowance, so poll sparingly and cache what changes
slowly (site details, inventory).

## Using V2 in a Home Assistant integration

Home Assistant integrations must not contain protocol code. This library
provides everything SolarEdge-specific; the integration only wires it into Home
Assistant's OAuth and update helpers.

### 1. OAuth application

Each user creates a **Site Access** application in the
[SolarEdge Developer Console](https://developer.solaredge.com/), enables the
`SITE_DATA` and `DEVICE_DATA` scopes, and registers the redirect URI. The
integration uses Home Assistant's application credentials with
`aiosolaredge.v2.AUTHORIZE_URL` and `aiosolaredge.v2.TOKEN_URL`.

SolarEdge needs a few things the default OAuth implementation does not do:

- The token endpoint takes a JSON body, not a form. Override `_token_request`
  and send it with `async_request_token`.
- Request the scopes (`aiosolaredge.v2.SCOPES`, space separated) and use PKCE.
- SolarEdge does not return the `state` parameter on the redirect, so the
  standard callback cannot match it to the flow. The integration has to track
  the flow another way.

```python
from typing import Any

from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    OAuth2TokenRequestConnectionError,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import (
    LocalOAuth2ImplementationWithPkce,
)

from aiosolaredge.v2 import (
    SCOPES,
    AuthenticationError,
    SolarEdgeV2Error,
    async_request_token,
)


class SolarEdgeOAuth2Implementation(LocalOAuth2ImplementationWithPkce):
    @property
    def extra_authorize_data(self) -> dict[str, Any]:
        return {**super().extra_authorize_data, "scope": " ".join(SCOPES)}

    async def _token_request(self, data: dict[str, Any]) -> dict[str, Any]:
        data = {**data, "client_id": self.client_id, "client_secret": self.client_secret}
        try:
            return await async_request_token(async_get_clientsession(self.hass), data)
        except AuthenticationError as err:  # rejected code or refresh token
            raise ConfigEntryAuthFailed from err
        except SolarEdgeV2Error as err:  # unreachable, throttled or server error
            raise OAuth2TokenRequestConnectionError(domain=self.domain) from err
```

### 2. Auth and client

Pass Home Assistant's shared session and let its OAuth helper keep the token
valid:

```python
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2Session

from aiosolaredge import AbstractAuth, SolarEdgeV2


class SolarEdgeAuth(AbstractAuth):
    def __init__(self, hass, oauth_session: OAuth2Session) -> None:
        super().__init__(async_get_clientsession(hass))
        self._oauth_session = oauth_session

    async def async_get_access_token(self) -> str:
        await self._oauth_session.async_ensure_token_valid()
        return self._oauth_session.token["access_token"]


api = SolarEdgeV2(SolarEdgeAuth(hass, oauth_session))
```

### 3. Errors in a coordinator

| Exception                    | In Home Assistant                                                                                       |
| ---------------------------- | ------------------------------------------------------------------------------------------------------- |
| `AuthenticationError`        | `ConfigEntryAuthFailed`, to start reauthentication                                                      |
| `PermissionDeniedError`      | `ConfigEntryError`; the user must fix scopes or site access                                             |
| `RateLimitError`             | `UpdateFailed(retry_after=err.retry_after)`; if `monthly_exhausted`, raise a repair issue and poll less |
| `SolarEdgeV2ConnectionError` | `UpdateFailed`                                                                                          |
| `InvalidResponseError`       | `UpdateFailed`                                                                                          |

### 4. From results to sensors

| Sensor                                                | Source                                                                                                                                                                             |
| ----------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Lifetime energy                                       | `lifetime_energy()`; `total_increasing`, Wh                                                                                                                                        |
| Energy today / month / year                           | `overview(start, now).production.total`, with `start` at local midnight, the 1st, or 1 January in `Site.timezone`                                                                  |
| Imported, exported, self-consumed, consumed           | `overview(...)`: `consumption.from_grid`, `production.to_grid`, `production.to_self_consumption`, `consumption.total`                                                              |
| Current production, consumption, import, export power | the newest non-`None` sample of each `meter_telemetry(now - 1 hour, now)` series, summed across meters; without meters, the newest non-`None` sample of `power(now - 1 hour, now)` |
| Battery power and charge level                        | the newest non-`None` sample of each `storage_telemetry(now - 1 hour, now)` series                                                                                                 |
| Battery charged / discharged today                    | `storage_lifetime_energy(midnight, now)`: last minus first sample of each counter                                                                                                  |
| Devices                                               | `inventory()`: one device per `Device.serial_number`; meters are listed once per `meter_type`                                                                                      |

Fields are `None` when a site does not report them (for example consumption on
a site without a consumption meter); show those sensors as unavailable rather
than 0.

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
