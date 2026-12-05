# seismic-response

[![DOI](https://zenodo.org/badge/1447850377.svg)](https://doi.org/10.5281/zenodo.24063126)

Evaluate seismological instrument responses specified as **StationXML**, **SEED RESP** or **SAC poles-and-zeros**
as selected frequencies to get complex-spectra or frequency-amplitude-phase results.  This package is a
superset of the capability of the legacy [evalresp](https://github.com/EarthScope/evalresp) program.

* **Python library**: pure Python response evaluation that runs unchanged under [Pyodide](https://pyodide.org) (WebAssembly)
* **evalresp-compatible command line**: `pyevalresp` (with a few [deliberate differences](#deliberate-differences-from-evalresp))
* **StationXML validation**: the FDSN schema and the EarthScope metadata rules, as a library and as the
  `stationxml-validator` command (a port of the Java [StationXML Validator](https://github.com/iris-edu/StationXML-Validator))
* **interactive GUI**: a web app (plots amplitude and phase, per-stage curves, FDSN fetch, validation, export) that runs
  locally, as a desktop window, or entirely in the browser with no server ([try it](https://earthscope-labs.github.io/seismic-response/app/))

Requires Python 3.11 or newer (Linux, macOS and Windows).

## Install

```sh
pip install seismic-response              # library + CLI + GUI
pip install "seismic-response[desktop]"   # also a native window for the GUI (pywebview)
```

The only dependency is [lxml](https://lxml.de), used by StationXML validation for the schema check. Response
evaluation never imports it.

## Library

```python
from datetime import datetime, timezone
import seismic_response as sr

channels = sr.read_response("RESP.IU.ANMO.00.BHZ")      # StationXML, RESP or SAC PZ, auto-detected
chan = sr.select_channel(channels, "FDSN:IU_ANMO_00_B_H_Z",
                         time=datetime(2000, 1, 1, tzinfo=timezone.utc))

freqs = sr.generate_frequencies(0.001, 50, 200)          # log spaced; linear=True for linear
result = chan.evaluate(freqs, unit="vel")                # "def" (default, as documented), "vel", "dis" or "acc"

result.frequencies          # Hz
result.values               # complex response, counts per unit of the requested ground motion
result.amplitudes
result.phases(unwrap=True)  # degrees
result.info                 # sensitivity, per-stage gains, warnings, ...
```

Useful options of `evaluate`: `stages=(first, last)`, `use_total_sensitivity=True`,
`use_estimated_delay=True` (asymmetric FIR), `b62_x=...` (polynomial responses) and `per_stage=True`
(each stage's contribution in `result.stage_values`; their product is the total response).

Channel selection follows evalresp: patterns are globs, and when several epochs of a channel overlap the
shortest one containing the requested time wins (the latest one when no time is given):

```python
sr.select_channels(channels, network="IU", station="ANMO", location="00,10", channel="BH?", time=t)
```

Errors derive from `SeismicResponseError` (`ResponseParseError`, `ResponseValueError`,
`ChannelNotFoundError`, `AmbiguousChannelError`, `UnsupportedFeatureError`); each of these except
`ChannelNotFoundError` and `UnsupportedFeatureError` is also a `ValueError`.

## Command line

`pyevalresp` takes the same arguments and options as the C `evalresp` and writes the same files
(`AMP.*`/`PHASE.*`, `FAP.*` or `SPECTRA.*`, or the `-stdio` form):

```sh
pyevalresp ANMO BHZ 2000 100 0.001 50 200 -f RESP.IU.ANMO.00.BHZ -u vel -r fap
pyevalresp KONO BHN,BHE 1992 1 0.001 10 100 -f resp_dir -t 12:31:04 -v
cat station.xml | pyevalresp '*' 'BH?' 2020 5 0.01 10 50 -stdio -x
```

Run `pyevalresp` without arguments for the full option list. Differences from the C program:
messages go to stderr and a request matching no channel prints a warning. Also, `-u` defaults to `def`
(the units documented in the response) rather than evalresp's `vel`; pass `-u vel` to get evalresp's
behavior. A response whose input units are not ground motion (pressure, counts, none documented, ...)
therefore evaluates with no `-u`, where evalresp fails and asks for `-u def`.

`seismic-response` is the umbrella command: `seismic-response info FILE [-s]` lists channels and stages,
`seismic-response evalresp ...` is `pyevalresp`, `seismic-response validate ...` is `stationxml-validator`, and
`seismic-response gui [FILE ...]` starts the GUI.

## StationXML validation

`seismic_response.validation` checks [FDSN StationXML](https://www.fdsn.org/xml/station/) against the FDSN
StationXML 1.1 schema and the EarthScope metadata completeness rules. It is a port of the Java
[StationXML Validator](https://github.com/iris-edu/StationXML-Validator) 1.9.0: it applies the same rules and
reports the same messages. Rules 430-437, added here, check the numbers of the response: sensitivity against
the stage gains, poles/zeros normalization, FIR coefficient sums, gain frequencies, conjugate pairs, pole
stability, symmetric FIR delays and response-list values. Known differences, the added rules, and the places
where the rules behave differently from their descriptions, are listed in
[validation-deviations.md](validation-deviations.md).

```sh
stationxml-validator <FILE> [OPTIONS]
```

`FILE` is a StationXML, RESP or SAC PZ file or a directory, which is searched recursively for input files. Files
are recognized by their content, not their name. A file given directly in none of these formats is an error; in a
directory, such files are skipped with a warning. Every StationXML document is first validated against the
StationXML 1.1 schema, then checked against the rules. RESP and SAC PZ files carry only responses, so only the
response rules are applied to them, except those that need the channel sample rate, and for SAC PZ those
that need a stated decimation, normalization or gain frequency.

| Option | Description |
| --- | --- |
| `--input`, `-i <path>` | Input file or directory (the path may also be given on its own) |
| `--output`, `-o <path>` | Write results to this file instead of stdout |
| `--ignore-warnings` | Report errors only |
| `--ignore-rules <ids>` | Comma separated rule IDs to skip, e.g. `--ignore-rules 222,223` |
| `--continue-on-error` | Log input that cannot be read and continue with the next file |
| `--offline` | Do not look up temporary network epochs; list their year as unknown |
| `--rules`, `-r` | Print the rules |
| `--units`, `-u` | Print the accepted unit names |
| `--verbose` / `--debug` | Log more detail to stderr |
| `--version`, `-v` | Print the version |
| `--help`, `-h` | Print usage |

`--rules`, `--units` and `--version` take no other arguments. Options are case sensitive.

Rule violations are printed as CSV rows, without a header and without quoting:

```
RuleId,Type,Network,Station,Channel,Location,StartDate,EndDate,Message
412,Error,XX,TPASS,BDF,00,2018-08-06T00:00:00,2500-12-31T23:59:59,Product of stage gains 80000.0 must equal total gain 10.0
```

A document without violations prints `PASSED`, followed by the networks it contains. Temporary networks (codes
starting with a digit or X, Y or Z) are listed with the start year of their registered FDSN epoch, looked up with
the [FDSN networks web service](https://www.fdsn.org/ws/networks/1/), for example `5D:5D2009`. Set
`FDSN_NETWORKS_URL` to use a different service URL. This lookup is the only network access validation makes, and
only the command line makes it. If the service cannot be reached, the lookup is retried with backoff for about
15 seconds and the file is reported as an error instead of `PASSED`. On a host without internet access, use
`--offline`; temporary networks are then listed with an unknown year, for example `5D:5Dunknown`.

The exit status is 0 when validation ran, whether or not rules failed, and 1 for invalid arguments, input that
cannot be read or a failed network lookup (unless `--continue-on-error`).

In Python:

```python
from seismic_response.validation import validate

results = validate("station.xml", ignore_rules=[222])   # also sr.validate_stationxml(...)
for rule_id, violations in sorted(results.items()):
    for violation in violations:
        channel = violation.channel.code if violation.channel else ""
        print(rule_id, violation.severity.value, channel, violation.description)
```

`validate` accepts a path, bytes, a binary file object or a document returned by `read_document`, and returns a
mapping of rule id to `Violation`s; an empty mapping means the document passed. Each violation has a `severity`
(`Severity.ERROR` or `Severity.WARNING`), a `description`, and the `network`, `station` and `channel` it applies
to. `validate` raises `SchemaValidationError` for documents that are not well-formed or do not conform to the
schema, and `StationXMLError` for input that cannot be read; both are `SeismicResponseError`s.

To add or remove rules, use a `Validator` and its `registry`:

```python
from seismic_response.validation import Validator, read_file
from seismic_response.validation.conditions import CodeCondition
from seismic_response.validation.model import Network

validator = Validator(ignore_warnings=True)
validator.registry.remove(222)
validator.registry.add(901, CodeCondition("Network code must be IU", pattern="IU"), Network)
results = validator.validate(read_file("station.xml"))
```

A condition implements `evaluate_network`, `evaluate_station`, `evaluate_channel` or `evaluate_response` for the
levels it applies to, and returns a list of violations.

Rules are grouped by the level they apply to: 1xx network, 2xx station, 3xx channel and 4xx response. Run
`stationxml-validator --rules` for the full list. Channels whose code starts with `A`, or is `LOG` or `SOH`, are
not checked by channel and response rules, and some rules skip state-of-health channels (restriction C1),
channels of type HEALTH, FLAG or MAINTENANCE (C2), and polynomial responses (R1).

## User Interface - Seismological Response Explorer

```sh
seismic-response gui RESP.IU.ANMO.00.BHZ       # opens your browser on a local server
seismic-response gui --app                     # native window (needs the [desktop] extra)
python -m seismic_response.gui --build site/   # static copy: host it anywhere, no Python server needed
```

The browser version of each release is published to GitHub Pages at
<https://earthscope-labs.github.io/seismic-response/app/>. A static copy has to be served over HTTP
(for example `python -m http.server -d site/`); opening `index.html` from disk does not work.

Load files by dropping them on the page, enter a file URL, or fetch from an FDSN station web service. Choose
an epoch of an FDSN Source ID from the list, then set the
frequency range, output unit and options, and tick the stages to include in the stage table. The plot shows
amplitude and phase with a hover read-out; individual stages can be overlaid; tick several epochs, of the same
or different Source IDs, to overlay them for comparison; results export as evalresp text
(FAP, AP, complex), SVG or PNG.

A link can open the page with files already loaded using the `url` parameter (repeatable, percent-encoded),
for example `.../app/?url=https%3A%2F%2Fexample.org%2Fresponse.xml`. The file server must allow cross-origin
requests.

The page talks to the same Python through a small JSON API (`seismic_response.web_api`). With the local
server that is plain HTTP on the loopback interface (requests with a foreign `Host` or `Origin` are
refused). On a static host it loads Pyodide from a CDN and runs the package in the browser.

Each loaded file or fetch can be validated from the page, including StationXML files whose responses cannot be
evaluated; RESP and SAC PZ loads get the response rules. Violations are listed below the stage table and link to their channel epoch; they download as the CSV
`stationxml-validator` prints. In the browser, lxml is loaded from Pyodide's package repository the first time a
file is validated, and temporary networks are listed with an unknown year (the FDSN networks service is not
queried).

### Deliberate differences from evalresp

* **Default output unit.** With no unit requested, responses are evaluated in the units documented in the
  response (equivalent to `def` in evalresp): counts per m/s for a velocity sensor, counts per m/s² for
  an accelerometer, counts per pascal for a pressure sensor, and so on. Any documented unit, or none, is
  accepted. This applies to the library (`evaluate()`), `pyevalresp`, the web API and the GUI. evalresp
  defaults to `vel`; pass `-u vel` (or `unit="vel"`) for that.

  Because evalresp 5.1.0 refuses `dis`, `vel` and `acc` for a response whose input units are not ground
  motion, its default fails on pressure, tesla, degrees C, counts or volts inputs and on responses with no
  documented input units; this package evaluates them as documented. Requesting `dis`, `vel` or `acc`
  explicitly fails here too. These require the first stage that documents input units to use a
  ground-motion unit: `M`, `M/S`, `M/SEC`, or an acceleration form (`M/S**2`, `M/S^2`, `M/S2`, `M/S/S` and
  their `SEC` equivalents), each with an optional `N`, `M` or `C` prefix. The unit symbol is the text
  before the first space, hyphen, comma or parenthesis, so a description is optional. Any other input
  unit, or none, is an error; use `def` for those responses.

## Limitations

* **Polynomial responses (blockette 62)** are evaluated at `b62_x` (default 0, any value allowed) as the
  first derivative of the MacLaurin polynomial; a negative slope is a negative real response, as in
  evalresp 5.1.0 and later.
* **Response-list interpolation** (`-il`, or `interpolate_list=True`) resamples a blockette 55 response
  at the requested frequencies with a natural cubic spline in log10(frequency), interpolating
  log10(amplitude) and the unwrapped phase. If any listed frequency or amplitude, or any requested
  frequency, is not positive it falls back to linear space with a warning. Requested frequencies outside
  the list's range are dropped with a warning, and the list frequencies must be strictly increasing.
  A response list may be in any stage. Without interpolation the output is at the listed frequencies, and
  several lists must share them; with it, every evaluated list is interpolated and only the range common to
  all of them is kept. `-ii` is accepted as an alias. This matches evalresp releases that include the spline fixes; evalresp
  5.0.1 and earlier give different values for requested frequencies that are not listed, because they
  swap two spline coefficients (the result is not smooth on unevenly spaced frequencies) and interpolate in
  linear space, where steep roll-offs can overshoot or go negative.
* **RESP dictionary references** (blockette 60 and the blockette 4x lookups) are not supported and raise
  `ResponseParseError`.
* Analog (non-Z) coefficient filters are rejected, as in evalresp.

## How closely does it match evalresp?

The numerical code is a port of evalresp's own logic (stage consistency checks, gain/normalization
handling, FIR/IIR/pole-zero evaluation, unit conversion, phase unwrapping) rather than a re-derivation.
It is checked against a built evalresp in two ways:

* **Golden tests** (`tests/test_golden.py`, run everywhere): 377 results captured from the C program
  (evalresp 5.1.0) for real and synthetic responses and a selection of evalresp's own test responses, over a
  matrix of options (units, `-ts`, estimated delay, stage ranges, `-il`, `-b62_x`), matched to within the
  7 digits it prints. Each point may also differ by up to 1e-14 of the response's peak (floating-point
  cancellation near a stopband), and points where both values are below 1e-9 of the peak (such as a FIR
  response above Nyquist) are numerical noise and are not compared.
* **Live comparison** (`tools/compare_evalresp.py BINARY FILES...`, needs a built C evalresp, 5.1.0):
  2,850 complex-spectrum comparisons over every response in evalresp's own test data and 389 over this
  repository's fixtures, and 952 FAP/AP text comparisons on evalresp's test data (`--formats`, which
  includes phase unwrapping), with no mismatches. Points above the Nyquist frequency of the evaluated
  decimation stages, where FIRs alias and the response is ill-conditioned, are compared to 1e-4
  (`--rtol-above-nyquist`) instead of 2e-6.

Confirmed matching: Laplace (rad/s and Hz) and Z-transform poles/zeros, asymmetric/even/odd-symmetric
FIR (including continuation blockettes and delay correction), IIR coefficients, response lists, gain-only
stages, sensitivity-frequency renormalization, `dis`/`vel`/`acc`/`def` conversion including nm/mm/cm
inputs, `-ts`, `-use-estimated-delay` and stage ranges.

## References

* **SEED**: [SEED Reference Manual, SEED Format Version 2.4](https://www.fdsn.org/pdf/SEEDManual_V2.4.pdf)
  (FDSN), which defines the response blockettes that RESP files carry, and the
  [FDSN publications](https://www.fdsn.org/publications/) page.
* **evalresp**: the [evalresp repository](https://github.com/EarthScope/evalresp) and the
  [5.1.0 development version](https://github.com/EarthScope/evalresp/tree/develop) this package is validated against.
* **SAC poles and zeros**: Goldstein, P., Dodge, D., Firpo, M., and Minner, L. (2003). SAC2000: Signal
  processing and analysis tools for seismologists and engineers. In W. H. K. Lee, H. Kanamori, P. C. Jennings,
  and C. Kisslinger (Eds.), *International Handbook of Earthquake and Engineering Seismology*, Part B, ch. 85.5,
  pp. 1613–1614. Academic Press, London.
  [doi:10.1016/S0074-6142(03)80284-X](https://doi.org/10.1016/S0074-6142(03)80284-X)
* **StationXML Validator**: Suleiman, Y. and Ronan, T., [iris-edu/StationXML-Validator](https://github.com/iris-edu/StationXML-Validator)
  1.9.0, the Java program `seismic_response.validation` is ported from.
* **Related FDSN standards** used by this package: [StationXML](https://docs.fdsn.org/projects/stationxml/en/latest/)
  and [Source Identifiers](https://docs.fdsn.org/projects/source-identifiers/en/latest/).

## Development

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest                      # ~1300 tests, about 15 seconds
ruff check src tests tools
ruff format src tests tools
```

`tools/make_synthetic.py` and `tools/make_golden.py` regenerate the synthetic fixtures and the golden
reference results (the latter needs a built C evalresp). `tests/pyodide/` holds the WebAssembly smoke
test run in CI; see `.github/workflows/tests.yml`.

The validation tests are in `tests/validation/`; `UPDATE_GOLDEN=1 pytest tests/validation/test_corpus.py` rewrites
their golden CSVs. `tools/compare_stationxml_validator.py` runs the Java validator jar and this package on the same files and
reports where their output differs; arguments after `--` go to both validators:

```sh
python tools/compare_stationxml_validator.py /path/to/stationxml --jobs 8 --out compare-out -- --ignore-warnings
```

By default the jar is `../stationxml-validator/target/stationxml-validator-1.9.0-jar-with-dependencies.jar`; set
`--jar` or `STATIONXML_VALIDATOR_JAR` to use another. See `compare-out/report.md` for the summary, and add
`--diffs` for a diff per differing file.

The package is distributed under the Apache License, version 2.0 (see `LICENSE`).
