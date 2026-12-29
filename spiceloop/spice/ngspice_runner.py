"""Ngspice batch simulation runner and output parser (OP, AC, TRAN, Monte Carlo)."""

from __future__ import annotations

import math
import os
import random
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np

from spiceloop.eda.eprj3_parser import parse_eng_value
from spiceloop.models import (
    CircuitGraph,
    DesignSpec,
    MonteCarloSummary,
    SimResult,
    SimWaveform,
)
from spiceloop.spice.mna_fallback import run_mna_fallback
from spiceloop.spice.netlist_builder import (
    build_ac_deck,
    build_op_deck,
    build_tran_deck,
    sanitize_node,
)


def find_ngspice(repo_root: Optional[Path] = None) -> Optional[Path]:
    """Locate ngspice_con.exe / ngspice binary from env, local .tools/ngspice, or PATH."""
    env_bin = os.environ.get("NGSPICE_BIN")
    if env_bin and Path(env_bin).exists():
        return Path(env_bin)

    if repo_root is None:
        repo_root = Path(__file__).resolve().parent.parent.parent
    tools_dir = repo_root / ".tools" / "ngspice"
    if tools_dir.exists():
        for name in ("ngspice_con.exe", "ngspice.exe", "ngspice"):
            hits = list(tools_dir.rglob(name))
            if hits:
                return hits[0]

    for name in ("ngspice_con", "ngspice"):
        hit = shutil.which(name)
        if hit:
            return Path(hit)
    return None


def get_ngspice_version(exe: Path) -> str:
    try:
        proc = subprocess.run(
            [str(exe), "-v"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        for line in out.splitlines():
            if "ngspice" in line.lower():
                return line.strip()[:120]
        return out.splitlines()[0][:120] if out else "unknown"
    except Exception as exc:
        return f"error: {exc}"


def _run_batch(exe: Path, deck_text: str, timeout: int = 30) -> tuple[int, str, str]:
    with tempfile.TemporaryDirectory(prefix="spiceloop_sim_") as tmp:
        deck = Path(tmp) / "deck.cir"
        log = Path(tmp) / "ngspice.log"
        deck.write_text(deck_text, encoding="utf-8")
        proc = subprocess.run(
            [str(exe), "-b", "-o", str(log), str(deck)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=tmp,
            timeout=timeout,
        )
        log_text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        return proc.returncode, log_text, (proc.stdout or "") + "\n" + (proc.stderr or "")


def _parse_op_log(log_text: str) -> tuple[dict[str, float], dict[str, float]]:
    voltages: dict[str, float] = {}
    currents: dict[str, float] = {}
    # Matches lines like: v_out = 3.310000e+00  or  v1#branch = -1.23e-02
    line_re = re.compile(r"^\s*([a-zA-Z0-9_#@.\[\]]+)\s*=\s*([+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)\s*$")
    for raw in log_text.splitlines():
        m = line_re.match(raw)
        if not m:
            continue
        name, val_s = m.groups()
        try:
            val = float(val_s)
        except ValueError:
            continue
        low = name.lower()
        if "#branch" in low:
            currents[name.upper()] = val
        elif low.startswith("@") or low.startswith("time"):
            continue
        else:
            voltages[name.upper()] = val
    return voltages, currents


def _parse_wrdata(path: Path) -> list[list[float]]:
    rows: list[list[float]] = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split()
        if not parts:
            continue
        try:
            rows.append([float(x) for x in parts])
        except ValueError:
            continue
    return rows


def _compute_passive_powers(
    graph: CircuitGraph,
    node_voltages: dict[str, float],
    overrides: Optional[dict[str, float]] = None,
) -> tuple[dict[str, float], dict[str, float]]:
    ov = {k.upper(): v for k, v in (overrides or {}).items()}
    powers: dict[str, float] = {}
    currents: dict[str, float] = {}
    for c in graph.components:
        if c.comp_type == "R" and len(c.pins) >= 2:
            rval = ov.get(c.designator.upper(), parse_eng_value(c.value))
            if not rval or rval <= 0:
                continue
            n1 = sanitize_node(c.pins[0].net)
            n2 = sanitize_node(c.pins[1].net)
            v1 = 0.0 if n1 == "0" else node_voltages.get(n1.upper(), 0.0)
            v2 = 0.0 if n2 == "0" else node_voltages.get(n2.upper(), 0.0)
            dv = v1 - v2
            i = dv / rval
            currents[c.designator.upper()] = abs(i)
            powers[c.designator.upper()] = abs(dv * i)
    return currents, powers


def _extract_oscillation_metrics(times: list[float], vals: list[float]) -> Optional[tuple[float, float]]:
    """Extract (freq_hz, duty_pct) from a switching waveform using midpoint crossings."""
    if len(times) < 10 or len(vals) < 10:
        return None
    # Skip initial startup transient (first 15% of simulation time)
    t_start = times[0] + 0.15 * (times[-1] - times[0])
    idx0 = next((i for i, t in enumerate(times) if t >= t_start), 0)
    tail = vals[idx0:]
    if len(tail) < 6:
        return None
    vmin, vmax = min(tail), max(tail)
    if vmax - vmin < 0.5:
        return None
    vmid = 0.5 * (vmin + vmax)
    rises: list[float] = []
    falls: list[float] = []
    for i in range(idx0, len(vals) - 1):
        v1, v2 = vals[i], vals[i + 1]
        if v1 < vmid <= v2:
            denom = v2 - v1
            frac = 0.0 if abs(denom) < 1e-12 else (vmid - v1) / denom
            rises.append(times[i] + frac * (times[i + 1] - times[i]))
        elif v1 >= vmid > v2:
            denom = v1 - v2
            frac = 0.0 if abs(denom) < 1e-12 else (v1 - vmid) / denom
            falls.append(times[i] + frac * (times[i + 1] - times[i]))
    if len(rises) < 2:
        return None
    periods = [rises[i + 1] - rises[i] for i in range(len(rises) - 1) if rises[i + 1] > rises[i]]
    if not periods:
        return None
    avg_period = sum(periods) / len(periods)
    freq_hz = 1.0 / avg_period
    # Estimate duty cycle from high segments
    highs: list[float] = []
    for r in rises[:-1]:
        f_next = next((f for f in falls if f > r), None)
        if f_next is not None:
            highs.append(f_next - r)
    duty_pct = 100.0 * (sum(highs) / len(highs)) / avg_period if highs else 50.0
    return float(freq_hz), float(max(0.0, min(100.0, duty_pct)))


def _extract_cutoff_hz(freqs: list[float], dbs: list[float]) -> Optional[float]:
    if len(freqs) < 2 or len(dbs) < 2:
        return None
    peak = max(dbs)
    target = peak - 3.0103
    for i in range(len(dbs) - 1):
        if dbs[i] >= target >= dbs[i + 1]:
            denom = dbs[i + 1] - dbs[i]
            frac = 0.0 if abs(denom) < 1e-12 else (target - dbs[i]) / denom
            return float(freqs[i] * (freqs[i + 1] / freqs[i]) ** frac)
        if dbs[i] <= target <= dbs[i + 1]:
            denom = dbs[i + 1] - dbs[i]
            frac = 0.0 if abs(denom) < 1e-12 else (target - dbs[i]) / denom
            return float(freqs[i] * (freqs[i + 1] / freqs[i]) ** frac)
    return None


def _run_ngspice_once(
    exe: Path,
    graph: CircuitGraph,
    spec: DesignSpec,
    value_overrides: Optional[dict[str, float]] = None,
    include_waveforms: bool = True,
) -> SimResult:
    result = SimResult(engine="ngspice", ok=True)
    ov = value_overrides or {}

    # 1. OP analysis
    if spec.analyses.op:
        op_deck, warns = build_op_deck(graph, spec, ov)
        result.warnings.extend(warns)
        result.raw_netlist = op_deck
        rc, log_text, std_out = _run_batch(exe, op_deck)
        if rc != 0 and "no such" not in log_text.lower() and not log_text.strip():
            result.ok = False
            result.error = f"ngspice OP failed (rc={rc}): {std_out[:400]}"
            return result
        volts, br_curr = _parse_op_log(log_text)
        log_low = log_text.lower()
        if "unrecognized parameter" in log_low or "read-only instance parameter" in log_low:
            result.ok = False
            result.error = f"ngspice model parameter error: {log_text.strip()[:500]}"
            return result
        if not volts and ("singular" in log_low or "error" in log_low):
            result.ok = False
            result.error = f"ngspice OP convergence/syntax error: {log_text[-500:]}"
            return result
        result.node_voltages = volts
        result.branch_currents.update(br_curr)
        r_curr, r_pwr = _compute_passive_powers(graph, volts, ov)
        result.branch_currents.update(r_curr)
        result.component_powers.update(r_pwr)

        # Estimate LED / diode branch currents from adjacent series resistors when present
        for c in graph.components:
            if c.comp_type in ("LED", "D") and len(c.pins) >= 2:
                an = sanitize_node(c.pins[0].net).upper()
                ca = sanitize_node(c.pins[1].net).upper()
                # Check if a single resistor shares cathode or anode node
                for r in graph.components:
                    if r.comp_type == "R" and len(r.pins) >= 2:
                        rn = {sanitize_node(p.net).upper() for p in r.pins}
                        if an in rn or ca in rn:
                            ri = result.branch_currents.get(r.designator.upper())
                            if ri is not None:
                                result.branch_currents[c.designator.upper()] = ri
                                break

    # 2. AC analysis
    if spec.analyses.ac:
        with tempfile.TemporaryDirectory(prefix="spiceloop_ac_") as tmp:
            data_file = Path(tmp) / "ac.dat"
            ac_deck, warns = build_ac_deck(graph, spec, data_file.as_posix(), ov)
            if not result.raw_netlist:
                result.raw_netlist = ac_deck
            for w in warns:
                if w not in result.warnings:
                    result.warnings.append(w)
            rc, log_text, std_out = _run_batch(exe, ac_deck)
            rows = _parse_wrdata(data_file)
            if not rows:
                result.ok = False
                result.error = f"ngspice AC produced no data (rc={rc}): {(log_text or std_out)[-400:]}"
                return result
            freqs = [r[0] for r in rows]
            dbs = [r[1] for r in rows]
            out_key = sanitize_node(spec.analyses.ac_output_node).upper()
            fc = _extract_cutoff_hz(freqs, dbs)
            if fc is not None:
                result.ac_cutoff_hz[out_key] = fc
            if include_waveforms:
                result.waveforms.append(
                    SimWaveform(
                        kind="ac_bode",
                        x_label="Frequency (Hz)",
                        y_label="Magnitude (dB)",
                        x_values=freqs,
                        series={out_key: dbs},
                    )
                )

    # 3. Transient analysis
    if spec.analyses.tran:
        with tempfile.TemporaryDirectory(prefix="spiceloop_tran_") as tmp:
            data_file = Path(tmp) / "tran.dat"
            tran_deck, warns = build_tran_deck(graph, spec, data_file.as_posix(), ov)
            if not result.raw_netlist:
                result.raw_netlist = tran_deck
            for w in warns:
                if w not in result.warnings:
                    result.warnings.append(w)
            rc, log_text, std_out = _run_batch(exe, tran_deck)
            rows = _parse_wrdata(data_file)
            if not rows:
                result.ok = False
                result.error = f"ngspice TRAN produced no data (rc={rc}): {(log_text or std_out)[-400:]}"
                return result
            # ngspice wrdata emits pairs (x, y1, x, y2, ...)
            times = [r[0] for r in rows]
            nodes = [
                sanitize_node(n).upper()
                for n in (spec.analyses.tran_probe_nodes or [spec.analyses.ac_output_node])
                if sanitize_node(n) != "0"
            ]
            series: dict[str, list[float]] = {}
            for idx_p, node in enumerate(nodes):
                col = 1 + idx_p * 2
                if col < len(rows[0]):
                    vals = [r[col] for r in rows]
                    series[f"V({node})"] = vals
                    # Steady-state summaries from last 50% of simulation window
                    half = vals[len(vals) // 2 :]
                    result.tran_summary[f"v_max({node})"] = float(max(vals))
                    result.tran_summary[f"v_min({node})"] = float(min(vals))
                    result.tran_summary[f"v_avg({node})"] = float(sum(half) / max(len(half), 1))
                    result.tran_summary[f"v_pp({node})"] = float(max(half) - min(half))
                    osc = _extract_oscillation_metrics(times, vals)
                    if osc is not None:
                        result.tran_summary[f"freq_hz({node})"] = osc[0]
                        result.tran_summary[f"duty_pct({node})"] = osc[1]
            # Last column is branch current through first resistor
            r_col = 1 + len(nodes) * 2
            first_r = next((c.designator.upper() for c in graph.components if c.comp_type == "R"), None)
            if first_r and r_col < len(rows[0]):
                i_vals = [abs(r[r_col]) for r in rows]
                series[f"I({first_r})_mA"] = [x * 1000.0 for x in i_vals]
                half_i = i_vals[len(i_vals) // 2 :]
                r_val = ov.get(first_r, parse_eng_value(graph.get_component(first_r).value or "") if graph.get_component(first_r) else None) or 1.0
                result.tran_summary[f"i_max({first_r})"] = float(max(i_vals))
                result.tran_summary[f"i_avg({first_r})"] = float(sum(half_i) / max(len(half_i), 1))
                result.tran_summary[f"p_max({first_r})"] = float((max(i_vals) ** 2) * r_val)
                # Alias for any LED connected in series
                for c in graph.components:
                    if c.comp_type == "LED":
                        result.tran_summary[f"i_max({c.designator.upper()})"] = float(max(i_vals))
                        result.tran_summary[f"i_avg({c.designator.upper()})"] = float(sum(half_i) / max(len(half_i), 1))

            if include_waveforms:
                result.waveforms.append(
                    SimWaveform(
                        kind="tran",
                        x_label="Time (ms)",
                        y_label="Voltage (V) / Current (mA)",
                        x_values=[t * 1000.0 for t in times],
                        series=series,
                    )
                )

    return result


def _extract_primary_metric_value(res: SimResult, metric: str) -> Optional[float]:
    m = metric.strip().lower()
    if m.startswith("v(") and m.endswith(")"):
        node = m[2:-1].upper()
        return res.node_voltages.get(node)
    if m.startswith("p(") and m.endswith(")"):
        des = m[2:-1].upper()
        return res.component_powers.get(des)
    if m.startswith("i(") and m.endswith(")"):
        des = m[2:-1].upper()
        if des in res.branch_currents:
            return abs(res.branch_currents[des])
        return res.tran_summary.get(f"i_max({des})")
    if m.startswith("fc_hz(") and m.endswith(")"):
        node = m[6:-1].upper()
        return res.ac_cutoff_hz.get(node)
    for k, v in res.tran_summary.items():
        if k.lower() == m:
            return v
    return None


def _run_monte_carlo(
    exe: Path,
    graph: CircuitGraph,
    spec: DesignSpec,
    base_overrides: Optional[dict[str, float]] = None,
) -> list[MonteCarloSummary]:
    mc = spec.analyses.monte_carlo
    if not mc.enabled or mc.runs <= 0:
        return []

    # Pick primary target requirement for yield estimation (exclude mc_yield_pct itself)
    primary_req = next(
        (r for r in spec.requirements if r.analysis != "monte_carlo" and r.metric.lower() != "mc_yield_pct"),
        None,
    )
    if primary_req is None:
        return []

    lo = primary_req.min_value
    hi = primary_req.max_value
    if primary_req.target is not None and primary_req.tolerance_pct is not None:
        delta = abs(primary_req.target) * (primary_req.tolerance_pct / 100.0)
        lo = primary_req.target - delta if lo is None else lo
        hi = primary_req.target + delta if hi is None else hi

    rng = random.Random(mc.seed)
    base_ov = {k.upper(): v for k, v in (base_overrides or {}).items()}
    samples: list[float] = []
    passed_count = 0

    for _ in range(mc.runs):
        sample_ov: dict[str, float] = dict(base_ov)
        for c in graph.components:
            if c.comp_type == "R":
                base_v = base_ov.get(c.designator.upper(), parse_eng_value(c.value))
                if base_v:
                    # Truncated Gaussian (±tol = 3 sigma)
                    factor = 1.0 + max(-mc.r_tol_pct, min(mc.r_tol_pct, rng.gauss(0, mc.r_tol_pct / 3.0))) / 100.0
                    sample_ov[c.designator.upper()] = base_v * factor
            elif c.comp_type == "C":
                base_v = base_ov.get(c.designator.upper(), parse_eng_value(c.value))
                if base_v:
                    factor = 1.0 + max(-mc.c_tol_pct, min(mc.c_tol_pct, rng.gauss(0, mc.c_tol_pct / 3.0))) / 100.0
                    sample_ov[c.designator.upper()] = base_v * factor

        r_sim = _run_ngspice_once(exe, graph, spec, sample_ov, include_waveforms=False)
        if not r_sim.ok:
            continue
        val = _extract_primary_metric_value(r_sim, primary_req.metric)
        if val is None or math.isnan(val):
            continue
        samples.append(float(val))
        ok_lo = lo is None or val >= lo
        ok_hi = hi is None or val <= hi
        if ok_lo and ok_hi:
            passed_count += 1

    if not samples:
        return []
    arr = np.array(samples, dtype=float)
    return [
        MonteCarloSummary(
            runs=len(samples),
            metric=primary_req.metric,
            min_value=float(np.min(arr)),
            max_value=float(np.max(arr)),
            mean_value=float(np.mean(arr)),
            std_value=float(np.std(arr)),
            yield_pct=float(100.0 * passed_count / len(samples)),
            samples=samples,
            target_min=lo,
            target_max=hi,
        )
    ]


def run_simulation(
    graph: CircuitGraph,
    spec: DesignSpec,
    value_overrides: Optional[dict[str, float]] = None,
    include_monte_carlo: bool = True,
    allow_fallback: bool = False,
    include_waveforms: bool = True,
) -> SimResult:
    """Execute full SPICE simulation (requires real ngspice by default; never fakes PASS)."""
    exe = find_ngspice()
    if exe is None:
        if not allow_fallback:
            return SimResult(
                engine="ngspice",
                ok=False,
                error=(
                    "未检测到 ngspice 求解器！SpiceLoop 拒绝在缺少真实 ngspice 时输出假 PASS。"
                    "请先运行 `spiceloop setup-ngspice`（Windows）或 `apt/brew install ngspice` 安装 ngspice；"
                    "仅调试线性电路时可显式传入 `--allow-fallback`。"
                ),
            )
        return run_mna_fallback(graph, spec, value_overrides)

    res = _run_ngspice_once(exe, graph, spec, value_overrides, include_waveforms=include_waveforms)
    if res.ok and include_monte_carlo and spec.analyses.monte_carlo.enabled:
        res.monte_carlo = _run_monte_carlo(exe, graph, spec, value_overrides)
    return res
