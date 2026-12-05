# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- StationXML validation (FDSN schema and EarthScope metadata rules) as
  `seismic_response.validation` and `seismic_response.validate_stationxml`,
  compatible with the Java StationXML Validator
- `stationxml-validator` command and `seismic-response validate` subcommand

### Changed

- Require lxml, used only by validation

## [0.2.0] - 2026-11-18

### Added

- `AmbiguousChannelError`

### Changed

- Raise package exceptions for invalid arguments and ambiguous channel selection
- Give `Channel.evaluate` the typed signature of `evaluate()`
- Limit GUI API requests to 20000 frequencies, as the page does
- Speed up channel selection and the GUI channel list for large inventories

### Fixed

- Return an error from the GUI API for malformed requests and out-of-range channel ids
- Report an unusable GUI server port as an error instead of a traceback
- Match Source ID patterns given without the `FDSN:` prefix, or with it in any case
- Reject NaN and infinite frequencies in `evaluate()`

### Security

- Reject negative Content-Length and time out stalled request bodies in the GUI server
- Forbid framing and content sniffing of GUI server responses

## [0.1.0] - 2026-11-08

### Added

- Pure Python package for calculating responses programmatically
- evalresp compatibility with considered deviations
- Web-compatible (and desktop friendly) app for visualizing responses,
  loading responses from local files, URLs, and service fetch form

[Unreleased]: https://github.com/EarthScope-Labs/seismic-response/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/EarthScope-Labs/seismic-response/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/EarthScope-Labs/seismic-response/releases/tag/v0.1.0
