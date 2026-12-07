"""JSON API used by the interactive GUI.

Every function takes and returns plain strings/JSON so that the identical code can
be driven either from JavaScript through Pyodide (the browser runs this Python
via WebAssembly) or over HTTP by the local GUI server.  The module keeps loaded
responses in a process-wide session store.  :func:`validate` uses the stationxml-validator
package when it is installed, which needs lxml; under Pyodide the page loads the lxml package
before calling it.  Without it, :func:`validate` runs the numerical response checks.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Optional, Tuple, Union

from . import __version__, _validation, parse_response
from .checks import WARNING, check_file
from .errors import ChannelNotFoundError, ResponseValueError, SeismicResponseError
from .evaluate import evaluate, generate_frequencies, phase_degrees
from .model import Channel
from .output import render
from .selection import select_channels
from .stationxml import looks_like_stationxml
from .timeutil import format_iso_time, format_report_time, parse_iso_time

__all__ = [
    "load",
    "clear",
    "channels",
    "sources",
    "select",
    "evaluate_response",
    "export_text",
    "validate",
    "version",
    "call",
]

_MAX_POINTS = 20000  # most frequencies one request may evaluate (the page enforces the same limit)

_store: List[Channel] = []
_loads: List[int] = []  # load number of each _store entry
_next_load = 0
_sources: Dict[int, Tuple[str, Union[str, bytes], bool]] = {}  # load number -> (name, content, is StationXML)


def _num(x: float) -> Optional[float]:
    """JSON cannot carry inf/nan; send ``null`` instead."""
    return x if (isinstance(x, float) and math.isfinite(x)) or isinstance(x, int) else None


def _stage_json(st) -> Dict[str, Any]:
    return {
        "sequence": st.sequence,
        "kind": st.filter_kind,
        "input_units": st.input_units,
        "output_units": st.output_units,
        "gain": _num(st.gain.value) if st.gain else None,
        "gain_frequency": _num(st.gain.frequency) if st.gain else None,
        "sample_rate": _num(st.decimation.input_sample_rate) if st.decimation else None,
        "decimation_factor": st.decimation.factor if st.decimation else None,
    }


def _channel_json(index: int, c: Channel) -> Dict[str, Any]:
    return {
        "id": index,
        "load": _loads[index],
        "source_id": c.source_id,
        "nslc": c.nslc,
        "network": c.network,
        "station": c.station,
        "location": c.location,
        "channel": c.channel,
        "start": format_iso_time(c.start_time),
        "end": format_iso_time(c.end_time),
        "origin": c.origin,
        "instrument": c.instrument,
        "stages": [_stage_json(s) for s in c.stages],
    }


def version() -> str:
    """Package version, and whether StationXML validation is available."""
    return json.dumps({"version": __version__, "validation": _validation.available()})


def clear() -> str:
    """Forget all loaded responses."""
    global _next_load
    _store.clear()
    _loads.clear()
    _sources.clear()
    _next_load = 0
    return json.dumps({"ok": True})


def load(name: str, content: str) -> str:
    """Parse StationXML/RESP text and add its channels to the session.

    Returns ``{"ok": true, "added": n, "load": k}`` or ``{"ok": false, "error": "..."}``,
    where ``k`` numbers this call (0, 1, ...) and tags its channels.  Every load is kept
    for :func:`validate`, as is StationXML whose responses cannot be read: the error
    result then also carries its ``load`` number.
    """
    global _next_load
    stationxml = looks_like_stationxml(content)
    try:
        found = parse_response(content, origin=name)
    except Exception as exc:  # malformed input must never break the UI
        error = str(exc) if isinstance(exc, SeismicResponseError) else f"Could not read {name!r}: {exc}"
        if not stationxml:
            return json.dumps({"ok": False, "error": error})
        _sources[_next_load] = (name, content, True)
        _next_load += 1
        return json.dumps({"ok": False, "error": error, "load": _next_load - 1})
    load_id = _next_load
    _next_load += 1
    _store.extend(found)
    _loads.extend([load_id] * len(found))
    _sources[load_id] = (name, content, stationxml)
    return json.dumps({"ok": True, "added": len(found), "load": load_id})


def channels() -> str:
    """All loaded channel epochs."""
    return json.dumps([_channel_json(i, c) for i, c in enumerate(_store)])


def sources() -> str:
    """Loads that can be validated: ``[{"load": k, "name": "...", "stationxml": bool}, ...]``."""
    return json.dumps([{"load": k, "name": name, "stationxml": xml} for k, (name, _, xml) in sorted(_sources.items())])


def select(source_id: str = "*", time: Optional[str] = None, load: Optional[int] = None) -> str:
    """Channel ids matching a Source ID glob (and time), following evalresp's epoch rules.

    A non-null ``load`` restricts the candidates to channels from that load.
    """
    try:
        t = parse_iso_time(time) if time else None
        wanted = int(load) if load is not None else None
    except (ValueError, TypeError, OverflowError) as exc:
        return json.dumps({"ok": False, "error": str(exc)})
    pattern = source_id or "*"
    pool = [c for c, n in zip(_store, _loads) if wanted is None or n == wanted]
    found = select_channels(pool, pattern, time=t)
    found_ids = {id(c) for c in found}
    ids = [i for i, c in enumerate(_store) if id(c) in found_ids]
    return json.dumps(ids)


def _request_channel(req: Dict[str, Any]) -> Channel:
    try:
        index = int(req["channel"])
    except (KeyError, ValueError, TypeError):
        index = -1
    if not 0 <= index < len(_store):
        raise ChannelNotFoundError("No such channel loaded")
    return _store[index]


def _compute(req: Any):
    if not isinstance(req, dict):
        raise ResponseValueError("request must be a JSON object")
    chan = _request_channel(req)
    fr = req.get("frequencies", {})
    if not isinstance(fr, dict):
        raise ResponseValueError("'frequencies' must be an object")
    count = int(fr.get("count", 200))
    if not 1 <= count <= _MAX_POINTS:
        raise ResponseValueError(f"Number of frequencies must be between 1 and {_MAX_POINTS}")
    freqs = generate_frequencies(
        float(fr.get("min", 0.0001)),
        float(fr.get("max", 50.0)),
        count,
        linear=fr.get("spacing", "log") == "lin",
    )
    stages = req.get("stages")
    if stages is not None:
        if not isinstance(stages, list) or len(stages) != 2:
            raise ResponseValueError("'stages' must be [first, last]")
        stages = tuple(None if x is None else int(x) for x in stages)
    exclude = req.get("exclude_stages") or []
    if not isinstance(exclude, list):
        raise ResponseValueError("'exclude_stages' must be a list of stage numbers")
    return evaluate(
        chan,
        freqs,
        unit=req.get("unit", "def"),
        stages=stages,
        use_total_sensitivity=bool(req.get("total_sensitivity", False)),
        use_estimated_delay=bool(req.get("estimated_delay", False)),
        b62_x=float(req.get("b62_x", 0.0)),
        per_stage=bool(req.get("per_stage", False)),
        exclude_stages=[int(x) for x in exclude] or None,
    )


def evaluate_response(request: str) -> str:
    """Evaluate a response; ``request`` is a JSON object (see :func:`_compute`)."""
    try:
        req = json.loads(request)
        res = _compute(req)
    except SeismicResponseError as exc:
        return json.dumps({"ok": False, "error": str(exc)})
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        return json.dumps({"ok": False, "error": f"Invalid request: {exc}"})

    unwrap = bool(req.get("unwrap", False))
    out: Dict[str, Any] = {
        "ok": True,
        "frequencies": res.frequencies,
        "amplitude": [_num(a) for a in res.amplitudes],
        "phase": [_num(p) for p in res.phases(unwrap=unwrap)],
        "real": [_num(v.real) for v in res.values],
        "imag": [_num(v.imag) for v in res.values],
        "unit": res.unit,
        "info": {
            "input_units": res.info.input_units,
            "output_units": res.info.output_units,
            "requested_unit": res.info.requested_unit,
            "reported_sensitivity": _num(res.info.reported_sensitivity),
            "calculated_sensitivity": _num(res.info.calculated_sensitivity),
            "sensitivity_frequency": _num(res.info.sensitivity_frequency),
            "stages": [
                {
                    "sequence": s.sequence,
                    "kind": s.kind,
                    "gain": _num(s.gain) if s.gain is not None else None,
                    "gain_frequency": _num(s.gain_frequency) if s.gain_frequency is not None else None,
                    "description": s.description,
                    "selected": s.selected,
                }
                for s in res.info.stages
            ],
        },
        "warnings": res.info.warnings,
    }
    if res.stage_values:
        out["stage_values"] = {
            str(seq): {
                "amplitude": [_num(abs(v)) for v in vals],
                "phase": [_num(p) for p in phase_degrees(vals, unwrap=unwrap)],
            }
            for seq, vals in res.stage_values.items()
        }
    return json.dumps(out)


def export_text(request: str, fmt: str = "fap") -> str:
    """Response as evalresp text output (``fap``, ``ap`` or ``cs``).

    For ``ap`` the amplitude and phase listings are joined, each preceded by its
    file name as a ``#`` comment line.
    """
    try:
        req = json.loads(request)
        res = _compute({**req, "per_stage": False} if isinstance(req, dict) else req)
        parts = render(res, fmt, unwrap=bool(req.get("unwrap", False)))
    except (SeismicResponseError, ValueError, TypeError, KeyError, OverflowError) as exc:
        return json.dumps({"ok": False, "error": str(exc)})
    if len(parts) == 1:
        return json.dumps({"ok": True, "filename": parts[0][0], "text": parts[0][1]})
    text = "".join(f"# {name}\n{body}" for name, body in parts)
    return json.dumps({"ok": True, "filename": f"AMPPHASE.{res.channel.nslc}", "text": text})


_XML_DECLARATION = re.compile(r"""^(\s*<\?xml[^>]*?\bencoding\s*=\s*)(["'])[^"']*\2""")


def _xml_bytes(content: Union[str, bytes]) -> bytes:
    """Bytes lxml can parse: decoded text is re-encoded as UTF-8 and its declaration says so."""
    if isinstance(content, bytes):
        return content
    text = _XML_DECLARATION.sub(r"\1\2UTF-8\2", content.lstrip("\ufeff"), count=1)
    return text.encode("utf-8")


def _violation_json(violation) -> Dict[str, Any]:
    from stationxml_validator.output import row

    rule, severity, network, station, channel, location, start, end, message = row(violation)
    return {
        "rule": violation.rule_id,
        "severity": severity,
        "network": network,
        "station": station,
        "location": location,
        "channel": channel,
        "start": start or None,
        "end": end or None,
        "message": message,
    }


def validate(load: int, options: str = "{}") -> str:
    """Validate a load: StationXML against the FDSN schema and the rules, RESP or SAC PZ against the response rules.

    ``options`` is a JSON object with optional ``ignore_warnings`` (bool) and
    ``ignore_rules`` (list of rule ids).  Returns ``{"ok": true, "scope", "load", "name",
    "passed", "errors", "warnings", "networks", "violations": [...]}``, with violations
    in the order the command line prints them; ``passed`` means no violation was found.
    Temporary networks are not looked up, so their year is ``unknown``.  A document that
    cannot be read gives ``{"ok": false, "schema": bool, "error": "..."}``, with
    ``schema`` true when it is malformed or does not conform to the schema.

    ``scope`` is ``"validation"`` with the stationxml-validator package.  Without it,
    ``scope`` is ``"response"``: only the numerical response checks (rules 430-437) run,
    ``schema`` is always false, and ``networks`` lists the network codes of the channels.
    """
    try:
        opts = json.loads(options) if isinstance(options, str) else options
        if not isinstance(opts, dict):
            raise ValueError("options must be a JSON object")
        ignore_rules = [int(r) for r in opts.get("ignore_rules") or []]
        ignore_warnings = bool(opts.get("ignore_warnings", False))
        load_id = int(load)
    except (ValueError, TypeError, OverflowError) as exc:
        return json.dumps({"ok": False, "schema": False, "error": f"Invalid request: {exc}"})
    if load_id not in _sources:
        return json.dumps({"ok": False, "schema": False, "error": "No such load"})
    name, content, stationxml = _sources[load_id]
    if not _validation.available():
        return _check_load(load_id, name, content, ignore_warnings, ignore_rules)

    try:
        validator = _validation.load()
    except SeismicResponseError as exc:
        return json.dumps({"ok": False, "schema": False, "error": str(exc)})
    from stationxml_validator import (
        SchemaValidationError,
        StationXMLError,
        Validator,
        network_labels,
        read_document,
        read_response_document,
    )

    try:
        if stationxml:
            document = read_document(_xml_bytes(content))
        else:
            document = read_response_document(content, origin=name)
    except SchemaValidationError as exc:
        return json.dumps({"ok": False, "schema": True, "error": str(exc)})
    except StationXMLError as exc:
        return json.dumps({"ok": False, "schema": False, "error": str(exc)})
    violations = validator.engine.sorted_violations(Validator(ignore_warnings, ignore_rules).validate(document))
    errors = sum(1 for v in violations if v.is_error)
    return json.dumps(
        {
            "ok": True,
            "scope": "validation",
            "load": load_id,
            "name": name,
            "passed": not violations,
            "errors": errors,
            "warnings": len(violations) - errors,
            "networks": network_labels(document),
            "violations": [_violation_json(v) for v in violations],
        }
    )


def _check_load(
    load_id: int, name: str, content: Union[str, bytes], ignore_warnings: bool, ignore_rules: List[int]
) -> str:
    """:func:`validate` of a load with the numerical response checks only."""
    data = content.encode("utf-8") if isinstance(content, str) else content
    try:
        checked = check_file(data, origin=name, skip=ignore_rules)
    except SeismicResponseError as exc:
        return json.dumps({"ok": False, "schema": False, "error": str(exc)})
    except Exception as exc:  # malformed input must never break the UI
        return json.dumps({"ok": False, "schema": False, "error": f"Could not read {name!r}: {exc}"})
    violations = []
    networks: List[str] = []
    for ch, findings in checked:
        if ch.network not in networks:
            networks.append(ch.network)
        for f in findings:
            if ignore_warnings and f.severity == WARNING:
                continue
            violations.append(
                {
                    "rule": f.rule,
                    "severity": f.severity.title(),
                    "network": ch.network,
                    "station": ch.station,
                    "location": ch.location,
                    "channel": ch.channel,
                    "start": format_report_time(ch.start_time) or None,
                    "end": format_report_time(ch.end_time) or None,
                    "message": f.message,
                }
            )
    violations.sort(key=lambda v: (v["rule"], v["message"]))
    errors = sum(1 for v in violations if v["severity"] == "Error")
    return json.dumps(
        {
            "ok": True,
            "scope": "response",
            "load": load_id,
            "name": name,
            "passed": not violations,
            "errors": errors,
            "warnings": len(violations) - errors,
            "networks": networks,
            "violations": violations,
        }
    )


_FUNCTIONS = {
    "version": version,
    "load": load,
    "clear": clear,
    "channels": channels,
    "sources": sources,
    "select": select,
    "evaluate": evaluate_response,
    "export": export_text,
    "validate": validate,
}


def call(name: str, *args: Any) -> str:
    """Dispatch by name (used by both the HTTP server and the Pyodide bridge); never raises."""
    try:
        func = _FUNCTIONS[name]
    except KeyError:
        return json.dumps({"ok": False, "error": f"Unknown function {name!r}"})
    try:
        return func(*args)
    except Exception as exc:
        return json.dumps({"ok": False, "error": f"{name} failed: {exc}"})
