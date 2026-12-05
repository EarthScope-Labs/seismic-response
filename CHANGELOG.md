# Change Log

## Unreleased (2026-12-05)

- Add StationXML validation (FDSN schema and EarthScope metadata rules) as
  seismic_response.validation and seismic_response.validate_stationxml:
  - Add the stationxml-validator command and seismic-response validate subcommand
  - Compatibility with the Java StationXML Validator.
- Require lxml, used only by validation

## v0.2.0 (2026-11-18)

- Raise package exceptions for invalid arguments and ambiguous channel selection,
  and add AmbiguousChannelError
- Reject negative Content-Length and time out stalled request bodies in the GUI server
- Return an error from the GUI API for malformed requests and out-of-range channel ids
- Report an unusable GUI server port as an error instead of a traceback
- Limit GUI API requests to 20000 frequencies, as the page does
- Match Source ID patterns given without the FDSN: prefix, or with it in any case
- Reject NaN and infinite frequencies in evaluate()
- Give Channel.evaluate the typed signature of evaluate()
- Forbid framing and content sniffing of GUI server responses
- Speed up channel selection and the GUI channel list for large inventories

## v0.1.0

- Initial version
  - pure python package for calculating responses programmatically
  - evalresp compatibility with considered deviations
  - Web-compatible (and desktop friendly) app for visualizing responses,
    loading responses from local files, URLs, and service fetch form
