"""Stage-1 static electrical pre-flight guard checks before SPICE simulation."""

from __future__ import annotations

from spiceloop.eda.eprj3_parser import parse_eng_value
from spiceloop.models import CircuitGraph, DesignSpec, StaticFinding

GND_NAMES = frozenset({"GND", "0", "AGND", "DGND", "PGND", "VSS"})


def _is_gnd(net: str) -> bool:
    return net.strip().upper() in GND_NAMES


def run_static_guard(graph: CircuitGraph, spec: DesignSpec | None = None) -> list[StaticFinding]:
    """Run deterministic Stage-1 electrical sanity & anti-pitfall checks."""
    findings: list[StaticFinding] = []

    all_nets = {n.name.upper(): n for n in graph.nets}
    net_flags_upper = {str(f).upper() for f in (graph.metadata.get("net_flags") or [])}

    # 1. MISSING_GND
    has_gnd = any(k in GND_NAMES for k in all_nets) or any(f in GND_NAMES for f in net_flags_upper)
    if not has_gnd:
        findings.append(
            StaticFinding(
                rule_id="MISSING_GND",
                severity="ERROR",
                message="电路中缺少参考地节点（GND / 0），SPICE 求解矩阵奇异无法执行物理仿真。",
                nets=sorted(all_nets.keys()),
                remediation="请在原理图中放置 GND 网络符号并连接电源负极与参考地引脚。",
            )
        )

    # 2. INVALID_VALUE on passive components
    for c in graph.components:
        if c.comp_type in ("R", "C", "L"):
            val = parse_eng_value(c.value)
            if val is None:
                findings.append(
                    StaticFinding(
                        rule_id="INVALID_VALUE",
                        severity="ERROR",
                        message=f"元件 {c.designator} 的参数值 '{c.value}' 无效、为空或为占位符（如 TBD/NC）。",
                        components=[c.designator],
                        remediation=f"请为 {c.designator} 指定合法的工程数值（例如 10k、100nF、10uH）。",
                    )
                )

    # 3. FLOATING_NODE (single-pin nets excluding test/source ports)
    source_nodes = set()
    if spec:
        for s in spec.sources:
            source_nodes.add(s.node_pos.upper())
            source_nodes.add(s.node_neg.upper())

    for n in graph.nets:
        nu = n.name.upper()
        if nu in GND_NAMES or nu in source_nodes:
            continue
        if len(n.connections) == 1:
            des, pin = n.connections[0]
            findings.append(
                StaticFinding(
                    rule_id="FLOATING_NODE",
                    severity="WARNING",
                    message=f"网络 '{n.name}' 仅连接了 1 个引脚 ({des}.{pin})，存在浮空/悬空风险。",
                    components=[des],
                    nets=[n.name],
                    remediation=f"检查 {des} 第 {pin} 脚是否漏连导线，或确认该网络为预留测试点。",
                )
            )

    # 4. LED_NO_CURRENT_LIMIT
    for c in graph.components:
        if c.comp_type != "LED":
            continue
        led_nets = {p.net.upper() for p in c.pins if p.net}
        if not led_nets:
            continue
        has_power = any(
            k.startswith("VCC") or k.startswith("VDD") or k in ("5V", "3V3", "3.3V", "12V", "VBAT")
            for k in led_nets
        )
        has_gnd_or_sw = any(_is_gnd(k) for k in led_nets)
        # Check whether any resistor touches either LED net
        touches_r = any(
            r.comp_type == "R" and any(p.net.upper() in led_nets for p in r.pins if p.net)
            for r in graph.components
        )
        if has_power and has_gnd_or_sw and not touches_r:
            findings.append(
                StaticFinding(
                    rule_id="LED_NO_CURRENT_LIMIT",
                    severity="WARNING",
                    message=f"LED {c.designator} 直接跨接在电源与地之间且未检测到串联限流电阻，上电极易烧毁。",
                    components=[c.designator],
                    nets=sorted(led_nets),
                    remediation=f"在 {c.designator} 阳极或阴极串联限流电阻（5V 红光 LED 建议 270Ω~330Ω）。",
                )
            )

    # 5. TYPEC_MISSING_CC_PULLDOWN
    has_typec = any(
        c.comp_type == "J" and any(k in (c.properties.get("DeviceName", "") + " " + c.value).upper() for k in ("TYPE-C", "TYPEC", "USB-C", "USBC"))
        for c in graph.components
    )
    cc_nets = [k for k in all_nets if k in ("CC1", "CC2", "USB_CC1", "USB_CC2")]
    if has_typec or cc_nets:
        for cc in (cc_nets or ["CC1", "CC2"]):
            if cc not in all_nets:
                continue
            has_pulldown = False
            for r in graph.components:
                if r.comp_type != "R":
                    continue
                rnets = {p.net.upper() for p in r.pins if p.net}
                if cc in rnets and any(_is_gnd(x) for x in rnets):
                    rv = parse_eng_value(r.value)
                    if rv and 4000 <= rv <= 6200:
                        has_pulldown = True
                        break
            if not has_pulldown:
                findings.append(
                    StaticFinding(
                        rule_id="TYPEC_MISSING_CC_PULLDOWN",
                        severity="WARNING",
                        message=f"检测到 Type-C 引脚网络 {cc} 缺少 5.1kΩ 对地（GND）下拉电阻，C-to-C 线材可能无法供电。",
                        nets=[cc],
                        remediation=f"在 {cc} 与 GND 之间添加一颗 5.1kΩ ±1% 下拉电阻。",
                    )
                )

    # 6. I2C_MISSING_PULLUP
    for i2c_net in ("SDA", "SCL", "I2C_SDA", "I2C_SCL"):
        if i2c_net not in all_nets:
            continue
        has_pullup = False
        for r in graph.components:
            if r.comp_type != "R":
                continue
            rnets = {p.net.upper() for p in r.pins if p.net}
            if i2c_net in rnets and any(
                x.startswith("VCC") or x.startswith("VDD") or x in ("3V3", "3.3V", "5V")
                for x in rnets
            ):
                has_pullup = True
                break
        if not has_pullup:
            findings.append(
                StaticFinding(
                    rule_id="I2C_MISSING_PULLUP",
                    severity="WARNING",
                    message=f"检测到 I2C 总线网络 {i2c_net} 缺少上拉电阻至电源轨。",
                    nets=[i2c_net],
                    remediation=f"在 {i2c_net} 与 3V3/VCC 之间添加 2.2kΩ~10kΩ 上拉电阻（常用 4.7kΩ）。",
                )
            )

    # 7. POWER_DECOUPLING_WARNING
    has_ic = any(c.comp_type == "U" for c in graph.components)
    if has_ic:
        has_cap = any(
            c.comp_type == "C"
            and any(_is_gnd(p.net) for p in c.pins if p.net)
            and any(
                p.net.upper().startswith(("VCC", "VDD", "3V3", "5V", "12V"))
                for p in c.pins
                if p.net
            )
            for c in graph.components
        )
        if not has_cap:
            findings.append(
                StaticFinding(
                    rule_id="POWER_DECOUPLING_WARNING",
                    severity="INFO",
                    message="检测到 IC 芯片但未在电源轨与 GND 间发现退耦电容（如 100nF）。",
                    remediation="建议在每颗 IC 电源引脚就近放置一颗 100nF 陶瓷退耦电容至 GND。",
                )
            )

    return findings


def has_fatal_static_errors(findings: list[StaticFinding]) -> bool:
    return any(f.severity == "ERROR" for f in findings)
