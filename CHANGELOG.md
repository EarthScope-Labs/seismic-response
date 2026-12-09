# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.3.0] - 2026-12-09

### Added

- Response checks (rules 430-437 of stationxml-validator), which test gains against the
  sensitivity, poles/zeros normalization, FIR sums and delays, gain frequencies against
  Nyquist and the passband, conjugate pairs, pole stability and response lists:
  `seismic_response.check_response`, `seismic_response.checks.check_file`, the
  `seismic-response check` subcommand and the GUI
- Optional StationXML validation (FDSN schema and EarthScope metadata rules) with the
  `validation` extra (stationxml-validator): `seismic_response.validate_stationxml`,
  the `seismic-response validate` subcommand and the GUI
- GUI option to interpolate response lists at the requested frequencies
- `stationxml.parse_channel`, `evaluate.stage_response`, `units.unit_symbol`, the poles/zeros kinds
  `model.LAPLACE_RADIANS`, `model.LAPLACE_HERTZ` and `model.Z_TRANSFORM`, and the finding severities
  `checks.ERROR` and `checks.WARNING`
- `seismic_response.detect_format`, which returns `None` for content in no response format

### Changed

- License changed from LGPL-3.0 to Apache-2.0
- Read `pyevalresp` options as evalresp does (`-units`, `--units=vel`, `-uvel`, unique prefixes,
  grouped flags, `-S`, `-b`), and reject unknown or ambiguous options
- Match any location for an empty location pattern, and the empty location for `--`
- Search `SEEDRESP` only for patterns with no match in the current directory, as evalresp does
- Reject malformed RESP: blockette row counts that are negative or do not match, out-of-range
  times (`24:00:00` is the next day), and decimation factors or offsets that are not finite
- Default the GUI polynomial (B62) input value to 0, as the library and evalresp do
- `seismic-response gui --build` no longer writes `version.json`

### Fixed

- Raise an error instead of returning a flat response when only stage 0 is selected, and warn when
  the total sensitivity is requested but the response has none
- Evaluate digital Coefficients with denominators but no numerators as a zero response instead of
  failing with IndexError
- Recognize StationXML after a long prolog, order `Numerator`/`Denominator` coefficients by
  `number`, and raise `ResponseParseError` for an unknown encoding
- Keep each unannotated SAC PZ block's own CONSTANT, ZEROS and POLES
- Accept `pyevalresp -t` times with empty minute or second fields, and trim spaces around `-l` items
- Reject `pyevalresp -t` times out of range or with a non-finite second, and negative `-stage` numbers
- Detect UTF-16 StationXML
- Read StationXML leap seconds (`:60`) and `24:00:00` as the start of the next minute or day
- Show `Channel` epoch times in UTC
- GUI: return an error for every failed API call, match `[` and `]` literally in the channel
  filter, and redraw when display options change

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

[Unreleased]: https://github.com/EarthScope-Labs/seismic-response/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/EarthScope-Labs/seismic-response/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/EarthScope-Labs/seismic-response/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/EarthScope-Labs/seismic-response/releases/tag/v0.1.0
