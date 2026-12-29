"""Generate the 4 canonical .eprj3/.esch2 test projects + spec.yaml files under examples/.

Every generated .esch2 file uses the exact JLCEDA Pro v4.1.140 record stream syntax
documented by `lceda-pro doc format` and is validated via `lceda-pro format validate`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from spiceloop.eda.cli_client import EdaCliClient


def _rec(header: dict, body: dict) -> str:
    return (
        json.dumps(header, ensure_ascii=False, separators=(",", ":"))
        + "||"
        + json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        + "|"
    )


def _attr(
    aid: str,
    parent_id: str,
    key: str,
    value: str | None,
    ticket: int,
    x: float | None = None,
    y: float | None = None,
    visible: bool = False,
) -> str:
    return _rec(
        {"type": "ATTR", "ticket": ticket, "id": aid},
        {
            "parentId": parent_id,
            "zIndex": None,
            "key": key,
            "value": value,
            "keyVisible": False,
            "valueVisible": visible,
            "x": x,
            "y": y,
            "rotation": 0 if visible else None,
            "yAxisDirection": "up",
            "color": None,
            "fillColor": None,
            "fontFamily": None,
            "fontSize": None,
            "underline": None,
            "italic": None,
            "fontWeight": None,
            "align": None,
        },
    )


def _component(
    cid: str,
    device_name: str,
    footprint_name: str,
    designator: str,
    value: str,
    pin_map: dict[str, str],
    ticket_start: int,
    x: float,
    y: float,
    spice_model: str = "",
) -> tuple[list[str], int]:
    t = ticket_start
    lines = [
        _rec(
            {"type": "COMPONENT", "ticket": t, "id": cid},
            {
                "partId": "-1",
                "x": x,
                "y": y,
                "rotation": 0,
                "isMirror": False,
                "zIndex": 1,
                "yAxisDirection": "up",
                "attrs": {
                    "DeviceName": json.dumps(device_name, ensure_ascii=False),
                    "Devices": json.dumps("", ensure_ascii=False),
                    "SymbolName": json.dumps(device_name, ensure_ascii=False),
                    "Symbols": json.dumps("", ensure_ascii=False),
                    "FootprintName": json.dumps(footprint_name, ensure_ascii=False),
                    "Footprints": json.dumps("", ensure_ascii=False),
                },
            },
        )
    ]
    t += 1
    lines.append(_attr(f"{cid}a1", cid, "Designator", designator, t, x=x, y=y + 20, visible=True))
    t += 1
    lines.append(_attr(f"{cid}a2", cid, "Value", value, t, x=x, y=y - 20, visible=True))
    t += 1
    if spice_model:
        lines.append(_attr(f"{cid}a3", cid, "SpiceModel", spice_model, t))
        t += 1
    for pnum, net in sorted(pin_map.items()):
        lines.append(_attr(f"{cid}p{pnum}", cid, f"SPICE_PIN_{pnum}", net, t))
        t += 1
    return lines, t


def _wire(wid: str, net_name: str, x1: float, y1: float, x2: float, y2: float, ticket_start: int) -> tuple[list[str], int]:
    t = ticket_start
    lines = [
        _rec({"type": "WIRE", "ticket": t, "id": wid}, {"zIndex": 2}),
        _rec(
            {"type": "LINE", "ticket": t + 1, "id": f"{wid}l1"},
            {
                "lineGroup": wid,
                "startX": x1,
                "startY": y1,
                "endX": x2,
                "endY": y2,
                "yAxisDirection": "up",
                "strokeColor": None,
                "strokeStyle": "SOLID",
                "fillColor": "",
                "strokeWidth": None,
                "fillStyle": None,
            },
        ),
        _attr(f"{wid}n1", wid, "NET", net_name, t + 2),
    ]
    return lines, t + 3


def _build_esch2(
    doc_uuid: str,
    sch_uuid: str,
    title: str,
    components: list[dict],
    wires: list[tuple[str, str, float, float, float, float]],
) -> str:
    ticket = 1
    lines = [
        _rec(
            {"type": "DOCHEAD", "ticket": ticket},
            {
                "docType": "SCH_PAGE",
                "uuid": doc_uuid,
                "client": "a1b2c3d4e5f60708",
                "ticket": ticket,
                "editVersion": "4.1.140.8cc86230",
            },
        ),
        _rec(
            {"type": "META", "ticket": ticket + 1, "id": "META"},
            {"schematic": sch_uuid, "title": title, "source": "", "zIndex": 0},
        ),
        _rec(
            {"type": "CANVAS", "ticket": ticket + 2, "id": "CANVAS"},
            {"originX": 0, "originY": 0, "yAxisDirection": "up"},
        ),
    ]
    ticket = 10
    for c in components:
        c_lines, ticket = _component(
            cid=c["id"],
            device_name=c["device"],
            footprint_name=c["footprint"],
            designator=c["designator"],
            value=c["value"],
            pin_map=c["pins"],
            ticket_start=ticket,
            x=c["x"],
            y=c["y"],
            spice_model=c.get("model", ""),
        )
        lines.extend(c_lines)
    for wid, net, x1, y1, x2, y2 in wires:
        w_lines, ticket = _wire(wid, net, x1, y1, x2, y2, ticket)
        lines.extend(w_lines)
    return "\n".join(lines) + "\n"


def _write_case(
    case_dir: Path,
    project_name: str,
    doc_uuid: str,
    sch_uuid: str,
    esch_content: str,
    spec_yaml: str,
) -> Path:
    proj_dir = case_dir / f"{project_name}.eprj3"
    sch_dir = proj_dir / "schematics"
    sch_dir.mkdir(parents=True, exist_ok=True)
    esch_path = sch_dir / "P1.esch2"
    esch_path.write_text(esch_content, encoding="utf-8", newline="\n")
    (proj_dir / "project.json").write_text(
        json.dumps(
            {
                "name": project_name,
                "format": "eprj3",
                "schematics": [{"uuid": sch_uuid, "name": "SCH1", "pages": [{"uuid": doc_uuid, "name": "P1", "file": "schematics/P1.esch2"}]}],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (case_dir / "spec.yaml").write_text(spec_yaml, encoding="utf-8", newline="\n")
    return esch_path


def main() -> int:
    examples = ROOT / "examples"
    cases: list[Path] = []

    # Case 1: 12V -> 3.3V ADC Voltage Divider (0603 overload + voltage slightly high)
    c1_esch = _build_esch2(
        doc_uuid="1000000000000001",
        sch_uuid="2000000000000001",
        title="P1",
        components=[
            {"id": "1111111111110001", "device": "R_0603", "footprint": "R0603", "designator": "R1", "value": "100", "pins": {"1": "V_IN", "2": "V_OUT"}, "x": 100, "y": 200},
            {"id": "1111111111110002", "device": "R_0603", "footprint": "R0603", "designator": "R2", "value": "39", "pins": {"1": "V_OUT", "2": "GND"}, "x": 100, "y": 100},
        ],
        wires=[
            ("3111111111110001", "V_IN", 50, 200, 100, 200),
            ("3111111111110002", "V_OUT", 100, 200, 100, 100),
            ("3111111111110003", "GND", 100, 100, 100, 50),
        ],
    )
    c1_spec = """name: "12V→3.3V ADC 分压电路（热降额与精度自愈）"
description: "初始 R1=100Ω / R2=39Ω（0603, 0.1W 额定）功耗严重超标且输出偏高，需自动抬升阻值并匹配 E24 分压比。"
derating_factor: 0.70
sources:
  - name: VIN
    node_pos: V_IN
    node_neg: GND
    source_type: DC
    dc_value: 12.0
analyses:
  op: true
  ac: false
  tran: false
  monte_carlo:
    enabled: true
    runs: 30
    r_tol_pct: 2.0
    c_tol_pct: 5.0
    seed: 42
requirements:
  - id: vout_accuracy
    description: "ADC 输入分压目标 3.3V ± 3%"
    metric: "v(V_OUT)"
    analysis: op
    target: 3.3
    tolerance_pct: 3.0
    unit: "V"
  - id: r1_power
    description: "R1 功耗低于 0603 降额上限 (70mW)"
    metric: "p(R1)"
    analysis: op
    max_value: 0.07
    unit: "W"
  - id: r2_power
    description: "R2 功耗低于 0603 降额上限 (70mW)"
    metric: "p(R2)"
    analysis: op
    max_value: 0.07
    unit: "W"
  - id: mc_yield
    description: "蒙特卡洛良率 >= 95%"
    metric: "mc_yield_pct"
    analysis: monte_carlo
    min_value: 95.0
    unit: "%"
tunables:
  - designator: R1
    series: E24
    min_value: 100
    max_value: 200000
    unit: ""
  - designator: R2
    series: E24
    min_value: 100
    max_value: 200000
    unit: ""
"""
    cases.append(_write_case(examples / "case1_voltage_divider_overload", "case1_divider", "1000000000000001", "2000000000000001", c1_esch, c1_spec))

    # Case 2: 1st-order RC Low-Pass Filter (fc mismatch -> 1kHz)
    c2_esch = _build_esch2(
        doc_uuid="1000000000000002",
        sch_uuid="2000000000000002",
        title="P1",
        components=[
            {"id": "1222222222220001", "device": "R_0603", "footprint": "R0603", "designator": "R1", "value": "10k", "pins": {"1": "V_IN", "2": "V_OUT"}, "x": 100, "y": 200},
            {"id": "1222222222220002", "device": "C_0603", "footprint": "C0603", "designator": "C1", "value": "100nF", "pins": {"1": "V_OUT", "2": "GND"}, "x": 200, "y": 150},
        ],
        wires=[
            ("3222222222220001", "V_IN", 50, 200, 100, 200),
            ("3222222222220002", "V_OUT", 100, 200, 200, 200),
            ("3222222222220003", "GND", 200, 150, 200, 50),
        ],
    )
    c2_spec = """name: "一阶 RC 低通滤波器截止频率调优（1kHz）"
description: "初始 R1=10k / C1=100nF，实测 -3dB 截止频率约 159Hz，需调优至 1000Hz ± 5%。"
derating_factor: 0.70
sources:
  - name: VIN
    node_pos: V_IN
    node_neg: GND
    source_type: AC
    dc_value: 0.0
    ac_mag: 1.0
analyses:
  op: true
  ac: true
  ac_output_node: V_OUT
  ac_input_node: V_IN
  ac_f_start: 10.0
  ac_f_stop: 100000.0
  ac_points_per_dec: 25
  tran: false
  monte_carlo:
    enabled: true
    runs: 30
    r_tol_pct: 1.0
    c_tol_pct: 2.0
    seed: 42
requirements:
  - id: fc_target
    description: "-3dB 截止频率 1000Hz ± 5%"
    metric: "fc_hz(V_OUT)"
    analysis: ac
    target: 1000.0
    tolerance_pct: 5.0
    unit: "Hz"
  - id: mc_yield
    description: "蒙特卡洛良率 >= 90%"
    metric: "mc_yield_pct"
    analysis: monte_carlo
    min_value: 90.0
    unit: "%"
tunables:
  - designator: R1
    series: E24
    min_value: 100
    max_value: 100000
    unit: ""
"""
    cases.append(_write_case(examples / "case2_rc_lowpass_filter", "case2_rc_lpf", "1000000000000002", "2000000000000002", c2_esch, c2_spec))

    # Case 3: 5V Red LED + AO3400 N-MOSFET Low-Side Driver (overcurrent & thermal)
    c3_esch = _build_esch2(
        doc_uuid="1000000000000003",
        sch_uuid="2000000000000003",
        title="P1",
        components=[
            {"id": "1333333333330001", "device": "R_0603", "footprint": "R0603", "designator": "R1", "value": "33", "pins": {"1": "VCC5V", "2": "LED_A"}, "x": 120, "y": 240},
            {"id": "1333333333330002", "device": "LED_RED", "footprint": "LED0603", "designator": "LED1", "value": "LED_RED", "model": "LED_RED", "pins": {"1": "LED_A", "2": "Q1_D"}, "x": 120, "y": 170},
            {"id": "1333333333330003", "device": "AO3400", "footprint": "SOT-23", "designator": "Q1", "value": "AO3400", "model": "AO3400", "pins": {"1": "PWM_IN", "2": "GND", "3": "Q1_D"}, "x": 120, "y": 90},
            {"id": "1333333333330004", "device": "R_0603", "footprint": "R0603", "designator": "R2", "value": "10k", "pins": {"1": "PWM_IN", "2": "GND"}, "x": 40, "y": 90},
        ],
        wires=[
            ("3333333333330001", "VCC5V", 120, 280, 120, 240),
            ("3333333333330002", "LED_A", 120, 240, 120, 170),
            ("3333333333330003", "Q1_D", 120, 170, 120, 90),
            ("3333333333330004", "GND", 120, 90, 120, 40),
            ("3333333333330005", "PWM_IN", 20, 90, 120, 90),
        ],
    )
    c3_spec = """name: "5V 红光 LED + AO3400 NMOS 驱动限流自愈"
description: "初始限流电阻 R1=33Ω（0603），瞬态导通时电流超 80mA 击穿 LED 且电阻严重过热。"
derating_factor: 0.70
sources:
  - name: VCC
    node_pos: VCC5V
    node_neg: GND
    source_type: DC
    dc_value: 5.0
  - name: PWM
    node_pos: PWM_IN
    node_neg: GND
    source_type: DC
    dc_value: 3.3
analyses:
  op: true
  ac: false
  tran: true
  tran_step: "50u"
  tran_stop: "2m"
  tran_probe_nodes:
    - LED_A
    - Q1_D
  monte_carlo:
    enabled: true
    runs: 25
    r_tol_pct: 5.0
    c_tol_pct: 10.0
    seed: 42
requirements:
  - id: led_current
    description: "LED 导通电流控制在 8mA ~ 15mA"
    metric: "i(LED1)"
    analysis: op
    min_value: 0.008
    max_value: 0.015
    target: 0.011
    unit: "A"
  - id: r1_power
    description: "限流电阻 R1 功耗 < 70mW (0603 降额上限)"
    metric: "p(R1)"
    analysis: op
    max_value: 0.07
    unit: "W"
tunables:
  - designator: R1
    series: E24
    min_value: 33
    max_value: 2000
    unit: ""
"""
    cases.append(_write_case(examples / "case3_led_mosfet_driver", "case3_led_mos", "1000000000000003", "2000000000000003", c3_esch, c3_spec))

    # Case 4: Exception case (Missing GND + Invalid Value TBD)
    c4_esch = _build_esch2(
        doc_uuid="1000000000000004",
        sch_uuid="2000000000000004",
        title="P1",
        components=[
            {"id": "1444444444440001", "device": "R_0603", "footprint": "R0603", "designator": "R1", "value": "TBD", "pins": {"1": "V_IN", "2": "V_OUT"}, "x": 100, "y": 200},
            {"id": "1444444444440002", "device": "R_0603", "footprint": "R0603", "designator": "R2", "value": "10k", "pins": {"1": "V_OUT", "2": "VSS_FLOAT"}, "x": 100, "y": 100},
        ],
        wires=[
            ("3444444444440001", "V_IN", 50, 200, 100, 200),
            ("3444444444440002", "V_OUT", 100, 200, 100, 100),
        ],
    )
    c4_spec = """name: "异常用例：缺少参考地且存在无效参数 TBD"
description: "验证 Stage-1 静态防呆排雷的安全拦截与结构化修复建议。"
sources:
  - name: VIN
    node_pos: V_IN
    node_neg: GND
    source_type: DC
    dc_value: 5.0
analyses:
  op: true
requirements:
  - id: vout
    metric: "v(V_OUT)"
    analysis: op
    target: 2.5
    tolerance_pct: 5.0
    unit: "V"
tunables:
  - designator: R1
    series: E24
    min_value: 100
    max_value: 100000
"""
    cases.append(_write_case(examples / "case4_missing_gnd_exception", "case4_exception", "1000000000000004", "2000000000000004", c4_esch, c4_spec))

    # Validate every generated .esch2 with real lceda-pro format validate!
    client = EdaCliClient()
    all_ok = True
    for ef in cases:
        res = client.validate_format(ef)
        print(f"[validate] {ef.relative_to(ROOT)} -> ok={res.ok} errors={res.error_count} warnings={res.warning_count}")
        if not res.ok:
            all_ok = False
            for p in res.problems[:10]:
                print("   PROBLEM:", p)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
