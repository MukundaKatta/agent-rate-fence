# Changelog

All notable changes to this project are documented here. The format is loosely
based on [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added
- `__version__` attribute on the `agent_rate_fence` package.
- Expanded `README.md`: full API reference table, a runnable agent-loop
  dispatcher example, a "how it works" section, and development instructions.
- `CHANGELOG.md`.
- `[project.optional-dependencies] dev` (ruff) and a `[tool.ruff]` config in
  `pyproject.toml`, plus Python version and typing classifiers and project
  URLs.

### Changed
- Test suite rewritten to use the standard-library `unittest` instead of
  `pytest`, so it runs with zero third-party dependencies via
  `python3 -m unittest discover -s tests`. Coverage expanded from 29 to 46
  tests (added edge cases: `check()` does not record, explicit-limit-overrides-
  default, unconstrained-key behaviour, `retry_after` bounds, per-key window
  expiry, empty `summary`, and more).
- CI workflow now runs the standard-library test suite and a `py_compile`
  check across Python 3.10–3.13, with linting (ruff) as a separate job. The
  previous workflow referenced an undefined `[dev]` extra and ran `pytest`,
  which could not succeed.
- Aligned CI Python matrix with `requires-python = ">=3.10"` (was 3.9–3.12).

## [0.1.0]

- Initial release: `RateFence` (single sliding-window limit) and
  `PerKeyRateFence` (per-key limits with optional default), with
  `RateLimitExceeded`. Zero runtime dependencies.
