# AGENTS.md

Asyncio client for the SolarEdge monitoring API (`https://monitoringapi.solaredge.com`).

## Layout

- `src/aiosolaredge/solaredge.py`: the V1 client, the `SolarEdge` class. Each public `get_*` method builds a URL under `/site/{site_id}` and calls `_get_json`, which adds `api_key` and returns the decoded JSON. SolarEdge retired V1 API keys; keep this client unchanged.
- `src/aiosolaredge/__init__.py`: exports `SolarEdge` and holds `__version__`.
- `src/aiosolaredge/v2/`: the V2 (OAuth) client. Everything V2 is imported from `aiosolaredge.v2`.
  - `http.py`: `AbstractAuth` (the caller supplies the session and access token), the one request path that maps every HTTP and transport failure to a typed error, `async_request_token`, and the URL and scope constants.
  - `models.py`: frozen dataclasses built by `from_api()`. They keep the API's field names and the full object in `raw`, and convert energy to Wh and power to W through `scaler()`. Malformed measurements raise `InvalidResponseError`; malformed descriptive fields become `None`.
  - `exceptions.py`: `SolarEdgeV2Error` and its subclasses. Messages never include tokens or response bodies.
  - `client.py`: `SolarEdgeV2`, one thin method per endpoint.
- `tests/test_init.py` (V1) and `tests/test_v2.py` (V2): pytest tests. HTTP is mocked with `aiointercept` (`mock_external_urls=True`); tests never reach the real API.
- `docs/`: Sphinx + MyST docs, built on Read the Docs.

## Setup and checks

```sh
poetry install
poetry run pytest                 # runs with coverage (see pyproject.toml)
pre-commit run --all-files        # ruff, ruff-format, mypy, codespell, prettier, ...
```

Python 3.12+ is supported; CI tests 3.12 to 3.15.

## Conventions

- Keep the public API async and typed (`py.typed` ships with the package). Annotate new code; mypy runs in pre-commit.
- `SolarEdge` accepts an optional `aiohttp.ClientSession`. It closes only a session it created itself (`_created_session`); keep that behaviour.
- Every new endpoint method needs a test that mocks its URL with `aiointercept`.
- V2 holds all SolarEdge protocol details, so the Home Assistant integration needs none: new V2 endpoints return models from `models.py`, never raw dicts, and the README's V2 and Home Assistant sections must stay in step with the code. The API allows 10 calls a minute; never add automatic retries or hidden extra calls.

## Commits and releases

- PRs are squash-merged, so the PR title becomes the commit on `main`. The title must follow Conventional Commits (`feat:`, `fix:`, `chore:`, `ci:`, `docs:`, `test:`, ...) with a lowercase subject; the "Lint PR Title" CI job checks it. Individual commits on a PR branch are not checked.
- Releases are automatic: python-semantic-release runs on each push to `main` and derives the version from commit types (`feat` = minor, `fix`/`perf` = patch). It bumps `pyproject.toml`, `src/aiosolaredge/__init__.py` and `docs/conf.py`, and updates `CHANGELOG.md`. Do not edit versions or the changelog by hand.
- `chore` and `ci` commits are left out of the changelog.

## Dependencies

Dependabot opens weekly pip and monthly GitHub Actions updates. `.github/workflows/dependabot-auto-merge.yml` squash-merges minor and patch bumps once CI passes on the PR's head commit; major bumps wait for a human.
