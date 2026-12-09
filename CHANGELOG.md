# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Response checks, `seismic_response.check_response` and the `seismic-response check`
  subcommand, also run by the GUI, which check the numbers of the response (rules
  430-437 of stationxml-validator):
  - 430: stage gains, carried to the sensitivity frequency, give the sensitivity
  - 431: poles/zeros normalization gives unity gain, with a hint when Hz and rad/s
    look swapped
  - 432: FIR coefficients sum to 1
  - 433: stage gain frequencies are below Nyquist and in the passband
  - 434: complex poles and zeros come in conjugate pairs
  - 435: poles are stable
  - 436: a symmetric FIR's delay is half its length
  - 437: response-list frequencies increase and values are valid
- Optional StationXML validation (FDSN schema and EarthScope metadata rules) with the
  `validation` extra (stationxml-validator) in `seismic_response.validate_stationxml`,
  the `seismic-response validate` subcommand and the GUI
- `seismic_response.checks.check_file`, which reads a response file and checks each channel,
  and `seismic_response.checks.CHECKS`, the description of each rule
- `seismic_response.stationxml.parse_channel`, which reads one StationXML `Channel` element
- `seismic_response.evaluate.stage_response`, the response of one stage's filter as stated
- `seismic_response.units.unit_symbol`
- GUI option to interpolate response lists at the requested frequencies

### Changed

- Read `pyevalresp` options as evalresp does (`-units`, `--units=vel`, `-uvel`, unique prefixes, grouped
  flags, `-S`, `-b`), and reject unknown or ambiguous options
- Match any location for an empty or blank `pyevalresp -l` and `split_patterns` value, as evalresp does
- Search `SEEDRESP` only for patterns with no match in the current directory, as evalresp does
- Reject RESP blockettes with more rows than their count, or a negative count, as evalresp does

### Fixed

- Evaluate digital Coefficients with denominators but no numerators as a zero response instead of failing with IndexError
- Recognize StationXML after a long prolog
- Return an error from the GUI API for every failed call
- Match `[` and `]` literally in the GUI channel filter
- Redraw the GUI plot when display options change
- Raise an error instead of returning a flat response when only the stage-0 sensitivity is selected
- Accept `pyevalresp -t` times with empty minute or second fields, such as `12:`
- Trim spaces around `pyevalresp -l` list items and find RESP files for `-l --`
- Keep each unannotated SAC PZ block's own CONSTANT, including when CONSTANT comes first
- Order StationXML `Numerator` and `Denominator` coefficients by their `number` attribute
- Raise `ResponseParseError` for StationXML with an unknown encoding and for RESP decimation factors
  or offsets that are not finite
- Reject RESP times with an out-of-range day of year or time of day
- Show `Channel` epoch times in UTC
- Default the GUI polynomial (B62) input value to 0, as the library and evalresp do
- Warn when the total sensitivity is requested but the response has none
- Match the empty location code when selecting with `--`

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
