"""Pure-Python NumPy Modified Nodal Analysis (MNA) linear DC/AC fallback solver."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from spiceloop.eda.eprj3_parser import parse_eng_value
from spiceloop.models import CircuitGraph, DesignSpec, SimResult, SimWaveform
from spiceloop.spice.netlist_builder import sanitize_node


def run_mna_fallback(
    graph: CircuitGraph,
    spec: DesignSpec,
    value_overrides: Optional[dict[str, float]] = None,
) -> SimResult:
    """Linear DC/AC fallback solver used ONLY when ngspice is unavailable."""
    overrides = {k.upper(): v for k, v in (value_overrides or {}).items()}
    nodes_set: set[str] = set()
    for n in graph.nets:
        sn = sanitize_node(n.name)
        if sn != "0":
            nodes_set.add(sn)
    for s in spec.sources:
        for raw in (s.node_pos, s.node_neg):
            sn = sanitize_node(raw)
            if sn != "0":
                nodes_set.add(sn)

    nodes = sorted(nodes_set)
    idx = {n: i for i, n in enumerate(nodes)}
    n_nodes = len(nodes)
    n_vs = len(spec.sources)
    dim = n_nodes + n_vs
    if dim == 0:
        return SimResult(engine="mna-fallback", ok=False, error="No non-ground nodes to solve.")

    def solve_freq(omega: float) -> np.ndarray:
        A = np.zeros((dim, dim), dtype=np.complex128)
        b = np.zeros(dim, dtype=np.complex128)

        def stamp_y(n1: str, n2: str, y: complex) -> None:
            if n1 != "0":
                i = idx[n1]
                A[i, i] += y
            if n2 != "0":
                j = idx[n2]
                A[j, j] += y
            if n1 != "0" and n2 != "0":
                i, j = idx[n1], idx[n2]
                A[i, j] -= y
                A[j, i] -= y

        for c in graph.components:
            if len(c.pins) < 2:
                continue
            n1 = sanitize_node(c.pins[0].net)
            n2 = sanitize_node(c.pins[1].net)
            val = overrides.get(c.designator.upper(), parse_eng_value(c.value))
            if val is None or val <= 0:
                continue
            if c.comp_type == "R":
                stamp_y(n1, n2, 1.0 / val)
            elif c.comp_type == "C" and omega > 0:
                stamp_y(n1, n2, 1j * omega * val)
            elif c.comp_type == "L" and omega > 0:
                stamp_y(n1, n2, 1.0 / (1j * omega * val))
            elif c.comp_type in ("D", "LED"):
                # Simple linearized fallback resistor when ngspice unavailable
                stamp_y(n1, n2, 1.0 / 200.0)

        for k, s in enumerate(spec.sources):
            np_ = sanitize_node(s.node_pos)
            nn_ = sanitize_node(s.node_neg)
            row = n_nodes + k
            if np_ != "0":
                A[idx[np_], row] += 1.0
                A[row, idx[np_]] += 1.0
            if nn_ != "0":
                A[idx[nn_], row] -= 1.0
                A[row, idx[nn_]] -= 1.0
            b[row] = s.ac_mag if omega > 0 else s.dc_value

        return np.linalg.solve(A, b)

    res = SimResult(
        engine="mna-fallback",
        warnings=["Using linear NumPy MNA fallback because ngspice executable was not found."],
    )
    try:
        sol_dc = solve_freq(0.0)
        for n, i in idx.items():
            res.node_voltages[n.upper()] = float(np.real(sol_dc[i]))
        for c in graph.components:
            if c.comp_type == "R" and len(c.pins) >= 2:
                val = overrides.get(c.designator.upper(), parse_eng_value(c.value)) or 1.0
                n1 = sanitize_node(c.pins[0].net)
                n2 = sanitize_node(c.pins[1].net)
                v1 = 0.0 if n1 == "0" else res.node_voltages.get(n1.upper(), 0.0)
                v2 = 0.0 if n2 == "0" else res.node_voltages.get(n2.upper(), 0.0)
                curr = (v1 - v2) / val
                res.branch_currents[c.designator.upper()] = curr
                res.component_powers[c.designator.upper()] = (v1 - v2) * curr
    except Exception as exc:
        res.ok = False
        res.error = f"MNA DC solve failed: {exc}"
        return res

    if spec.analyses.ac:
        ac = spec.analyses
        freqs = np.logspace(math.log10(ac.ac_f_start), math.log10(ac.ac_f_stop), 120)
        out_n = sanitize_node(ac.ac_output_node)
        dbs: list[float] = []
        for f in freqs:
            sol = solve_freq(2.0 * math.pi * float(f))
            v = complex(sol[idx[out_n]]) if out_n in idx else 0j
            dbs.append(20.0 * math.log10(max(abs(v), 1e-12)))
        res.waveforms.append(
            SimWaveform(
                kind="ac_bode",
                x_label="Frequency (Hz)",
                y_label="Magnitude (dB)",
                x_values=[float(f) for f in freqs],
                series={out_n.upper(): dbs},
            )
        )
        # Estimate -3dB cutoff
        if dbs:
            target_db = max(dbs) - 3.0
            for i in range(len(dbs) - 1):
                if dbs[i] >= target_db >= dbs[i + 1]:
                    frac = (target_db - dbs[i]) / (dbs[i + 1] - dbs[i] + 1e-12)
                    fc = float(freqs[i] * (freqs[i + 1] / freqs[i]) ** frac)
                    res.ac_cutoff_hz[out_n.upper()] = fc
                    break
    return res
