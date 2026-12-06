# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- StationXML validation (FDSN schema and EarthScope metadata rules) as
  `seismic_response.validation` and `seismic_response.validate_stationxml`,
  incorporating the Java StationXML Validator 1.9.0: its rules 101-423 and its test
  suite (command line tests, rule condition tests and the test-file corpus with its
  expected output); differences are listed in `validation-deviations.md`
- `stationxml-validator` command and `seismic-response validate` subcommand
- Validator rules 430-437, absent from the Java validator, that check the numbers of
  the response:
  - 430: stage gains, carried to the sensitivity frequency, give the sensitivity
  - 431: poles/zeros normalization gives unity gain, with a hint when Hz and rad/s
    look swapped
  - 432: FIR coefficients sum to 1
  - 433: stage gain frequencies are below Nyquist and in the passband
  - 434: complex poles and zeros come in conjugate pairs
  - 435: poles are stable
  - 436: a symmetric FIR's delay is half its length
  - 437: response-list frequencies increase and values are valid
- Validation of RESP and SAC PZ files, which get the response rules, in
  `stationxml-validator`, `seismic_response.validation` and the GUI
- `seismic_response.stationxml.parse_channel`, which reads one StationXML `Channel` element

### Changed

- Require lxml, used only by validation

### Fixed

- Evaluate digital Coefficients with denominators but no numerators as a zero response instead of failing with IndexError
- Recognize StationXML after a long prolog, return every GUI API error, and fix GUI channel filter and redraw bugs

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
