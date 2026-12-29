"""Unit and integration tests for SpiceLoop."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from spiceloop.agent.loop import run_heal_loop
from spiceloop.agent.providers import VENDOR_REGISTRY
from spiceloop.eda.cli_client import EdaCliClient
from spiceloop.eda.detector import detect_eda
from spiceloop.eda.eprj3_parser import format_eng_value, parse_eng_value, parse_eprj3_project
from spiceloop.eda.mutator import MutationError, apply_patches_to_eprj3
from spiceloop.mcp_server import handle_request
from spiceloop.models import PatchAction
from spiceloop.report.html_report import render_html_report
from spiceloop.spice.evaluator import snap_to_series
from spiceloop.spice.ngspice_runner import find_ngspice
from spiceloop.spice.static_guard import run_static_guard

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"


def test_eng_value_parsing_and_formatting():
    assert parse_eng_value("10k") == pytest.approx(10_000.0)
    assert parse_eng_value("4k7") == pytest.approx(4_700.0)
    assert parse_eng_value("100R") == pytest.approx(100.0)
    assert parse_eng_value("100nF") == pytest.approx(100e-9)
    assert parse_eng_value("0.1uF") == pytest.approx(100e-9)
    assert parse_eng_value("1M") == pytest.approx(1_000_000.0)
    assert parse_eng_value("TBD") is None
    assert parse_eng_value("") is None
    assert format_eng_value(1600.0) == "1.6k"
    assert snap_to_series(1591.5, "E24") == pytest.approx(1600.0)
    assert snap_to_series(105.0, "E12") == pytest.approx(100.0)


def test_vendor_registry_has_12_vendors():
    assert len(VENDOR_REGISTRY) >= 12
    for key in ("deepseek", "qwen", "zhipu", "moonshot", "openai", "anthropic", "gemini", "ollama"):
        assert key in VENDOR_REGISTRY


def test_mcp_protocol_tools_list_and_doctor():
    init = handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init and init["result"]["serverInfo"]["name"] == "eprj3-spiceloop"
    listed = handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    names = [t["name"] for t in listed["result"]["tools"]]
    assert "spiceloop_doctor" in names
    assert "spiceloop_analyze" in names
    assert "spiceloop_heal" in names


def test_all_example_esch2_pass_lceda_format_validate():
    eda = detect_eda(probe_bridge=False)
    assert eda.ok, "lceda-pro must be installed for format validation"
    client = EdaCliClient(eda.executable)
    esch_files = sorted(EXAMPLES.rglob("*.esch2"))
    assert len(esch_files) == 6
    for ef in esch_files:
        res = client.validate_format(ef)
        assert res.ok, f"format validate failed on {ef}: {res.problems}"


def test_mutator_rollback_on_corrupted_edit(tmp_path: Path):
    work = tmp_path / "case1"
    shutil.copytree(EXAMPLES / "case1_voltage_divider_overload", work)
    esch = next(work.rglob("*.esch2"))
    orig_text = esch.read_text(encoding="utf-8")

    # Mutating a nonexistent designator must raise and leave file untouched
    with pytest.raises(MutationError):
        apply_patches_to_eprj3(
            work,
            [PatchAction(designator="R999", old_value="1k", new_value="2k")],
            validate=True,
        )
    assert esch.read_text(encoding="utf-8") == orig_text


def test_static_guard_catches_case4_and_extra_rules():
    graph = parse_eprj3_project(EXAMPLES / "case4_missing_gnd_exception")
    findings = run_static_guard(graph)
    rule_ids = {f.rule_id for f in findings}
    assert "MISSING_GND" in rule_ids
    assert "INVALID_VALUE" in rule_ids


def test_ngspice_binary_present():
    assert find_ngspice() is not None, "Run `spiceloop setup-ngspice` first"


def test_case3_ao3400_ngspice_log_clean():
    """Ensure AO3400 Level-1 MOSFET model uses valid Cgso/Cgdo params with zero ngspice param warnings."""
    import subprocess
    import tempfile
    from spiceloop.agent.loop import load_spec
    from spiceloop.spice.netlist_builder import build_op_deck, build_tran_deck

    exe = find_ngspice()
    assert exe is not None
    graph = parse_eprj3_project(EXAMPLES / "case3_led_mosfet_driver")
    spec = load_spec(EXAMPLES / "case3_led_mosfet_driver" / "spec.yaml")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_p = Path(tmp)
        op_deck, _ = build_op_deck(graph, spec)
        tran_deck, _ = build_tran_deck(graph, spec, (tmp_p / "tran.dat").as_posix())
        for tag, deck in (("op", op_deck), ("tran", tran_deck)):
            cir = tmp_p / f"{tag}.cir"
            log = tmp_p / f"{tag}.log"
            cir.write_text(deck, encoding="utf-8")
            proc = subprocess.run([str(exe), "-b", "-o", str(log), str(cir)], capture_output=True, text=True, timeout=20)
            assert proc.returncode == 0, f"{tag} failed: {proc.stderr}"
            log_text = log.read_text(encoding="utf-8", errors="replace").lower()
            assert "read-only instance parameter" not in log_text, f"Invalid MOSFET param in {tag}: {log_text}"
            assert "unrecognized parameter" not in log_text, f"Unrecognized param in {tag}: {log_text}"


def test_missing_ngspice_errors_clearly_without_fake_pass(monkeypatch, tmp_path: Path):
    """When ngspice is missing, SpiceLoop must return SIM_ERROR rather than a fake PASS."""
    import spiceloop.spice.ngspice_runner as nr

    monkeypatch.setattr(nr, "find_ngspice", lambda *args, **kwargs: None)
    src = EXAMPLES / "case1_voltage_divider_overload"
    rep = run_heal_loop(
        project_path=src,
        spec_path=src / "spec.yaml",
        out_dir=tmp_path / "case1_no_ngspice",
    )
    assert rep.status == "SIM_ERROR"
    assert rep.baseline is not None and rep.baseline.ok is False
    assert any("ngspice" in n.lower() for n in rep.notes)


@pytest.mark.parametrize(
    "case_name",
    [
        "case1_voltage_divider_overload",
        "case2_rc_lowpass_filter",
        "case3_led_mosfet_driver",
        "case5_opamp_noninverting_gain",
        "case6_ne555_oscillator_timing",
    ],
)
def test_closed_loop_heal_end_to_end(tmp_path: Path, case_name: str):
    src = EXAMPLES / case_name
    out_dir = tmp_path / case_name
    report_path = tmp_path / f"{case_name}.html"
    rep = run_heal_loop(
        project_path=src,
        spec_path=src / "spec.yaml",
        provider="physics-guided",
        max_iters=5,
        out_dir=out_dir,
        validate_format=True,
        allow_fallback=False,
    )
    assert rep.engine == "ngspice"
    assert rep.baseline is not None and not rep.baseline.all_passed, f"{case_name} baseline should fail"
    assert rep.status == "PASS", f"{case_name} failed to heal: {rep.final.metrics if rep.final else rep.notes}"
    assert rep.format_validate_ok is True
    assert len(rep.applied_patches) >= 1
    rendered = render_html_report(rep, report_path)
    assert rendered.exists()
    html_text = rendered.read_text(encoding="utf-8")
    assert "ngspice" in html_text
    assert "format validate: PASS" in html_text


def test_web_dashboard_api():
    import threading
    import httpx
    from spiceloop.web.server import create_server

    server = create_server(host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(timeout=15.0) as client:
            r_home = client.get(base + "/")
            assert r_home.status_code == 200
            assert "SpiceLoop" in r_home.text

            r_doc = client.get(base + "/api/doctor")
            assert r_doc.status_code == 200
            assert r_doc.json()["ngspice"]["found"] is True

            r_cases = client.get(base + "/api/cases")
            assert r_cases.status_code == 200
            ids = [c["id"] for c in r_cases.json()["cases"]]
            assert "case1_voltage_divider_overload" in ids
            assert "case5_opamp_noninverting_gain" in ids
            assert "case6_ne555_oscillator_timing" in ids
            assert len(r_cases.json()["providers"]) >= 13
    finally:
        server.shutdown()
        server.server_close()


def test_case4_exception_handled_cleanly(tmp_path: Path):
    src = EXAMPLES / "case4_missing_gnd_exception"
    rep = run_heal_loop(
        project_path=src,
        spec_path=src / "spec.yaml",
        provider="physics-guided",
        out_dir=tmp_path / "case4",
    )
    assert rep.status == "STATIC_ERROR"
    rules = {f.rule_id for f in rep.static_findings}
    assert "MISSING_GND" in rules
    assert "INVALID_VALUE" in rules
    json.loads(rep.model_dump_json())
