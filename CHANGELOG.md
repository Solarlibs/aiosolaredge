# Changelog

## v1.1.1 (2026-11-30)

### Bug fixes

- Point package urls at the solarlibs repository ([`1d84d4f`](https://github.com/Solarlibs/aiosolaredge/commit/1d84d4f0a4c3146654d3943b63dcacf4ca909254))
- Point package urls at the solarlibs repository ([`1d84d4f`](https://github.com/Solarlibs/aiosolaredge/commit/1d84d4f0a4c3146654d3943b63dcacf4ca909254))

## v1.1.0 (2026-11-30)

### Features

- Add a client for the solaredge monitoring api v2 ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Add read-only basic monitoring v2 client ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Typed models, auth class and token request for integrations ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Add energy, meter telemetry and storage telemetry ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))

### Bug fixes

- Accept virtual and multi-role meters in inventory ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Treat asyncio.timeouterror as a connection error on python 3.10 ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Address v2 review findings ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Reject duplicate battery serials and non-finite retry-after ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Apply the new lint rules and harden quota, token and site parsing ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Reject a non-finite or non-positive token expiry ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Read the 429 body in full, survive overflowing dates and report peak power in w ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Map only json decoding errors to invalidresponseerror ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))

### Testing

- Patch _get with monkeypatch in storage counter tests ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Switch from aioresponses to aiointercept ([`9f0abd5`](https://github.com/Solarlibs/aiosolaredge/commit/9f0abd552da0d25ffe5c4582228bf067b8992426))

### Refactoring

- One client that returns plain api data ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Return devices and values as the api reports them ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))
- Split into a package with models, http and client modules ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))

### Performance improvements

- Decode responses with orjson ([`a65135f`](https://github.com/Solarlibs/aiosolaredge/commit/a65135fe21a00db03cd8b6581c56916239aac526))

### Documentation

- Add claude.md pointing to agents.md ([`b20f702`](https://github.com/Solarlibs/aiosolaredge/commit/b20f70286e8232aef747066d804ead31f52b44e8))
- Add agents.md ([`6a1cbfb`](https://github.com/Solarlibs/aiosolaredge/commit/6a1cbfb35d940d9c8f4d24da596038128321d4f4))

## v1.0.2 (2026-02-16)

### Bug fixes

- Second attempt to fix release workflow ([`bcad872`](https://github.com/Solarlibs/aiosolaredge/commit/bcad8726a35dded138741b5988f9c9078d7cdbdd))

## v1.0.1 (2026-02-16)

### Bug fixes

- Release workflow ([`df27d41`](https://github.com/Solarlibs/aiosolaredge/commit/df27d417b1188375dd931a334ef8e7cf14b67c1e))

## v1.0.0 (2026-02-16)

### Features

- Add get_storage_data method for battery telemetry ([`1159030`](https://github.com/Solarlibs/aiosolaredge/commit/1159030fc98b0f2a1a48cff734227dd3ef9dfb89))
- Add get_storage_data method for battery telemetry ([`1159030`](https://github.com/Solarlibs/aiosolaredge/commit/1159030fc98b0f2a1a48cff734227dd3ef9dfb89))

### Bug fixes

- Use specific url pattern to verify serials param in storage data test ([`1159030`](https://github.com/Solarlibs/aiosolaredge/commit/1159030fc98b0f2a1a48cff734227dd3ef9dfb89))

### Testing

- Add coverage ([`fd4c96b`](https://github.com/Solarlibs/aiosolaredge/commit/fd4c96b25caeb9df9aa13b1538e5dc55c30a7878))

## v0.2.0 (2024-04-14)

### Features

- Add debug logging ([`dd184a4`](https://github.com/Solarlibs/aiosolaredge/commit/dd184a4aa6a50b4a48040b5f2caae04760f83a3d))

## v0.1.0 (2024-04-14)

### Features

- Restore py3.10 support ([`84cab1d`](https://github.com/Solarlibs/aiosolaredge/commit/84cab1d7ad548bf1f76a50811dcf3b4be03e1c7a))
- First version ([`eb6962c`](https://github.com/Solarlibs/aiosolaredge/commit/eb6962c0e348246f1a2fc4b994bd3e0209d2ae89))
