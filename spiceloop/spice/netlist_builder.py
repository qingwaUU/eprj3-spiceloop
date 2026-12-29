"""Builds Ngspice .cir decks for OP, AC, Transient, and Monte Carlo analyses."""

from __future__ import annotations

import math
from typing import Optional

from spiceloop.eda.eprj3_parser import parse_eng_value
from spiceloop.models import CircuitGraph, Component, DesignSpec
from spiceloop.spice.model_library import resolve_model

GND_NAMES = frozenset({"GND", "0", "AGND", "DGND", "PGND", "VSS"})


def sanitize_node(net: str) -> str:
    n = (net or "").strip()
    if not n or n.upper() in GND_NAMES:
        return "0"
    return n.replace(" ", "_").replace("-", "_").replace("/", "_")


def _fmt_num(val: float) -> str:
    return f"{val:.6g}"


def _pin_node(comp: Component, pin_num: str, fallback: str = "0") -> str:
    for p in comp.pins:
        if p.pin_number == pin_num:
            return sanitize_node(p.net)
    return fallback


def build_circuit_body(
    graph: CircuitGraph,
    spec: DesignSpec,
    value_overrides: Optional[dict[str, float]] = None,
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Return (component_lines, model_lines, source_lines, warnings)."""
    overrides = {k.upper(): v for k, v in (value_overrides or {}).items()}
    comp_lines: list[str] = []
    model_cards: dict[str, str] = {}
    source_lines: list[str] = []
    warnings: list[str] = []

    for c in graph.components:
        des = c.designator.upper()
        if c.comp_type == "R":
            val = overrides.get(des, parse_eng_value(c.value))
            if val is None:
                warnings.append(f"Skipping resistor {c.designator}: invalid value '{c.value}'")
                continue
            n1 = _pin_node(c, "1")
            n2 = _pin_node(c, "2")
            comp_lines.append(f"R_{c.designator} {n1} {n2} {_fmt_num(val)}")
        elif c.comp_type == "C":
            val = overrides.get(des, parse_eng_value(c.value))
            if val is None:
                warnings.append(f"Skipping capacitor {c.designator}: invalid value '{c.value}'")
                continue
            n1 = _pin_node(c, "1")
            n2 = _pin_node(c, "2")
            comp_lines.append(f"C_{c.designator} {n1} {n2} {_fmt_num(val)}")
        elif c.comp_type == "L":
            val = overrides.get(des, parse_eng_value(c.value))
            if val is None:
                warnings.append(f"Skipping inductor {c.designator}: invalid value '{c.value}'")
                continue
            n1 = _pin_node(c, "1")
            n2 = _pin_node(c, "2")
            comp_lines.append(f"L_{c.designator} {n1} {n2} {_fmt_num(val)}")
        elif c.comp_type in ("D", "LED"):
            hint = spec.model_overrides.get(c.designator) or c.spice_model or c.value
            resolved = resolve_model(hint, c.comp_type)
            if not resolved:
                warnings.append(f"No SPICE model for {c.designator} ({hint}); using default LED/diode.")
                resolved = resolve_model("", c.comp_type)
            assert resolved is not None
            mname, mcard = resolved
            model_cards[mname] = mcard
            n1 = _pin_node(c, "1")  # anode
            n2 = _pin_node(c, "2")  # cathode
            comp_lines.append(f"D_{c.designator} {n1} {n2} {mname}")
        elif c.comp_type == "M":
            hint = spec.model_overrides.get(c.designator) or c.spice_model or c.value
            resolved = resolve_model(hint, "M")
            assert resolved is not None
            mname, mcard = resolved
            model_cards[mname] = mcard
            # Standard MOSFET pin order: 1=G, 2=S, 3=D (matching SOT-23 AO3400/2N7002 convention)
            ng = _pin_node(c, "1")
            ns = _pin_node(c, "2")
            nd = _pin_node(c, "3")
            # Ngspice M syntax: Mname nd ng ns nb model
            comp_lines.append(f"M_{c.designator} {nd} {ng} {ns} {ns} {mname}")
        elif c.comp_type == "Q":
            hint = spec.model_overrides.get(c.designator) or c.spice_model or c.value
            resolved = resolve_model(hint, "Q")
            assert resolved is not None
            mname, mcard = resolved
            model_cards[mname] = mcard
            nb = _pin_node(c, "1")
            ne = _pin_node(c, "2")
            nc = _pin_node(c, "3")
            comp_lines.append(f"Q_{c.designator} {nc} {nb} {ne} {mname}")
        elif c.comp_type == "U":
            hint = spec.model_overrides.get(c.designator) or c.spice_model or c.value
            resolved = resolve_model(hint, "U")
            if not resolved:
                warnings.append(f"Component {c.designator} ({hint}) has no behavioral SPICE subcircuit.")
                continue
            sname, scard = resolved
            model_cards[sname] = scard
            # Sort pins numerically (1, 2, ..., N)
            ordered_pins = sorted(
                c.pins,
                key=lambda p: (int(p.pin_number) if p.pin_number.isdigit() else 999, p.pin_number),
            )
            nodes_str = " ".join(sanitize_node(p.net) for p in ordered_pins)
            comp_lines.append(f"X_{c.designator} {nodes_str} {sname}")
        else:
            warnings.append(f"Component {c.designator} ({c.comp_type}) has no active SPICE macro.")

    for s in spec.sources:
        np_ = sanitize_node(s.node_pos)
        nn_ = sanitize_node(s.node_neg)
        sname = s.name if s.name.upper().startswith("V") else f"V_{s.name}"
        if s.source_type == "DC":
            ac_part = f" AC {_fmt_num(s.ac_mag)}" if s.ac_mag > 0 else ""
            source_lines.append(f"{sname} {np_} {nn_} DC {_fmt_num(s.dc_value)}{ac_part}")
        elif s.source_type == "AC":
            source_lines.append(
                f"{sname} {np_} {nn_} DC {_fmt_num(s.dc_value)} AC {_fmt_num(s.ac_mag or 1.0)}"
            )
        elif s.source_type == "PULSE":
            source_lines.append(
                f"{sname} {np_} {nn_} DC {_fmt_num(s.pulse_v2)} "
                f"PULSE({_fmt_num(s.pulse_v1)} {_fmt_num(s.pulse_v2)} "
                f"{s.pulse_delay} {s.pulse_rise} {s.pulse_fall} {s.pulse_width} {s.pulse_period})"
            )
        elif s.source_type == "SINE":
            ac_part = f" AC {_fmt_num(s.ac_mag)}" if s.ac_mag > 0 else ""
            source_lines.append(
                f"{sname} {np_} {nn_} DC {_fmt_num(s.sine_offset)}{ac_part} "
                f"SIN({_fmt_num(s.sine_offset)} {_fmt_num(s.sine_amp)} {_fmt_num(s.sine_freq)})"
            )

    return comp_lines, list(model_cards.values()), source_lines, warnings


def build_op_deck(
    graph: CircuitGraph,
    spec: DesignSpec,
    value_overrides: Optional[dict[str, float]] = None,
) -> tuple[str, list[str]]:
    comp_lines, model_lines, source_lines, warnings = build_circuit_body(graph, spec, value_overrides)
    lines = [
        f"* SpiceLoop OP Deck — {graph.project_name}",
        *model_lines,
        *comp_lines,
        *source_lines,
        ".control",
        "op",
        "print all",
        ".endc",
        ".end",
    ]
    return "\n".join(lines) + "\n", warnings


def build_ac_deck(
    graph: CircuitGraph,
    spec: DesignSpec,
    out_data_path: str,
    value_overrides: Optional[dict[str, float]] = None,
) -> tuple[str, list[str]]:
    comp_lines, model_lines, source_lines, warnings = build_circuit_body(graph, spec, value_overrides)
    ac = spec.analyses
    out_node = sanitize_node(ac.ac_output_node)
    in_node = sanitize_node(ac.ac_input_node)
    # Build gain relative to input node (or direct output magnitude if input is 0)
    expr = f"vdb({out_node})" if in_node == "0" else f"vdb({out_node})"
    lines = [
        f"* SpiceLoop AC Deck — {graph.project_name}",
        *model_lines,
        *comp_lines,
        *source_lines,
        ".control",
        f"ac dec {ac.ac_points_per_dec} {_fmt_num(ac.ac_f_start)} {_fmt_num(ac.ac_f_stop)}",
        f"wrdata {out_data_path} {expr} vp({out_node})",
        ".endc",
        ".end",
    ]
    return "\n".join(lines) + "\n", warnings


def build_tran_deck(
    graph: CircuitGraph,
    spec: DesignSpec,
    out_data_path: str,
    value_overrides: Optional[dict[str, float]] = None,
) -> tuple[str, list[str]]:
    comp_lines, model_lines, source_lines, warnings = build_circuit_body(graph, spec, value_overrides)
    ac = spec.analyses
    nodes = [sanitize_node(n) for n in (ac.tran_probe_nodes or [ac.ac_output_node]) if sanitize_node(n) != "0"]
    probe_exprs = [f"v({n})" for n in nodes]
    has_timer = any(
        c.comp_type == "U" and "555" in (c.spice_model + " " + c.value + " " + c.properties.get("DeviceName", "")).upper()
        for c in graph.components
    )
    has_opamp = any(
        c.comp_type == "U" and "358" in (c.spice_model + " " + c.value + " " + c.properties.get("DeviceName", "")).upper()
        for c in graph.components
    )
    if not has_timer and not has_opamp:
        for c in graph.components:
            if c.comp_type == "R":
                n1 = _pin_node(c, "1")
                n2 = _pin_node(c, "2")
                rval = (value_overrides or {}).get(c.designator.upper(), parse_eng_value(c.value)) or 1.0
                probe_exprs.append(f"(v({n1})-v({n2}))/{_fmt_num(rval)}")
                break
    if not probe_exprs:
        probe_exprs = ["v(1)"]
    tran_cmd = f"tran {ac.tran_step} {ac.tran_stop} uic" if has_timer else f"tran {ac.tran_step} {ac.tran_stop}"
    lines = [
        f"* SpiceLoop TRAN Deck — {graph.project_name}",
        *model_lines,
        *comp_lines,
        *source_lines,
        ".control",
        tran_cmd,
        f"wrdata {out_data_path} {' '.join(probe_exprs)}",
        ".endc",
        ".end",
    ]
    return "\n".join(lines) + "\n", warnings


def theoretical_rc_cutoff(r_ohm: float, c_farad: float) -> float:
    return 1.0 / (2.0 * math.pi * r_ohm * c_farad)
