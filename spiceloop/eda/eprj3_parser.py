"""Engineering unit parser/formatter and .eprj3/.esch2 schematic parser."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from spiceloop.models import CircuitGraph, Component, Net, PinConnection

SI_PREFIXES: dict[str, float] = {
    "f": 1e-15,
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "µ": 1e-6,
    "μ": 1e-6,
    "m": 1e-3,
    "k": 1e3,
    "K": 1e3,
    "M": 1e6,
    "MEG": 1e6,
    "meg": 1e6,
    "G": 1e9,
    "g": 1e9,
    "T": 1e12,
}

# Standard SMD package power ratings in Watts
PACKAGE_POWER_MAP: dict[str, float] = {
    "0201": 0.05,
    "0402": 0.0625,
    "0603": 0.1,
    "0805": 0.125,
    "1206": 0.25,
    "1210": 0.5,
    "2010": 0.75,
    "2512": 1.0,
}

# Regex for shorthand like 4k7, 2R2, 1M5, 10nF, 0.1uF, 100Ω, 10kΩ
_SHORTHAND_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)?)\s*([rRΩkKmMuUnNpPfFgGµμ])\s*([0-9]+)$")
_STD_VAL_RE = re.compile(
    r"^([+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)\s*(MEG|meg|[fpnuµμmkKMG])?\s*(?:ohm|Ω|OHM|F|H|V|A|Hz|HZ)?$"
)


def parse_eng_value(raw: str) -> Optional[float]:
    """Parse engineering value string into float SI units. Returns None if invalid/placeholder."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s.upper() in {"TBD", "NC", "DNP", "N/A", "?", "NONE", "NULL"}:
        return None

    # Clean common suffixes/symbols
    s = s.replace("Ω", "R").replace("ohm", "R").replace("OHM", "R")
    s = s.replace("µ", "u").replace("μ", "u")

    # Strip trailing unit characters for numeric parse when preceded by prefix (e.g. 10kR -> 10k)
    m_sh = _SHORTHAND_RE.match(s)
    if m_sh:
        whole, sym, frac = m_sh.groups()
        mult = 1.0 if sym in ("r", "R") else SI_PREFIXES.get(sym, 1.0)
        return float(f"{whole}.{frac}") * mult

    # Strip trailing R after multiplier (e.g. 10kR -> 10k)
    s_norm = re.sub(r"([kKmMuUnNpPfFgG])R$", r"\1", s)
    # Strip trailing standalone R (e.g. 100R -> 100)
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?[rR]", s_norm):
        return float(s_norm[:-1])

    m = _STD_VAL_RE.match(s_norm)
    if not m:
        return None
    num_str, prefix = m.groups()
    try:
        num = float(num_str)
    except ValueError:
        return None
    if prefix:
        num *= SI_PREFIXES.get(prefix, 1.0)
    if num <= 0:
        return None
    return num


def format_eng_value(val: float, unit: str = "", sig_figs: int = 3) -> str:
    """Format positive float SI value into compact human-readable engineering notation."""
    if val <= 0:
        return f"0{unit}"
    scales = [
        (1e6, "M"),
        (1e3, "k"),
        (1.0, ""),
        (1e-3, "m"),
        (1e-6, "u"),
        (1e-9, "n"),
        (1e-12, "p"),
    ]
    for factor, prefix in scales:
        if val >= factor * 0.9999:
            scaled = val / factor
            txt = f"{scaled:.{sig_figs}g}"
            # Avoid ugly trailing decimals or scientific notation for clean E24 values
            if "e" not in txt.lower():
                return f"{txt}{prefix}{unit}"
            return f"{round(scaled, 2):g}{prefix}{unit}"
    return f"{val * 1e12:.2g}p{unit}"


def infer_rated_power(package: str, default: float = 0.1) -> float:
    pkg = package or ""
    for code, watts in PACKAGE_POWER_MAP.items():
        if code in pkg:
            return watts
    return default


def infer_comp_type(designator: str, props: dict[str, str]) -> str:
    d = designator.upper()
    name = (props.get("DeviceName") or props.get("Name") or props.get("Value") or "").upper()
    if d.startswith("LED") or "LED" in name:
        return "LED"
    if d.startswith("R"):
        return "R"
    if d.startswith("C"):
        return "C"
    if d.startswith("L"):
        return "L"
    if d.startswith("D"):
        return "D"
    if d.startswith("Q") or d.startswith("M"):
        if any(k in name for k in ("AO3400", "2N7002", "SI2302", "MOS", "NMOS", "PMOS")):
            return "M"
        return "Q"
    if d.startswith("U"):
        return "U"
    if d.startswith("J") or d.startswith("USB") or d.startswith("CON"):
        return "J"
    if d.startswith("V"):
        return "V"
    return "OTHER"


def parse_esch2_records(file_path: Path) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Parse an .esch2 DOCHEAD record stream into (header, payload) pairs."""
    records: list[tuple[dict[str, Any], dict[str, Any]]] = []
    text = file_path.read_text(encoding="utf-8", errors="replace")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or "||" not in line:
            continue
        hdr_s, body_s = line.split("||", 1)
        body_clean = body_s.rstrip("|").strip()
        try:
            hdr = json.loads(hdr_s)
            body = json.loads(body_clean) if body_clean else {}
            records.append((hdr, body))
        except json.JSONDecodeError:
            continue
    return records


def _extract_attr_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val
    return json.dumps(val, ensure_ascii=False)


def parse_esch2_file(file_path: Path) -> CircuitGraph:
    """Parse a single .esch2 file into a CircuitGraph using metadata attrs & net bindings."""
    records = parse_esch2_records(file_path)
    comps_by_id: dict[str, Component] = {}
    attrs_by_parent: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    wire_ids: set[str] = set()
    wire_lines: dict[str, list[tuple[float, float, float, float]]] = {}
    net_flags: dict[str, tuple[str, dict[str, Any]]] = {}

    for hdr, body in records:
        rtype = hdr.get("type", "")
        rid = str(hdr.get("id", ""))
        if rtype == "COMPONENT":
            raw_attrs = body.get("attrs") or {}
            props: dict[str, str] = {}
            if isinstance(raw_attrs, dict):
                for k, v in raw_attrs.items():
                    props[str(k)] = _extract_attr_str(v)
            comps_by_id[rid] = Component(
                designator=rid,
                primitive_id=rid,
                properties=props,
                source_file=file_path.as_posix(),
            )
        elif rtype == "ATTR":
            parent = str(body.get("parentId", ""))
            attrs_by_parent.setdefault(parent, []).append((rid, body))
        elif rtype == "WIRE":
            wire_ids.add(rid)
            wire_lines.setdefault(rid, [])
        elif rtype == "LINE":
            grp = str(body.get("lineGroup", ""))
            wire_lines.setdefault(grp, []).append(
                (
                    float(body.get("startX", 0)),
                    float(body.get("startY", 0)),
                    float(body.get("endX", 0)),
                    float(body.get("endY", 0)),
                )
            )

    # Bind ATTR rows to components & wires
    components: list[Component] = []
    nets_map: dict[str, list[tuple[str, str]]] = {}

    for cid, comp in comps_by_id.items():
        c_attrs = attrs_by_parent.get(cid, [])
        designator = ""
        val_str = ""
        val_attr_id = ""
        val_attr_key = "Value"
        package = ""
        spice_model = ""
        pin_nets: dict[str, str] = {}
        is_net_flag = False
        net_flag_name = ""

        # Check component attrs dict for DeviceName / FootprintName
        if "DeviceName" in comp.properties:
            comp.properties["DeviceName"] = comp.properties["DeviceName"].strip('"')
        if "FootprintName" in comp.properties:
            package = comp.properties["FootprintName"].strip('"')

        for aid, abody in c_attrs:
            k = str(abody.get("key", ""))
            v = "" if abody.get("value") is None else str(abody.get("value"))
            comp.properties[k] = v

            if k == "Designator" and v:
                designator = v
            elif k in ("Value", "Resistance", "Capacitance", "Inductance") and v:
                val_str = v
                val_attr_id = aid
                val_attr_key = k
            elif k == "FootprintName" and v:
                package = v
            elif k in ("Package", "Footprint") and v and not package:
                package = v
            elif k in ("SpiceModel", "Model") and v:
                spice_model = v
            elif k.startswith("SPICE_PIN_"):
                # Canonical eprj3-spiceloop metadata binding: SPICE_PIN_1 = "V_IN"
                pnum = k[len("SPICE_PIN_") :]
                pin_nets[pnum] = v
            elif k in ("Global Net Name", "NetFlag") and v:
                is_net_flag = True
                net_flag_name = v
            elif k == "Name" and v and not val_str:
                # Fallback value or net label name
                if comp.properties.get("DeviceName", "").upper() in ("GND", "VCC", "POWER"):
                    is_net_flag = True
                    net_flag_name = v
                else:
                    val_str = v
                    val_attr_id = aid
                    val_attr_key = k

        if is_net_flag:
            net_flags[cid] = (net_flag_name, comp.properties)
            continue

        if not designator:
            designator = comp.properties.get("Designator") or cid

        comp.designator = designator
        comp.value = val_str
        comp.value_attr_id = val_attr_id
        comp.value_attr_key = val_attr_key
        comp.package = package or comp.properties.get("Package", "")
        comp.comp_type = infer_comp_type(designator, comp.properties)  # type: ignore[assignment]
        comp.spice_model = spice_model or comp.properties.get("DeviceName", "")
        if comp.comp_type in ("R", "C", "L"):
            comp.numeric_value = parse_eng_value(comp.value)
        if comp.comp_type == "R":
            comp.rated_power_w = infer_rated_power(comp.package, default=0.1)

        for pnum, net_name in sorted(pin_nets.items()):
            comp.pins.append(PinConnection(pin_number=pnum, net=net_name))
            if net_name:
                nets_map.setdefault(net_name, []).append((comp.designator, pnum))

        components.append(comp)

    nets = [Net(name=k, connections=v) for k, v in sorted(nets_map.items())]
    return CircuitGraph(
        project_name=file_path.stem,
        project_path=file_path.parent.as_posix(),
        schematic_files=[file_path.as_posix()],
        components=components,
        nets=nets,
        metadata={
            "wire_count": len(wire_ids),
            "net_flag_count": len(net_flags),
            "net_flags": [v[0] for v in net_flags.values()],
        },
    )


def parse_jlceda_netlist_json(raw_json: str, project_name: str = "CLI-Export") -> CircuitGraph:
    """Parse JLCEDA Pro JSON netlist returned by SCH_Netlist.getNetlist('JLCEDA')."""
    data = json.loads(raw_json)
    comps: list[Component] = []
    nets_map: dict[str, list[tuple[str, str]]] = {}

    raw_comps = data.get("components") or {}
    items = raw_comps.values() if isinstance(raw_comps, dict) else raw_comps
    for item in items:
        props = dict(item.get("props") or {})
        designator = str(props.get("Designator") or item.get("designator") or "")
        if not designator:
            continue
        val_str = str(props.get("Value") or props.get("Name") or "")
        pkg = str(props.get("FootprintName") or props.get("Package") or "")
        ctype = infer_comp_type(designator, props)
        pins: list[PinConnection] = []
        pin_info = item.get("pins") or {}
        pin_iter = pin_info.items() if isinstance(pin_info, dict) else enumerate(pin_info)
        for pk, pv in pin_iter:
            if isinstance(pv, dict):
                pnum = str(pv.get("number") or pk)
                pname = str(pv.get("name") or "")
                net = str(pv.get("net") or "")
            else:
                pnum = str(pk)
                pname = ""
                net = str(pv or "")
            pins.append(PinConnection(pin_number=pnum, pin_name=pname, net=net))
            if net:
                nets_map.setdefault(net, []).append((designator, pnum))

        comps.append(
            Component(
                designator=designator,
                primitive_id=str(item.get("primitiveId") or ""),
                comp_type=ctype,  # type: ignore[assignment]
                value=val_str,
                numeric_value=parse_eng_value(val_str) if ctype in ("R", "C", "L") else None,
                package=pkg,
                rated_power_w=infer_rated_power(pkg, 0.1) if ctype == "R" else None,
                spice_model=str(props.get("SpiceModel") or props.get("DeviceName") or ""),
                pins=pins,
                properties={str(k): str(v) for k, v in props.items()},
            )
        )

    nets = [Net(name=k, connections=v) for k, v in sorted(nets_map.items())]
    return CircuitGraph(project_name=project_name, components=comps, nets=nets)


def parse_eprj3_project(project_path: str | Path) -> CircuitGraph:
    """Parse an .eprj3 folder project, case folder containing .eprj3, or single .esch2 file."""
    p = Path(project_path).resolve()
    if p.is_file() and p.suffix.lower() == ".esch2":
        return parse_esch2_file(p)

    # Locate .esch2 files inside project directory (or nested .eprj3 dir)
    esch_files = sorted(p.rglob("*.esch2"))
    if not esch_files:
        raise FileNotFoundError(f"No .esch2 schematic files found under {p}")

    merged_comps: list[Component] = []
    nets_map: dict[str, list[tuple[str, str]]] = {}
    all_flags: list[str] = []
    wire_total = 0

    for ef in esch_files:
        g = parse_esch2_file(ef)
        merged_comps.extend(g.components)
        for n in g.nets:
            nets_map.setdefault(n.name, []).extend(n.connections)
        all_flags.extend(g.metadata.get("net_flags") or [])
        wire_total += int(g.metadata.get("wire_count", 0))

    # Try reading project.json manifest if present
    proj_name = p.name
    manifest_files = list(p.rglob("project.json"))
    if manifest_files:
        try:
            m = json.loads(manifest_files[0].read_text(encoding="utf-8"))
            proj_name = str(m.get("name") or m.get("title") or proj_name)
        except Exception:
            pass

    return CircuitGraph(
        project_name=proj_name,
        project_path=p.as_posix(),
        schematic_files=[ef.as_posix() for ef in esch_files],
        components=merged_comps,
        nets=[Net(name=k, connections=v) for k, v in sorted(nets_map.items())],
        metadata={"wire_count": wire_total, "net_flags": all_flags},
    )
