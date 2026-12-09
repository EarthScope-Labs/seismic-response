"""The JSON API behind the GUI, and the local server that exposes it."""

import http.client
import io
import json
import socket
import sys
import threading
import zipfile

import pytest
from conftest import DATA

from seismic_response import _validation, web_api
from seismic_response.gui import server

ANMO = (DATA / "real" / "RESP.IU.ANMO.00.BHZ").read_bytes()


@pytest.fixture(autouse=True)
def fresh_session():
    web_api.clear()
    yield
    web_api.clear()


def request(channel=0, **kw):
    req = {"channel": channel, "frequencies": {"min": 0.01, "max": 10, "count": 3, "spacing": "log"}, "unit": "vel"}
    req.update(kw)
    return json.dumps(req)


# ------------------------------------------------------------------ web_api


def test_load_list_and_select():
    assert json.loads(web_api.load("RESP.IU.ANMO.00.BHZ", ANMO)) == {"ok": True, "added": 2, "load": 0}
    chans = json.loads(web_api.channels())
    assert [c["id"] for c in chans] == [0, 1]
    first = chans[0]
    assert first["source_id"] == "FDSN:IU_ANMO_00_B_H_Z" and first["end"] == "2000-10-19T16:00:00Z"
    assert chans[1]["end"] is None
    assert first["instrument"] == ""
    assert first["stages"][0]["sequence"] == 1 and first["stages"][0]["gain"] == 2061.68
    assert json.loads(web_api.select("FDSN:IU_ANMO_*", "1999-06-01T00:00:00Z")) == [0]
    assert json.loads(web_api.select("FDSN:IU_ANMO_*", "2005-01-01T00:00:00Z")) == [1]
    assert json.loads(web_api.select("FDSN:XX_*", None)) == []


def test_loads_are_kept_separate():
    assert json.loads(web_api.load("a.resp", ANMO))["load"] == 0
    assert json.loads(web_api.load("b.resp", ANMO))["load"] == 1
    chans = json.loads(web_api.channels())
    assert [(c["load"], c["origin"]) for c in chans] == [(0, "a.resp"), (0, "a.resp"), (1, "b.resp"), (1, "b.resp")]
    t = "2005-01-01T00:00:00Z"
    assert json.loads(web_api.select("FDSN:IU_ANMO_*", t)) in ([1], [3])
    assert json.loads(web_api.select("FDSN:IU_ANMO_*", t, 0)) == [1]
    assert json.loads(web_api.select("FDSN:IU_ANMO_*", t, 1)) == [3]
    assert json.loads(web_api.select("FDSN:IU_ANMO_*", t, 7)) == []
    web_api.clear()
    assert json.loads(web_api.load("c.resp", ANMO))["load"] == 0


def test_evaluate_matches_known_values_and_is_json_safe():
    web_api.load("x", ANMO)
    res = json.loads(web_api.evaluate_response(request()))
    assert res["ok"] and res["frequencies"][0] == pytest.approx(0.01)
    assert res["amplitude"] == pytest.approx([650419272.37, 988160706.75, 24021.2399], rel=1e-7)
    assert res["phase"][0] == pytest.approx(53.53581, rel=1e-6)
    assert res["info"]["calculated_sensitivity"] == pytest.approx(864678843.1, rel=1e-9)
    json.dumps(res, allow_nan=False)  # no NaN/Infinity: the browser's JSON.parse would reject them


def test_per_stage_unwrap_and_stage_range():
    web_api.load("x", ANMO)
    res = json.loads(web_api.evaluate_response(request(per_stage=True, unwrap=True, stages=[1, 2])))
    assert sorted(res["stage_values"]) == ["1", "2"]
    assert [s["selected"] for s in res["info"]["stages"]][:3] == [True, True, False]


def test_response_lists_are_interpolated_on_request():
    web_api.load("station-list.xml", (DATA / "evalresp" / "station-list.xml").read_bytes())
    freqs = {"min": 0.1, "max": 1, "count": 5, "spacing": "log"}
    listed = json.loads(web_api.evaluate_response(request(frequencies=freqs, unit="def")))
    interpolated = json.loads(web_api.evaluate_response(request(frequencies=freqs, unit="def", interpolate_list=True)))
    assert listed["ok"] and interpolated["ok"]
    assert listed["frequencies"] != interpolated["frequencies"]
    assert interpolated["frequencies"] == pytest.approx([0.1, 0.1778279, 0.3162278, 0.5623413, 1.0])


def test_errors_are_returned_not_raised():
    web_api.load("x", ANMO)
    bad = json.loads(web_api.evaluate_response(request(unit="parsecs")))
    assert not bad["ok"] and "Unit" in bad["error"]
    assert not json.loads(web_api.evaluate_response(request(channel=99)))["ok"]
    assert not json.loads(web_api.evaluate_response("not json"))["ok"]
    assert not json.loads(web_api.load("junk.txt", "nothing useful here"))["ok"]
    assert not json.loads(web_api.evaluate_response(request(stages=[40, 50])))["ok"]
    assert json.loads(web_api.call("nonsense"))["ok"] is False
    # JSON 1e999 is an infinite float, which int() rejects with OverflowError
    huge = '{"channel": 0, "frequencies": {"count": 1e999}}'
    for reply in (
        web_api.call("evaluate", huge),
        web_api.call("export", huge, "fap"),
        web_api.call("select", "*", None, float("inf")),
        web_api.call("validate", float("inf")),
        web_api.call("validate", 0, '{"ignore_rules": [1e999]}'),
        web_api.call("version", "extra argument"),
    ):
        assert json.loads(reply)["ok"] is False


@pytest.mark.parametrize(
    "req",
    [
        "[1]",
        request(channel=-1),
        request(channel=None),
        request(frequencies=5),
        request(stages=[1]),
        request(stages="12"),
        request(stages=[1, "x"]),
        request(exclude_stages="12"),
        request(exclude_stages=[{}]),
        request(frequencies={"count": 0}),
        request(frequencies={"count": 20001}),
    ],
)
def test_malformed_requests_are_returned_not_raised(req):
    web_api.load("x", ANMO)
    for reply in (web_api.call("evaluate", req), web_api.call("export", req, "fap")):
        assert json.loads(reply)["ok"] is False


def test_export_text_formats():
    web_api.load("x", ANMO)
    fap = json.loads(web_api.export_text(request(), "fap"))
    assert fap["filename"] == "FAP.IU.ANMO.00.BHZ" and fap["text"].splitlines()[0].startswith(
        "1.000000E-02 6.504193E+08"
    )
    ap = json.loads(web_api.export_text(request(), "ap"))
    assert "# AMP.IU.ANMO.00.BHZ" in ap["text"] and "# PHASE.IU.ANMO.00.BHZ" in ap["text"]
    cs = json.loads(web_api.export_text(request(), "cs"))
    assert cs["filename"].startswith("SPECTRA.")
    assert not json.loads(web_api.export_text(request(), "pdf"))["ok"]


# ------------------------------------------------------------------ validation

VALIDATION = DATA / "validation"
NOT_SCHEMA_VALID = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1" schemaVersion="1.1">'
    b"<Source>test</Source></FDSNStationXML>"
)
needs_validator = pytest.mark.skipif(not _validation.available(), reason="stationxml-validator is not installed")


@pytest.fixture
def without_validator(monkeypatch):
    monkeypatch.setitem(sys.modules, "stationxml_validator", None)


@needs_validator
def test_validate_reports_violations_in_command_line_order():
    load = json.loads(web_api.load("F1_220.xml", (VALIDATION / "F1_220.xml").read_bytes()))["load"]
    text = web_api.validate(load)
    json.loads(text, parse_constant=lambda c: pytest.fail(f"non-JSON constant {c}"))
    res = json.loads(text)
    assert res["ok"] and res["scope"] == "validation" and res["load"] == load and res["name"] == "F1_220.xml"
    assert res["passed"] is False and res["errors"] == 0 and res["warnings"] == len(res["violations"]) == 21
    first = res["violations"][0]
    assert set(first) == {"rule", "severity", "network", "station", "location", "channel", "start", "end", "message"}
    assert (first["rule"], first["severity"], first["network"], first["station"]) == (222, "Warning", "XX", "TPASS")
    assert [(v["rule"], v["message"]) for v in res["violations"]] == sorted(
        (v["rule"], v["message"]) for v in res["violations"]
    )
    assert res["networks"] == ["XX:XXunknown"]  # temporary networks are not looked up


@needs_validator
def test_validate_options():
    web_api.load("F1_220.xml", (VALIDATION / "F1_220.xml").read_bytes())
    assert json.loads(web_api.validate(0, json.dumps({"ignore_warnings": True})))["passed"] is True
    res = json.loads(web_api.validate(0, json.dumps({"ignore_rules": [402]})))
    assert {v["rule"] for v in res["violations"]} == {222}


@needs_validator
def test_validate_passed_document_from_decoded_text():
    # The page hands over decoded text; the document declares ISO-8859-1.
    text = (DATA / "real" / "station-3.xml").read_text("latin-1")
    assert text.startswith('<?xml version="1.0" encoding="ISO-8859-1"?>')
    web_api.load("station-3.xml", text)
    res = json.loads(web_api.validate(0, json.dumps({"ignore_warnings": True})))
    assert res["ok"] and res["passed"] and res["networks"] == ["ZH:ZHunknown"]


@needs_validator
def test_validate_schema_error():
    # The response parser rejects the document, but it is kept for validation.
    loaded = json.loads(web_api.load("bad.xml", NOT_SCHEMA_VALID))
    assert loaded["ok"] is False and loaded["load"] == 0 and loaded["error"]
    assert json.loads(web_api.channels()) == []
    assert json.loads(web_api.sources()) == [{"load": 0, "name": "bad.xml", "stationxml": True}]
    assert json.loads(web_api.load("RESP.IU.ANMO.00.BHZ", ANMO))["load"] == 1
    res = json.loads(web_api.validate(0))
    assert res["ok"] is False and res["schema"] is True and res["error"].startswith("line ")


@needs_validator
def test_validate_resp_and_sacpz_against_the_response_rules():
    web_api.load("RESP.IU.ANMO.00.BHZ", ANMO)
    res = json.loads(web_api.validate(0))
    assert res["ok"] and res["passed"] and res["networks"] == ["IU"]
    web_api.load("pz_hz_fir_odd.resp", (DATA / "synthetic" / "pz_hz_fir_odd.resp").read_text())
    res = json.loads(web_api.validate(1))
    assert [(v["rule"], v["severity"], v["channel"]) for v in res["violations"]] == [
        (431, "Warning", "BHZ"),
        (432, "Warning", "BHZ"),
    ]
    web_api.load("PFO.pz", (DATA / "synthetic" / "sacpz_II_PFO_BHZ.pz").read_text())
    assert json.loads(web_api.validate(2))["passed"]


def test_validate_runs_response_checks_without_validator(without_validator):
    assert json.loads(web_api.version())["validation"] is False
    web_api.load("RESP.IU.ANMO.00.BHZ", ANMO)
    res = json.loads(web_api.validate(0))
    assert res["ok"] and res["scope"] == "response" and res["passed"] and res["networks"] == ["IU"]
    web_api.load("pz_hz_fir_odd.resp", (DATA / "synthetic" / "pz_hz_fir_odd.resp").read_text())
    res = json.loads(web_api.validate(1))
    assert res["errors"] == 0 and res["warnings"] == 2
    first = res["violations"][0]
    assert first == {
        "rule": 431,
        "severity": "Warning",
        "network": "SY",
        "station": "SYN1",
        "location": "00",
        "channel": "BHZ",
        "start": "2000-01-01T00:00:00",
        "end": None,
        "message": "[stage 01] NormalizationFactor 2.5 gives a gain of 2.5 at 1 Hz, not 1",
    }
    assert json.loads(web_api.validate(1, json.dumps({"ignore_warnings": True})))["passed"]
    assert [v["rule"] for v in json.loads(web_api.validate(1, json.dumps({"ignore_rules": [431]})))["violations"]] == [
        432
    ]
    web_api.load("PFO.pz", (DATA / "synthetic" / "sacpz_II_PFO_BHZ.pz").read_text())
    assert json.loads(web_api.validate(2))["passed"]
    web_api.load("F1_220.xml", (VALIDATION / "F1_220.xml").read_bytes())
    res = json.loads(web_api.validate(3))
    assert res["ok"] and res["passed"] and res["networks"] == ["XX"]


def test_response_checks_of_unreadable_stationxml(without_validator):
    web_api.load("bad.xml", NOT_SCHEMA_VALID)
    res = json.loads(web_api.validate(0))
    assert res["ok"] is False and res["schema"] is False and res["error"]


def test_validation_hooks_give_the_install_hint(without_validator, capsys):
    from seismic_response import SeismicResponseError, cli, validate_stationxml

    with pytest.raises(SeismicResponseError, match=r"pip install 'seismic-response\[validation\]'"):
        validate_stationxml(DATA / "real" / "station-3.xml")
    assert cli.main(["validate", str(DATA / "real" / "station-3.xml")]) == 1
    assert "seismic-response[validation]" in capsys.readouterr().err


def test_validation_hooks_name_a_missing_dependency(monkeypatch, capsys):
    from seismic_response import SeismicResponseError, cli, validate_stationxml

    def import_module(name):
        raise ModuleNotFoundError("No module named 'lxml'", name="lxml")

    monkeypatch.setattr(_validation.importlib, "import_module", import_module)
    with pytest.raises(SeismicResponseError, match="requires the lxml package"):
        validate_stationxml(DATA / "real" / "station-3.xml")
    assert cli.main(["validate", str(DATA / "real" / "station-3.xml")]) == 1
    assert "requires the lxml package" in capsys.readouterr().err


def test_validate_rejects_bad_requests():
    web_api.load("RESP.IU.ANMO.00.BHZ", ANMO)
    assert json.loads(web_api.validate(5)) == {"ok": False, "schema": False, "error": "No such load"}
    for args in [("x",), (None,), (0, "[1]"), (0, "{bad"), (0, '{"ignore_rules": ["x"]}')]:
        res = json.loads(web_api.call("validate", *args))
        assert res["ok"] is False and res["schema"] is False


def test_sources_lists_loads_and_clear_forgets_them():
    web_api.load("RESP.IU.ANMO.00.BHZ", ANMO)
    web_api.load("F1_220.xml", (VALIDATION / "F1_220.xml").read_bytes())
    web_api.load("bad.txt", "not a response")
    assert json.loads(web_api.sources()) == [
        {"load": 0, "name": "RESP.IU.ANMO.00.BHZ", "stationxml": False},
        {"load": 1, "name": "F1_220.xml", "stationxml": True},
    ]
    web_api.clear()
    assert json.loads(web_api.sources()) == []
    web_api.load("F1_220.xml", (VALIDATION / "F1_220.xml").read_bytes())
    assert json.loads(web_api.validate(0))["ok"]


# ------------------------------------------------------------------ server


@pytest.fixture
def live_server():
    srv = server._Server(("127.0.0.1", 0), server._Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def http_call(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body=body, headers=headers or {})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, resp.getheader("Content-Type"), data


def test_server_responses_cannot_be_framed_or_sniffed(live_server):
    for method, path in [("GET", "/"), ("GET", "/missing.js"), ("POST", "/api/clear")]:
        conn = http.client.HTTPConnection("127.0.0.1", live_server, timeout=10)
        conn.request(method, path, body="[]" if method == "POST" else None)
        resp = conn.getresponse()
        resp.read()
        conn.close()
        assert resp.getheader("X-Frame-Options") == "DENY"
        assert resp.getheader("Content-Security-Policy") == "frame-ancestors 'none'"
        assert resp.getheader("X-Content-Type-Options") == "nosniff"


def test_server_serves_the_page_and_assets(live_server):
    for path, ctype in [("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css")]:
        status, ct, body = http_call(live_server, "GET", path)
        assert status == 200 and ct.startswith(ctype) and body
    assert b"Seismic Response" in http_call(live_server, "GET", "/")[2]
    assert http_call(live_server, "GET", "/missing.js")[0] == 404
    assert http_call(live_server, "GET", "/../pyproject.toml")[0] == 404  # no path traversal
    assert http_call(live_server, "GET", "/%2e%2e/%2e%2e/etc/passwd")[0] == 404


def test_server_api_round_trip(live_server):
    assert json.loads(http_call(live_server, "GET", "/api/ping")[2])["ok"]
    body = json.dumps(["RESP.IU.ANMO.00.BHZ", ANMO.decode("utf-8")])
    status, _, data = http_call(live_server, "POST", "/api/load", body)
    assert status == 200 and json.loads(data) == {"ok": True, "added": 2, "load": 0}
    status, _, data = http_call(live_server, "POST", "/api/evaluate", json.dumps([request()]))
    assert json.loads(data)["ok"]
    body = json.dumps(["F1_220.xml", (VALIDATION / "F1_220.xml").read_text("utf-8")])
    assert json.loads(http_call(live_server, "POST", "/api/load", body)[2])["load"] == 1
    data = json.loads(http_call(live_server, "POST", "/api/validate", json.dumps([1, '{"ignore_warnings": true}']))[2])
    assert data["ok"] and data["passed"]
    # malformed bodies are answered, not crashed on
    assert json.loads(http_call(live_server, "POST", "/api/load", "{}")[2])["ok"] is False


def test_server_rejects_foreign_hosts_and_origins(live_server):
    """Protect the local API from DNS-rebinding and cross-site requests."""
    assert http_call(live_server, "GET", "/api/ping", headers={"Host": "evil.example"})[0] == 403
    assert http_call(live_server, "POST", "/api/clear", "[]", {"Origin": "https://evil.example"})[0] == 403
    assert http_call(live_server, "POST", "/api/clear", "[]", {"Origin": f"http://127.0.0.1:{live_server}"})[0] == 200


def test_server_rejects_bad_lengths_and_stalled_bodies(live_server, monkeypatch):
    assert http_call(live_server, "POST", "/api/clear", headers={"Content-Length": "-1"})[0] == 400
    monkeypatch.setattr(server._Handler, "timeout", 0.5)
    with socket.create_connection(("127.0.0.1", live_server), timeout=10) as sock:
        host = f"127.0.0.1:{live_server}"
        sock.sendall(f"POST /api/clear HTTP/1.1\r\nHost: {host}\r\nContent-Length: 100\r\n\r\n[]".encode())
        reply = sock.recv(1024)
    assert reply.startswith(b"HTTP/1.0 408")


def test_server_reports_unusable_ports(live_server, capsys):
    assert server.serve(port=70000, open_browser=False) == 2
    if sys.platform != "win32":  # SO_REUSEADDR lets Windows bind a port in use
        assert server.serve(port=live_server, open_browser=False) == 2
    assert "cannot listen" in capsys.readouterr().err


def test_server_starts_with_stationxml_it_can_only_validate(tmp_path, capsys):
    xml = tmp_path / "empty.xml"
    xml.write_text('<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1"/>')
    assert server.serve(port=70000, open_browser=False, files=[str(xml)]) == 2  # loaded, then the port fails
    err = capsys.readouterr().err
    assert "warning:" in err and "No Channel" in err and "cannot listen" in err
    assert [s["name"] for s in json.loads(web_api.sources())] == ["empty.xml"]
    resp = tmp_path / "bad.resp"
    resp.write_text("# not a response\n")
    assert server.serve(port=70000, open_browser=False, files=[str(resp)]) == 5


def test_server_refuses_to_bind_to_public_interfaces(capsys):
    assert server.serve(host="0.0.0.0", open_browser=False) == 2
    assert "loopback" in capsys.readouterr().err


def test_package_zip_for_pyodide_is_sources_without_gui():
    names = zipfile.ZipFile(io.BytesIO(server.package_zip())).namelist()
    assert "seismic_response/__init__.py" in names and "seismic_response/web_api.py" in names
    assert "seismic_response/checks.py" in names
    assert not any("/gui/" in n for n in names)
    assert all(n.endswith((".py", ".xsd")) for n in names)
    bundled = "stationxml_validator/resources/station.1.1.xsd" in names
    assert bundled == _validation.available()
    if bundled:
        assert "stationxml_validator/cli.py" in names


def test_package_zip_without_validator(monkeypatch):
    monkeypatch.setattr(server, "_validator_dir", lambda: None)
    names = zipfile.ZipFile(io.BytesIO(server.package_zip())).namelist()
    assert names and not any(n.startswith("stationxml_validator/") for n in names)


def test_static_build(tmp_path):
    server.build_static(tmp_path / "site")
    produced = {p.name for p in (tmp_path / "site").iterdir()}
    assert {"index.html", "app.js", "style.css", "seismic_response.zip"} <= produced


def test_exclude_stages_and_version():
    web_api.load("x", ANMO)
    res = json.loads(web_api.evaluate_response(request(exclude_stages=[2])))
    assert res["ok"]
    flags = {s["sequence"]: s["selected"] for s in res["info"]["stages"]}
    assert flags[2] is False and flags[1] is True
    assert json.loads(web_api.call("version"))["version"]
