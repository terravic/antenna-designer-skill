"""End-to-end CLI smoke, performance, error-code, and local SSE server tests."""

from __future__ import annotations

import http.client
import http.cookiejar
import json
import logging
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from scripts.serve_dashboard import (
    BoundedThreadingHTTPServer,
    DashboardState,
    make_handler,
    main as serve_main,
    validate_loopback_host,
)


def _cli(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/antenna_designer.py", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )


def test_cli_version_and_catalog(repo_root: Path) -> None:
    ver = _cli(repo_root, "--version")
    assert ver.returncode == 0
    assert "antenna-designer" in ver.stdout

    cat = _cli(repo_root, "--list-catalog")
    assert cat.returncode == 0
    data = json.loads(cat.stdout)
    assert len(data["antennas"]) == 9
    assert len(data["bands"]) == 14
    assert len(data["propagation_modes"]) == 5


@pytest.mark.parametrize(
    "sample_name",
    [
        "dipole_40m_100w.json",
        "nvis_80m_emcomm.json",
        "yagi_20m_3el_dx.json",
        "efhw_40m_1500w.json",
        "vertical_20m_qrp.json",
    ],
)
def test_cli_runs_all_synthetic_samples(repo_root: Path, tmp_path: Path, sample_name: str) -> None:
    out_html = tmp_path / "dash.html"
    res = _cli(repo_root, "--config", f"assets/samples/{sample_name}", "--output", str(out_html))
    assert res.returncode == 0, res.stderr
    assert out_html.is_file() and out_html.stat().st_size > 50_000
    assert "Peak Gain:" in res.stdout


def test_cli_full_exports_s1p_and_latency(repo_root: Path, tmp_path: Path) -> None:
    out_html = tmp_path / "nested" / "dashboard.html"
    out_json = tmp_path / "report.json"
    out_nec = tmp_path / "design.nec"
    out_s1p = tmp_path / "design.s1p"
    t0 = time.perf_counter()
    res = _cli(
        repo_root,
        "--config", "assets/samples/dipole_40m_100w.json",
        "--s1p", "assets/samples/synthetic_dipole_40m.s1p",
        "--bundle-library",
        "--output", str(out_html),
        "--json-out", str(out_json),
        "--export-nec", str(out_nec),
        "--export-s1p", str(out_s1p),
        "--summary-json",
    )
    elapsed = time.perf_counter() - t0
    assert res.returncode == 0, res.stderr
    assert elapsed < 5.0
    assert out_html.is_file() and out_json.is_file() and out_nec.is_file() and out_s1p.is_file()
    summary = json.loads(res.stdout)
    assert "summary" in summary and "outputs" in summary
    assert out_nec.read_text(encoding="utf-8").endswith("\nEN\n")
    assert "# MHZ S RI" in out_s1p.read_text(encoding="utf-8")


def test_cli_error_exit_codes(repo_root: Path, tmp_path: Path) -> None:
    assert _cli(repo_root, "--antenna", "invalid_type", "--no-dashboard").returncode == 2
    assert _cli(repo_root, "--config", str(tmp_path / "missing.json"), "--no-dashboard").returncode == 2

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{broken", encoding="utf-8")
    assert _cli(repo_root, "--config", str(bad_json), "--no-dashboard").returncode == 2

    assert _cli(repo_root, "--band", "30m", "--power", "500", "--mode", "CW", "--strict-regulatory", "--no-dashboard").returncode == 2

    bad_s1p = tmp_path / "bad.s1p"
    bad_s1p.write_text("not a touchstone file\n", encoding="utf-8")
    assert _cli(repo_root, "--s1p", str(bad_s1p), "--no-dashboard").returncode == 3


def test_cli_design_library_lifecycle(repo_root: Path, tmp_path: Path) -> None:
    d_dir = str(tmp_path / "designs")
    listed = _cli(repo_root, "--list-designs", "--designs-dir", d_dir)
    assert listed.returncode == 0
    assert len(json.loads(listed.stdout)["designs"]) == 74

    # Duplicate predefined design with overrides.
    dup = _cli(
        repo_root,
        "--duplicate-design", "dipole-40m-ref",
        "--save-design", "40m-field-dipole",
        "--design-name", "40m Field Dipole",
        "--height-m", "12",
        "--power", "25",
        "--designs-dir", d_dir,
        "--no-dashboard",
        "--summary-json",
    )
    assert dup.returncode == 0, dup.stderr
    assert json.loads(dup.stdout)["active_design_id"] == "40m-field-dipole"
    assert (tmp_path / "designs" / "40m-field-dipole.json").is_file()

    # Load by --design ID.
    loaded = _cli(repo_root, "--design", "40m-field-dipole", "--designs-dir", d_dir, "--no-dashboard", "--summary-json")
    assert loaded.returncode == 0, loaded.stderr
    assert json.loads(loaded.stdout)["active_design_id"] == "40m-field-dipole"

    # Export custom bundle and re-import into a second directory.
    bundle_path = tmp_path / "shared.json"
    exp = _cli(repo_root, "--export-designs", str(bundle_path), "--designs-dir", d_dir, "--summary-json")
    assert exp.returncode == 0 and json.loads(exp.stdout)["exported"] == 1

    d_dir2 = str(tmp_path / "designs_peer")
    imp = _cli(repo_root, "--import-design", str(bundle_path), "--designs-dir", d_dir2, "--summary-json")
    assert imp.returncode == 0 and json.loads(imp.stdout)["imported"] == ["40m-field-dipole"]

    # Delete custom design succeeds; deleting predefined exits 2.
    assert _cli(repo_root, "--delete-design", "40m-field-dipole", "--designs-dir", d_dir).returncode == 0
    assert not (tmp_path / "designs" / "40m-field-dipole.json").exists()
    assert _cli(repo_root, "--delete-design", "dipole-40m-ref", "--designs-dir", d_dir).returncode == 2


def test_live_server_endpoints(tmp_path: Path) -> None:
    d_dir = tmp_path / "designs"
    state = DashboardState({"antenna_type": "dipole", "band": "40m", "grid_step_deg": 10}, designs_dir=d_dir, bundle_library=False)
    server = BoundedThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
    assert server.daemon_threads is True
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    tok_hdr = {"X-Antenna-Token": state.api_token}
    json_hdr = {"Content-Type": "application/json", "X-Antenna-Token": state.api_token}
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=5) as resp:
            assert resp.status == 200
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert resp.headers.get("X-Frame-Options") == "DENY"
            assert resp.headers.get("Referrer-Policy") == "no-referrer"
            assert json.loads(resp.read().decode("utf-8"))["status"] == "ok"
        # Unauthenticated GET / and /dashboard.html return 401 unlock page without designs, tokens, or cookies.
        for gated in ("/", "/dashboard.html"):
            with pytest.raises(urllib.error.HTTPError) as exc_401:
                urllib.request.urlopen(f"{base}{gated}", timeout=5)
            assert exc_401.value.code == 401
            unlock_html = exc_401.value.read().decode("utf-8")
            assert "Unlock Antenna Designer" in unlock_html
            assert state.api_token not in unlock_html
            assert state.sse_token not in unlock_html
            assert "dipole-40m-ref" not in unlock_html
            assert exc_401.value.headers.get("Set-Cookie") is None

        # Wrong bootstrap token is rejected with 403.
        bad_auth = urllib.request.Request(
            f"{base}/auth",
            data=urllib.parse.urlencode({"token": "wrong-token"}).encode("ascii"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_bad_auth:
            urllib.request.urlopen(bad_auth, timeout=5)
        assert exc_bad_auth.value.code == 403

        # Exchange bootstrap token via POST /auth -> 303 -> GET / with HttpOnly SameSite=Strict session cookie.
        first_token = state.bootstrap_token
        assert first_token is not None
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        auth_req = urllib.request.Request(
            f"{base}/auth",
            data=urllib.parse.urlencode({"token": first_token}).encode("ascii"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with opener.open(auth_req, timeout=5) as resp:
            assert resp.status == 200
            body = resp.read().decode("utf-8")
            assert "<!DOCTYPE html>" in body
            csp = resp.headers.get("Content-Security-Policy", "")
            m_nonce = re.search(r"script-src 'nonce-([A-Za-z0-9_-]+)'", csp)
            assert m_nonce is not None and "frame-ancestors 'none'" in csp
            assert body.count(f'<script nonce="{m_nonce.group(1)}">') == 4
            assert f'<meta name="antenna-token" content="{state.api_token}">' in body
            set_cookie = resp.headers.get("Set-Cookie", "")
            assert "antenna_sse=" in set_cookie and "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie
        assert any(c.name == "antenna_session" for c in jar)

        # Bootstrap token is single-use: replaying it is rejected with 403.
        assert state.bootstrap_token is None
        replay_req = urllib.request.Request(
            f"{base}/auth",
            data=urllib.parse.urlencode({"token": first_token}).encode("ascii"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_replay:
            urllib.request.urlopen(replay_req, timeout=5)
        assert exc_replay.value.code == 403

        # Unauthenticated /api/* and /events are rejected with 403.
        with pytest.raises(urllib.error.HTTPError) as exc_no_tok:
            urllib.request.urlopen(f"{base}/api/catalog", timeout=5)
        assert exc_no_tok.value.code == 403
        with pytest.raises(urllib.error.HTTPError) as exc_sse:
            urllib.request.urlopen(f"{base}/events", timeout=5)
        assert exc_sse.value.code == 403

        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/catalog", headers=tok_hdr), timeout=5) as resp:
            assert "antennas" in json.loads(resp.read().decode("utf-8"))

        req = urllib.request.Request(
            f"{base}/api/simulate",
            data=json.dumps({"antenna_type": "vertical", "band": "20m", "grid_step_deg": 10}).encode("utf-8"),
            headers=json_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            updated = json.loads(resp.read().decode("utf-8"))
            assert updated["primary"]["config"]["antenna_type"] == "vertical"

        with pytest.raises(urllib.error.HTTPError) as exc_404:
            urllib.request.urlopen(f"{base}/does-not-exist", timeout=5)
        assert exc_404.value.code == 404

        req_bad = urllib.request.Request(
            f"{base}/api/simulate",
            data=b'{"antenna_type":"unknown"}',
            headers=json_hdr,
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_400:
            urllib.request.urlopen(req_bad, timeout=5)
        assert exc_400.value.code == 400

        # Design CRUD API tests.
        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/designs", headers=tok_hdr), timeout=5) as resp:
            assert len(json.loads(resp.read().decode("utf-8"))["designs"]) == 74

        # Height-sweep endpoint returns 9 snapshots for dipole.
        req_hs = urllib.request.Request(
            f"{base}/api/height-sweep",
            data=json.dumps({"design_id": "dipole-40m-ref"}).encode("utf-8"),
            headers=json_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_hs, timeout=5) as resp:
            hs_data = json.loads(resp.read().decode("utf-8"))
            assert len(hs_data["height_sweep"]["snapshots"]) == 9

        # Overriding config alongside design_id clears active_design_id (ad-hoc).
        req_ovr = urllib.request.Request(
            f"{base}/api/simulate",
            data=json.dumps({"design_id": "dipole-40m-ref", "power_watts": 500, "grid_step_deg": 10}).encode("utf-8"),
            headers=json_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_ovr, timeout=5) as resp:
            assert json.loads(resp.read().decode("utf-8"))["active_design_id"] is None

        new_design = {
            "schema_version": "1.0.0",
            "kind": "antenna-design",
            "id": "api-test-yagi",
            "name": "API Test Yagi",
            "description": "Created via server CRUD test.",
            "tags": ["20m", "dx"],
            "created_utc": "2000-01-01T00:00:00Z",
            "config": {"antenna_type": "yagi", "band": "20m", "yagi_elements": 4, "grid_step_deg": 10, "sweep_points": 21},
        }
        req_create = urllib.request.Request(
            f"{base}/api/designs?simulate=1",
            data=json.dumps(new_design).encode("utf-8"),
            headers=json_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_create, timeout=5) as resp:
            assert resp.status == 201
            created = json.loads(resp.read().decode("utf-8"))
            assert created["design"]["id"] == "api-test-yagi"
            assert created["design"]["created_utc"] != "2000-01-01T00:00:00Z"
            assert created["payload"]["active_design_id"] == "api-test-yagi"
        assert (d_dir / "api-test-yagi.json").is_file()

        # Duplicate POST returns 409.
        with pytest.raises(urllib.error.HTTPError) as exc_409:
            urllib.request.urlopen(req_create, timeout=5)
        assert exc_409.value.code == 409

        # PUT updates custom design.
        new_design["name"] = "API Test Yagi Updated"
        req_put = urllib.request.Request(
            f"{base}/api/designs/api-test-yagi?simulate=0",
            data=json.dumps(new_design).encode("utf-8"),
            headers=json_hdr,
            method="PUT",
        )
        with urllib.request.urlopen(req_put, timeout=5) as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8"))["design"]["name"] == "API Test Yagi Updated"

        # PUT and DELETE on predefined return 403.
        req_put_pre = urllib.request.Request(
            f"{base}/api/designs/dipole-40m-ref",
            data=json.dumps({**new_design, "id": "dipole-40m-ref"}).encode("utf-8"),
            headers=json_hdr,
            method="PUT",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_403_put:
            urllib.request.urlopen(req_put_pre, timeout=5)
        assert exc_403_put.value.code == 403

        req_del_pre = urllib.request.Request(f"{base}/api/designs/dipole-40m-ref", headers=tok_hdr, method="DELETE")
        with pytest.raises(urllib.error.HTTPError) as exc_403_del:
            urllib.request.urlopen(req_del_pre, timeout=5)
        assert exc_403_del.value.code == 403

        # Export endpoint returns single design JSON.
        req_exp = urllib.request.Request(f"{base}/api/designs/export?id=api-test-yagi", headers=tok_hdr)
        with urllib.request.urlopen(req_exp, timeout=5) as resp:
            exported = json.loads(resp.read().decode("utf-8"))
            assert exported["id"] == "api-test-yagi"

        # Import endpoint renames collision cleanly.
        req_imp = urllib.request.Request(
            f"{base}/api/designs/import?conflict=rename",
            data=json.dumps(exported).encode("utf-8"),
            headers=json_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_imp, timeout=5) as resp:
            imp_res = json.loads(resp.read().decode("utf-8"))
            assert imp_res["count"] == 1 and imp_res["imported"][0] != "api-test-yagi"

        # DELETE removes custom file and falls back cleanly.
        req_del = urllib.request.Request(f"{base}/api/designs/api-test-yagi", headers=tok_hdr, method="DELETE")
        with urllib.request.urlopen(req_del, timeout=5) as resp:
            assert resp.status == 200
        assert not (d_dir / "api-test-yagi.json").exists()
    finally:
        server.shutdown()
        server.server_close()


def test_server_security_hardening_and_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from scripts.antenna_catalog import ValidationError

    # Non-loopback bind addresses are rejected.
    assert validate_loopback_host("127.0.0.1") == "127.0.0.1"
    assert validate_loopback_host("localhost") == "localhost"
    assert validate_loopback_host("[::1]") == "::1"
    for bad_host in ("0.0.0.0", "::", "192.168.1.10", "example.com", ""):
        with pytest.raises(ValidationError):
            validate_loopback_host(bad_host)
    assert serve_main(["--host", "0.0.0.0", "--port", "0"]) == 2

    d_dir = tmp_path / "designs"
    monkeypatch.setenv("ANTENNA_DESIGNER_DESIGNS_DIR", str(d_dir))
    state = DashboardState({"antenna_type": "dipole", "band": "40m", "grid_step_deg": 10}, bundle_library=True, max_subscribers=1)
    server = BoundedThreadingHTTPServer(("127.0.0.1", 0), make_handler(state), max_connections=8)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # Host header validation (DNS rebinding protection).
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.putrequest("GET", "/health", skip_host=True)
        conn.putheader("Host", f"attacker.example:{port}")
        conn.endheaders()
        assert conn.getresponse().status == 403
        conn.close()

        # Duplicate Host header rejected.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.putrequest("GET", "/health", skip_host=True)
        conn.putheader("Host", f"127.0.0.1:{port}")
        conn.putheader("Host", f"attacker.example:{port}")
        conn.endheaders()
        assert conn.getresponse().status == 403
        conn.close()

        # Content-Type must be application/json (415) and Origin/Sec-Fetch-Site checked (403).
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "POST",
            "/api/simulate",
            body=b'{"antenna_type":"dipole"}',
            headers={"Content-Type": "text/plain", "X-Antenna-Token": state.api_token},
        )
        assert conn.getresponse().status == 415
        conn.request(
            "POST",
            "/api/simulate",
            body=b'{"antenna_type":"dipole"}',
            headers={
                "Content-Type": "application/json",
                "X-Antenna-Token": state.api_token,
                "Origin": "http://evil.example",
            },
        )
        assert conn.getresponse().status == 403
        conn.request(
            "POST",
            "/api/simulate",
            body=b'{"antenna_type":"dipole"}',
            headers={
                "Content-Type": "application/json",
                "X-Antenna-Token": state.api_token,
                "Sec-Fetch-Site": "cross-site",
            },
        )
        assert conn.getresponse().status == 403

        # Empty body -> 400; NaN / huge int / deep nesting -> 400.
        hdr = {"Content-Type": "application/json", "X-Antenna-Token": state.api_token}
        for payload in (b"", b'{"power_watts": NaN}', b'{"x": ' + b"9" * 5000 + b"}", b"[" * 1500 + b"]" * 1500):
            conn.request("POST", "/api/simulate", body=payload, headers=hdr)
            assert conn.getresponse().status == 400
        conn.close()

        # SSE cookie works on /events, second subscriber gets 503 (max_subscribers=1), and logs redact queries/IP/IDs/malformed lines.
        with caplog.at_level(logging.INFO, logger="antenna_designer.server"):
            c_sse = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c_sse.request("GET", "/events?secret_param=should_not_log", headers={"Cookie": f"antenna_sse={state.sse_token}"})
            r_sse = c_sse.getresponse()
            assert r_sse.status == 200
            assert r_sse.readline() == b": connected\n"
            c_sse2 = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c_sse2.request("GET", "/events", headers={"X-Antenna-Token": state.api_token})
            assert c_sse2.getresponse().status == 503
            c_sse2.close()
            c_sse.close()

            # Route template redacts design IDs; malformed request line does not leak query tokens via log_error.
            c_id = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c_id.request("DELETE", "/api/designs/private-slug-xyz", headers={"X-Antenna-Token": state.api_token})
            assert c_id.getresponse().status == 404
            c_id.close()
            with socket.create_connection(("127.0.0.1", port), timeout=5) as raw_sock:
                raw_sock.sendall(b"BADREQ /leak?tok=malformed_secret\r\n\r\n")
                raw_sock.recv(256)
        assert "should_not_log" not in caplog.text
        assert "127.0.0.1" not in caplog.text
        assert "private-slug-xyz" not in caplog.text
        assert "malformed_secret" not in caplog.text
        assert "/api/designs/<id>" in caplog.text

        # Delete evicts exact + override-derived _sim_cache entries, resets override-derived primary, and clears matching comparison.
        custom = {
            "schema_version": "1.0.0",
            "kind": "antenna-design",
            "id": "ephemeral-40m",
            "name": "Ephemeral 40m",
            "config": {"station_label": "SYNTH-EPHEM-99", "antenna_type": "dipole", "band": "40m", "height_m": 13.7, "grid_step_deg": 10},
        }
        state.save_design(custom, overwrite=False, simulate=True)
        assert any("SYNTH-EPHEM-99" in k for k in state._sim_cache)
        # Override-derived simulation clears active_design_id but still tags source_design_id for eviction.
        ovr_payload = state.update({"design_id": "ephemeral-40m", "power_watts": 333, "compare_design_id": "ephemeral-40m"})
        assert state.active_design_id is None
        assert ovr_payload["source_design_id"] == "ephemeral-40m"
        assert state.comparison_design_id == "ephemeral-40m" and state.comparison is not None
        state.delete_design("ephemeral-40m")
        assert not any("SYNTH-EPHEM-99" in k for k in state._sim_cache)
        assert state.primary["config"]["station_label"] != "SYNTH-EPHEM-99"
        assert state.comparison is None and state.comparison_design_id is None

        # Non-simulating overwrite (update_design / import_bundle overwrite) refreshes active primary and evicts old cache.
        state.save_design(custom, overwrite=False, simulate=True)
        updated_custom = {
            **custom,
            "config": {**custom["config"], "station_label": "SYNTH-UPDATED-77"},
        }
        state.update_design("ephemeral-40m", updated_custom, simulate=False)
        assert not any("SYNTH-EPHEM-99" in k for k in state._sim_cache)
        assert state.primary["config"]["station_label"] == "SYNTH-UPDATED-77"

        # Stale in-flight update() racing with a delete does not re-insert the deleted design.
        from scripts import serve_dashboard as sd_mod

        real_sim = sd_mod.simulate_antenna
        deleted_during_sim = {"done": False}

        def racing_sim(cfg, cat, **kw):  # type: ignore[no-untyped-def]
            res = real_sim(cfg, cat, **kw)
            if cfg.station_label == "SYNTH-UPDATED-77" and not deleted_during_sim["done"]:
                deleted_during_sim["done"] = True
                state.delete_design("ephemeral-40m")
            return res

        monkeypatch.setattr(sd_mod, "simulate_antenna", racing_sim)
        state.update({"design_id": "ephemeral-40m", "power_watts": 777})
        monkeypatch.setattr(sd_mod, "simulate_antenna", real_sim)
        assert state.primary["config"]["station_label"] != "SYNTH-UPDATED-77"
        assert not any("SYNTH-UPDATED-77" in k for k in state._sim_cache)

        # Invalidation runs before rescanning: an unrelated broken file cannot preserve deleted/overwritten state.
        from scripts.antenna_catalog import DataFormatError

        state.save_design(custom, overwrite=False, simulate=True)
        _ = state.html
        d_dir.mkdir(parents=True, exist_ok=True)
        broken_file = d_dir / "broken.json"
        broken_file.write_text("{invalid", encoding="utf-8")
        with pytest.raises(DataFormatError):
            state.delete_design("ephemeral-40m")
        assert state._designs_cache is None
        assert not any("SYNTH-EPHEM-99" in k for k in state._sim_cache)
        assert state.primary == {} and state.payload == {} and state._html_bytes is None
        assert "SYNTH-EPHEM-99" not in state._payload_script_json
        assert state._views_invalidated is True

        # Broken custom JSON returns generic 500 without leaking filesystem path (on both HTTP and WARNING logs).
        from scripts.antenna_catalog import AssetError
        from scripts.dashboard_builder import _read_asset

        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="antenna_designer.server"):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/api/designs", headers={"X-Antenna-Token": state.api_token})
            resp = conn.getresponse()
            err_text = resp.read().decode("utf-8")
            assert resp.status == 500
            assert str(tmp_path) not in err_text
            conn.request("GET", "/", headers={"Cookie": f"antenna_session={state.session_token}"})
            resp_root = conn.getresponse()
            root_err = resp_root.read().decode("utf-8")
            assert resp_root.status == 500
            assert "SYNTH-EPHEM-99" not in root_err and str(tmp_path) not in root_err
            conn.close()
        assert "DataFormatError" in caplog.text
        assert "broken.json" not in caplog.text and str(tmp_path) not in caplog.text
        with pytest.raises(AssetError) as exc_asset:
            _read_asset(tmp_path / "missing-asset.html")
        assert "missing-asset.html" in str(exc_asset.value) and str(tmp_path) not in str(exc_asset.value)
        broken_file.unlink()
        # Removing the broken file lets GET / recover cleanly without the deleted design.
        recovered = state.get_html_bytes().decode("utf-8")
        assert "SYNTH-EPHEM-99" not in recovered and state._views_invalidated is False

        # Overwriting update_design also invalidates prior state if the post-write rescan fails.
        state.save_design(custom, overwrite=False, simulate=True)
        broken_file.write_text("{invalid", encoding="utf-8")
        with pytest.raises(DataFormatError):
            state.update_design("ephemeral-40m", updated_custom, simulate=False)
        assert state._designs_cache is None and state.primary == {} and state._views_invalidated is True
        assert not any("SYNTH-EPHEM-99" in k for k in state._sim_cache)
        broken_file.unlink()
        state.delete_design("ephemeral-40m")

        # Failed fallback update() after delete_design does not retain the removed payload.
        state.save_design(custom, overwrite=False, simulate=True)
        with state._lock:
            state._sim_cache.clear()

        def failing_sim(*_a, **_kw):  # type: ignore[no-untyped-def]
            raise DataFormatError("boom")

        monkeypatch.setattr(sd_mod, "simulate_antenna", failing_sim)
        with pytest.raises(DataFormatError):
            state.delete_design("ephemeral-40m")
        monkeypatch.setattr(sd_mod, "simulate_antenna", real_sim)
        assert state.primary == {} and state.payload == {} and state._views_invalidated is True

        # Concurrent POST for the same ID succeeds once (201) and conflicts once (409).
        race_payload = json.dumps(
            {
                "schema_version": "1.0.0",
                "kind": "antenna-design",
                "id": "race-40m",
                "name": "Race 40m",
                "config": {"antenna_type": "dipole", "band": "40m", "grid_step_deg": 10},
            }
        ).encode("utf-8")
        barrier = threading.Barrier(2)
        statuses: list[int] = []
        s_lock = threading.Lock()

        def post_once() -> None:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            barrier.wait()
            c.request(
                "POST",
                "/api/designs?simulate=0",
                body=race_payload,
                headers={"Content-Type": "application/json", "X-Antenna-Token": state.api_token},
            )
            code = c.getresponse().status
            c.close()
            with s_lock:
                statuses.append(code)

        t1 = threading.Thread(target=post_once)
        t2 = threading.Thread(target=post_once)
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        assert sorted(statuses) == [201, 409]

        # Evicted slow SSE subscriber is signaled closed.
        sub = state.subscribe()
        if sub is None:
            # Wait briefly for prior SSE handler thread teardown, then retry once.
            state._subscribers.clear()
            sub = state.subscribe()
        assert sub is not None
        for i in range(10):
            with state._lock:
                state._broadcast_raw("ping", str(i))
        assert sub.closed.is_set()
    finally:
        server.shutdown()
        server.server_close()


def test_server_bootstrap_token_delivery_and_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import os
    from scripts import serve_dashboard as sd_mod

    # Non-TTY stdout without --token-file refuses to start and prints no token.
    monkeypatch.setattr(sd_mod.sys.stdout, "isatty", lambda: False, raising=False)
    rc = serve_main(["--host", "127.0.0.1", "--port", "0", "--designs-dir", str(tmp_path / "d1")])
    assert rc == 2
    out = capsys.readouterr()
    assert "bootstrap token" in out.err.lower()
    assert out.out == ""

    # --token-file writes an owner-only 0600 file, omits token from stdout, and cleans up on shutdown.
    tok_path = tmp_path / "boot.tok"
    observed: dict[str, object] = {}

    def stop_immediately(self) -> None:  # type: ignore[no-untyped-def]
        observed["mode"] = os.stat(tok_path).st_mode & 0o777
        observed["token"] = tok_path.read_text(encoding="utf-8").strip()

    monkeypatch.setattr(BoundedThreadingHTTPServer, "serve_forever", stop_immediately)
    rc_ok = serve_main(
        ["--host", "127.0.0.1", "--port", "0", "--designs-dir", str(tmp_path / "d2"), "--token-file", str(tok_path)]
    )
    assert rc_ok == 0
    out2 = capsys.readouterr().out
    assert observed["mode"] == 0o600
    assert isinstance(observed["token"], str) and len(observed["token"]) >= 32
    assert observed["token"] not in out2
    assert not tok_path.exists()

    # Expired bootstrap token is rejected and cleared.
    st = DashboardState({"antenna_type": "dipole", "band": "40m", "grid_step_deg": 10}, designs_dir=tmp_path / "d3")
    tok = st.bootstrap_token
    assert tok is not None
    st._bootstrap_expires_at = sd_mod.time.monotonic() - 1.0
    assert st.consume_bootstrap_token(tok) is False
    assert st.bootstrap_token is None


def test_cli_config_ignores_untrusted_embedded_design_id(repo_root: Path, tmp_path: Path) -> None:
    crafted = tmp_path / "crafted.json"
    crafted.write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "kind": "antenna-design",
                "id": "constructor\n[ERROR] SPOOFED",
                "name": "Crafted",
                "config": {"antenna_type": "dipole", "band": "40m", "grid_step_deg": 10},
            }
        ),
        encoding="utf-8",
    )
    res = _cli(repo_root, "--config", str(crafted), "--no-dashboard", "--summary-json")
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout)["active_design_id"] is None
    assert "SPOOFED" not in res.stdout


def test_cli_linked_wire_dual_yagi_and_bundle_scope(repo_root: Path, tmp_path: Path) -> None:
    out_nec = tmp_path / "dual.nec"
    res_y = _cli(
        repo_root,
        "--design", "yagi-20m-dual-driven-ref",
        "--export-nec", str(out_nec),
        "--no-dashboard",
        "--summary-json",
    )
    assert res_y.returncode == 0, res_y.stderr
    assert json.loads(res_y.stdout)["summary"]["driven_count"] == 2
    assert sum(1 for ln in out_nec.read_text(encoding="utf-8").splitlines() if ln.startswith("EX ")) == 2

    out_json = tmp_path / "lw.json"
    res_lw = _cli(
        repo_root,
        "--design", "linked-wire-40m-ref",
        "--band", "20m",
        "--freq", "14.175",
        "--linked-active-m", "10.0",
        "--json-out", str(out_json),
        "--no-dashboard",
    )
    assert res_lw.returncode == 0, res_lw.stderr
    lw_data = json.loads(out_json.read_text(encoding="utf-8"))
    assert lw_data["geometry"]["linked_summary"]["total_length_m"] == pytest.approx(20.2, abs=0.01)
    assert lw_data["geometry"]["linked_summary"]["active_length_m"] == pytest.approx(10.0, abs=0.01)

    out_html = tmp_path / "band_only.html"
    res_b = _cli(
        repo_root,
        "--design", "dipole-40m-ref",
        "--bundle-library",
        "--bundle-scope", "band",
        "--output", str(out_html),
    )
    assert res_b.returncode == 0, res_b.stderr
    assert out_html.is_file()
