"""Unified provider adapter for 12 global LLM vendors plus deterministic physics-guided solver."""

from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

from spiceloop.eda.eprj3_parser import format_eng_value, parse_eng_value
from spiceloop.models import CircuitGraph, DesignSpec, PatchAction, SensitivityItem, SimResult
from spiceloop.spice.evaluator import snap_to_series


@dataclass
class VendorConfig:
    name: str
    display_name: str
    protocol: str  # "openai" | "anthropic" | "gemini"
    base_url: str
    default_model: str
    api_key_env: str


VENDOR_REGISTRY: dict[str, VendorConfig] = {
    "deepseek": VendorConfig(
        "deepseek", "DeepSeek", "openai", "https://api.deepseek.com/v1", "deepseek-chat", "DEEPSEEK_API_KEY"
    ),
    "qwen": VendorConfig(
        "qwen", "Alibaba Qwen (DashScope)", "openai",
        "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus", "DASHSCOPE_API_KEY"
    ),
    "zhipu": VendorConfig(
        "zhipu", "Zhipu GLM", "openai", "https://open.bigmodel.cn/api/paas/v4", "glm-4-plus", "ZHIPU_API_KEY"
    ),
    "moonshot": VendorConfig(
        "moonshot", "Moonshot Kimi", "openai", "https://api.moonshot.cn/v1", "moonshot-v1-8k", "MOONSHOT_API_KEY"
    ),
    "volcengine": VendorConfig(
        "volcengine", "Volcengine Doubao", "openai",
        "https://ark.cn-beijing.volces.com/api/v3", "doubao-1-5-pro-32k", "ARK_API_KEY"
    ),
    "minimax": VendorConfig(
        "minimax", "MiniMax", "openai", "https://api.minimax.chat/v1", "MiniMax-Text-01", "MINIMAX_API_KEY"
    ),
    "siliconflow": VendorConfig(
        "siliconflow", "SiliconFlow", "openai",
        "https://api.siliconflow.cn/v1", "deepseek-ai/DeepSeek-V3", "SILICONFLOW_API_KEY"
    ),
    "openai": VendorConfig(
        "openai", "OpenAI", "openai", "https://api.openai.com/v1", "gpt-4o-mini", "OPENAI_API_KEY"
    ),
    "anthropic": VendorConfig(
        "anthropic", "Anthropic Claude", "anthropic",
        "https://api.anthropic.com/v1", "claude-3-5-sonnet-20241022", "ANTHROPIC_API_KEY"
    ),
    "gemini": VendorConfig(
        "gemini", "Google Gemini", "gemini",
        "https://generativelanguage.googleapis.com/v1beta", "gemini-2.5-flash", "GEMINI_API_KEY"
    ),
    "grok": VendorConfig(
        "grok", "xAI Grok", "openai", "https://api.x.ai/v1", "grok-2-latest", "XAI_API_KEY"
    ),
    "ollama": VendorConfig(
        "ollama", "Ollama (Local)", "openai",
        os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1"), "qwen2.5:7b", "OLLAMA_API_KEY"
    ),
}


@dataclass
class AgentProposal:
    root_cause: str
    patches: list[PatchAction] = field(default_factory=list)
    latency_ms: int = 0
    tokens: dict[str, int] = field(default_factory=dict)
    raw_response: str = ""


def _build_prompt(
    graph: CircuitGraph,
    spec: DesignSpec,
    sim_result: SimResult,
    sensitivities: list[SensitivityItem],
) -> str:
    payload = {
        "project": graph.project_name,
        "components": [
            {
                "des": c.designator,
                "t": c.comp_type,
                "val": c.value,
                "p_max": c.rated_power_w,
                "pins": {p.pin_number: p.net for p in c.pins},
            }
            for c in graph.components
        ],
        "fail": [
            {"id": m.requirement_id, "m": m.metric, "meas": m.measured, "min": m.min_allowed, "max": m.max_allowed, "tgt": m.target}
            for m in sim_result.metrics
            if not m.passed
        ],
        "pwr": [
            {"des": p.designator, "w": round(p.power_w, 5), "lim": round(p.derated_limit_w, 4), "ok": p.passed}
            for p in sim_result.power_checks
        ],
        "sens": [
            {"des": s.designator, "m": s.metric, "elast": s.normalized_sensitivity}
            for s in sensitivities[:6]
        ],
        "tunable": [
            {"des": t.designator, "series": t.series, "min": t.min_value, "max": t.max_value}
            for t in spec.tunables
        ],
    }
    return (
        "SpiceLoop analog optimizer for JLCEDA .eprj3. Real ngspice results below.\n"
        "Rules: 1) Respect 70% derated power limit. 2) Center target tightly for MC yield>=95%. "
        '3) Format values compactly ("24k","9.1k","1.6k","270"). 4) Keep root_cause under 40 chars. '
        "Reply ONLY compact JSON:\n"
        '{"root_cause":"<zh>","patches":[{"designator":"R1","new_value":"10k","reason":"<zh>"}]}\n'
        f"Data:{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}"
    )


def _extract_json_block(text: str) -> dict[str, Any]:
    s = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL | re.IGNORECASE).strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s, re.DOTALL)
    if m:
        s = m.group(1)
    else:
        start = s.find("{")
        end = s.rfind("}")
        if start != -1 and end > start:
            s = s[start : end + 1]
    return json.loads(s)


def _propose_physics_guided(
    graph: CircuitGraph,
    spec: DesignSpec,
    sim_result: SimResult,
    sensitivities: list[SensitivityItem],
) -> AgentProposal:
    """Deterministic closed-form + sensitivity-guided optimizer (0 API keys required)."""
    t0 = time.perf_counter()
    tunable_map = {t.designator.upper(): t for t in spec.tunables}
    patches: list[PatchAction] = []
    reasons: list[str] = []

    failing_metrics = [m for m in sim_result.metrics if not m.passed]
    failing_powers = [p for p in sim_result.power_checks if not p.passed]

    def _add_patch(des: str, target_val: float, reason: str) -> None:
        comp = graph.get_component(des)
        if not comp:
            return
        tun = tunable_map.get(des.upper())
        if tun:
            target_val = max(tun.min_value, min(tun.max_value, target_val))
            snapped = snap_to_series(target_val, tun.series)
            unit = tun.unit
        else:
            snapped = snap_to_series(target_val, "E24")
            unit = ""
        new_str = format_eng_value(snapped, unit=unit)
        cur_val = parse_eng_value(comp.value)
        if cur_val and abs(snapped - cur_val) / max(cur_val, 1e-12) < 1e-3:
            return
        # Deduplicate per designator (keep latest)
        patches[:] = [p for p in patches if p.designator.upper() != des.upper()]
        patches.append(
            PatchAction(
                designator=comp.designator,
                old_value=comp.value,
                new_value=new_str,
                attribute_key=comp.value_attr_key or "Value",
                reason=reason,
                source_file=comp.source_file,
            )
        )

    # Heuristic 1: AC cutoff frequency mismatch (fc = 1 / (2*pi*R*C))
    for m in failing_metrics:
        if m.metric.lower().startswith("fc_hz(") and m.measured and m.target:
            ratio = m.measured / m.target  # fc scales as 1/R
            # Find highest sensitivity resistor/cap
            sens_cands = [s for s in sensitivities if s.metric.lower() == m.metric.lower() and s.designator.upper() in tunable_map]
            target_des = sens_cands[0].designator if sens_cands else next(
                (t.designator for t in spec.tunables if graph.get_component(t.designator) and graph.get_component(t.designator).comp_type == "R"),
                None,
            )
            if target_des:
                comp = graph.get_component(target_des)
                cur_v = parse_eng_value(comp.value) if comp else None
                if cur_v:
                    # fc ~ 1/(R*C) -> scale R by fc_measured / fc_target
                    new_v = cur_v * ratio
                    reasons.append(
                        f"截止频率偏差：实测 {m.measured:.1f}Hz vs 目标 {m.target:.1f}Hz，按反比灵敏度调整 {target_des}。"
                    )
                    _add_patch(
                        target_des,
                        new_v,
                        f"根据 fc ∝ 1/(R·C)，将 {target_des} 从 {comp.value} 调整至目标截止频率附近的标准值。",
                    )

    # Heuristic 1b: Oscillator frequency mismatch (e.g. NE555 astable freq_hz(V_OUT))
    if not patches:
        for m in failing_metrics:
            ml = m.metric.lower()
            if ml.startswith("freq_hz(") and m.measured and m.target:
                ratio = m.measured / m.target  # f ~ 1 / ((R1 + 2*R2)*C) or 1/(R*C)
                is_555 = any(
                    c.comp_type == "U" and "555" in (c.spice_model + " " + c.value + " " + c.properties.get("DeviceName", "")).upper()
                    for c in graph.components
                )
                target_des = next(
                    (s.designator for s in sensitivities if s.metric.lower() == ml and s.designator.upper() in tunable_map),
                    next((t.designator for t in spec.tunables), None),
                )
                if target_des:
                    comp = graph.get_component(target_des)
                    cur_v = parse_eng_value(comp.value) if comp else None
                    if cur_v:
                        if is_555:
                            # f = 1.44 / ((R1 + 2*R2)*C); find fixed R1 if present
                            other_r = next(
                                (parse_eng_value(c.value) for c in graph.components if c.comp_type == "R" and c.designator.upper() != target_des.upper()),
                                None,
                            )
                            if other_r:
                                new_v = ((other_r + 2.0 * cur_v) * ratio - other_r) / 2.0
                            else:
                                new_v = cur_v * ratio
                        else:
                            new_v = cur_v * ratio
                        reasons.append(
                            f"振荡频率偏差：实测 {m.measured:.2f}Hz vs 目标 {m.target:.2f}Hz，按反比关系调整定时电阻 {target_des}。"
                        )
                        _add_patch(
                            target_des,
                            new_v,
                            f"依据 NE555/RC 定时关系，将 {target_des} 调优至目标频率 {m.target:.1f}Hz 附近的标准 E24 阻值。",
                        )
                        break

    # Heuristic 1c: Op-Amp non-inverting gain / rail clipping (e.g. LM358)
    has_opamp = any(
        c.comp_type == "U" and "358" in (c.spice_model + " " + c.value + " " + c.properties.get("DeviceName", "")).upper()
        for c in graph.components
    )
    if not patches and has_opamp:
        v_fail_oa = next(
            (m for m in failing_metrics if m.metric.lower().startswith("v(") and m.measured is not None and m.target is not None),
            None,
        )
        r_tunables = [t for t in spec.tunables if graph.get_component(t.designator) and graph.get_component(t.designator).comp_type == "R"]
        if v_fail_oa and v_fail_oa.target and len(r_tunables) >= 2:
            opamp_comp = next(
                c for c in graph.components
                if c.comp_type == "U" and "358" in (c.spice_model + " " + c.value + " " + c.properties.get("DeviceName", "")).upper()
            )
            inp_pin = next((p.net for p in opamp_comp.pins if p.pin_number == "3"), "V_IN")
            v_in = sim_result.node_voltages.get(inp_pin.upper(), 0.5)
            if v_in > 1e-4:
                desired_gain = v_fail_oa.target / v_in
                desired_rf_rg = max(0.05, desired_gain - 1.0)
                from spiceloop.spice.evaluator import E12_MANTISSAS, E24_MANTISSAS

                t_rf, t_rg = r_tunables[0], r_tunables[1]
                m_rg = E12_MANTISSAS if t_rg.series == "E12" else E24_MANTISSAS
                best_oa: Optional[tuple[float, float, float]] = None
                for exp in range(int(math.floor(math.log10(max(t_rg.min_value, 1e4)))), int(math.floor(math.log10(t_rg.max_value))) + 1):
                    for mr in m_rg:
                        rg_cand = mr * (10.0 ** exp)
                        if rg_cand < t_rg.min_value or rg_cand > t_rg.max_value:
                            continue
                        rf_ideal = rg_cand * desired_rf_rg
                        if rf_ideal < t_rf.min_value or rf_ideal > t_rf.max_value:
                            continue
                        rf_cand = snap_to_series(rf_ideal, t_rf.series)
                        if rf_cand < t_rf.min_value or rf_cand > t_rf.max_value:
                            continue
                        v_est = v_in * (1.0 + rf_cand / rg_cand)
                        err = abs(v_est - v_fail_oa.target) / max(v_fail_oa.target, 1e-9)
                        if best_oa is None or err < best_oa[0]:
                            best_oa = (err, rf_cand, rg_cand)
                if best_oa is not None:
                    best_err, rf_t, rg_t = best_oa
                    v_pred = v_in * (1.0 + rf_t / rg_t)
                    reasons.append(
                        f"运放同相放大输出异常（实测 {v_fail_oa.measured:.3f}V，可能发生单电源轨削波饱和），"
                        f"需将闭环增益调整为 Av={desired_gain:.2f}x（匹配 E24 预测输出 {v_pred:.3f}V，误差 {best_err*100:.2f}%）。"
                    )
                    _add_patch(t_rf.designator, rf_t, f"调整反馈电阻使 Av = 1 + Rf/Rg ≈ {desired_gain:.2f}x，消除削波饱和。")
                    _add_patch(t_rg.designator, rg_t, "配合反馈电阻居中对齐目标输出并提升蒙特卡洛良率。")

    # Heuristic 2: DC voltage divider + thermal derating overload (or low MC yield re-centering)
    v_fail = next(
        (m for m in failing_metrics if m.metric.lower().startswith("v(") and m.measured is not None and m.target is not None),
        None,
    )
    v_any = v_fail or next(
        (m for m in sim_result.metrics if m.metric.lower().startswith("v(") and m.measured is not None and m.target is not None),
        None,
    )
    mc_fail = any(m.metric.lower() == "mc_yield_pct" for m in failing_metrics)
    if (failing_powers or mc_fail) and not patches:
        r_tunables = [t for t in spec.tunables if graph.get_component(t.designator) and graph.get_component(t.designator).comp_type == "R"]
        if len(r_tunables) >= 2 and v_any and v_any.target:
            # Find supply voltage magnitude (highest node voltage)
            v_in = max(sim_result.node_voltages.values()) if sim_result.node_voltages else v_any.target * 3.0
            desired_ratio = max(0.01, min(0.95, v_any.target / max(v_in, 1e-6)))
            # Determine minimum total resistance needed for <= 40% of derated limit
            min_r1 = 4700.0
            if failing_powers:
                worst_ratio = max(p.power_w / max(p.derated_limit_w * 0.40, 1e-9) for p in failing_powers)
                r1_comp = graph.get_component(r_tunables[0].designator)
                r1_cur = parse_eng_value(r1_comp.value) if r1_comp else 100.0
                min_r1 = max(min_r1, r1_cur * max(10.0, worst_ratio * 2.0))
            # Search E24 pairs to maximize centering accuracy around target voltage
            from spiceloop.spice.evaluator import E12_MANTISSAS, E24_MANTISSAS

            t1, t2 = r_tunables[0], r_tunables[1]
            m1_list = E12_MANTISSAS if t1.series == "E12" else E24_MANTISSAS
            m2_list = E12_MANTISSAS if t2.series == "E12" else E24_MANTISSAS
            best_pair: Optional[tuple[float, float, float]] = None
            min_exp = int(math.floor(math.log10(max(min_r1, t1.min_value))))
            max_exp = min(int(math.floor(math.log10(t1.max_value))), min_exp + 2)
            for exp in range(min_exp, max_exp + 1):
                for m1 in m1_list:
                    r1_cand = m1 * (10.0 ** exp)
                    if r1_cand < max(min_r1, t1.min_value) or r1_cand > t1.max_value:
                        continue
                    r2_ideal = r1_cand * desired_ratio / (1.0 - desired_ratio)
                    if r2_ideal < t2.min_value or r2_ideal > t2.max_value:
                        continue
                    r2_cand = snap_to_series(r2_ideal, t2.series)
                    if r2_cand < t2.min_value or r2_cand > t2.max_value:
                        continue
                    v_est = v_in * (r2_cand / (r1_cand + r2_cand))
                    err = abs(v_est - v_any.target) / max(v_any.target, 1e-9)
                    if best_pair is None or err < best_pair[0]:
                        best_pair = (err, r1_cand, r2_cand)
            if best_pair is not None:
                best_err, r1_target, r2_target = best_pair
                v_pred = v_in * (r2_target / (r1_target + r2_target))
                if failing_powers:
                    reasons.append(
                        f"检测到电阻过功率（最高利用率为 {max(p.utilization_pct for p in failing_powers):.0f}%）"
                        f"且输出电压实测 {v_any.measured:.3f}V 偏离目标 {v_any.target:.3f}V；搜索最优 E24 分压组合居中对齐（预测 {v_pred:.3f}V，误差 {best_err*100:.2f}%）。"
                    )
                else:
                    reasons.append(
                        f"蒙特卡洛容差良率不足（当前 {v_any.measured:.3f}V 靠近规格边界）；重新搜索最居中 E24 分压组合（预测 {v_pred:.3f}V，误差 {best_err*100:.2f}%）。"
                    )
                _add_patch(
                    t1.designator,
                    r1_target,
                    "抬升阻值降低 0603 封装功耗并优化分压中心度。",
                )
                _add_patch(
                    t2.designator,
                    r2_target,
                    f"匹配目标分压比 V_OUT={v_any.target:.2f}V（预测 {v_pred:.3f}V），提升蒙特卡洛良率。",
                )
        elif failing_powers:
            # Single power-overloaded resistor (e.g. LED current limiter)
            p_bad = failing_powers[0]
            comp = graph.get_component(p_bad.designator)
            cur_v = parse_eng_value(comp.value) if comp else None
            worst_ratio = max(p.power_w / max(p.derated_limit_w * 0.45, 1e-9) for p in failing_powers)
            if cur_v:
                new_v = cur_v * max(2.0, math.sqrt(worst_ratio) * 1.6)
                reasons.append(f"{p_bad.designator} 功耗 {p_bad.power_w*1000:.1f}mW 超出降额上限。")
                _add_patch(p_bad.designator, new_v, "增大限流电阻以满足封装降额功率要求。")

    # Heuristic 3: LED / load over-current or under-current (TRAN or OP)
    if not patches:
        for m in failing_metrics:
            ml = m.metric.lower()
            if (ml.startswith("i(") or ml.startswith("i_max(") or ml.startswith("i_avg(")) and m.measured:
                target_i = m.target
                if target_i is None:
                    if m.min_allowed is not None and m.max_allowed is not None:
                        target_i = 0.5 * (m.min_allowed + m.max_allowed)
                    elif m.max_allowed is not None:
                        target_i = 0.6 * m.max_allowed
                    elif m.min_allowed is not None:
                        target_i = 1.4 * m.min_allowed
                if not target_i:
                    continue
                target_des = next(
                    (s.designator for s in sensitivities if s.designator.upper() in tunable_map),
                    next((t.designator for t in spec.tunables), None),
                )
                if target_des:
                    comp = graph.get_component(target_des)
                    cur_v = parse_eng_value(comp.value) if comp else None
                    if cur_v:
                        # I ~ (V_supply - Vf) / R -> R_new ~ R_cur * (I_meas / I_target)
                        new_v = cur_v * (m.measured / target_i)
                        reasons.append(
                            f"支路电流越限：实测 {m.measured*1000:.2f}mA，目标约 {target_i*1000:.2f}mA，调整限流电阻 {target_des}。"
                        )
                        _add_patch(
                            target_des,
                            new_v,
                            f"将回路电流收敛至目标 {target_i*1000:.1f}mA（并满足 0603 热降额）。",
                        )
                        break

    # Heuristic 4: Voltage mismatch without power overload (sensitivity step)
    if not patches and v_fail and v_fail.measured and v_fail.target:
        sens_cands = [s for s in sensitivities if s.metric.lower() == v_fail.metric.lower() and s.designator.upper() in tunable_map]
        if sens_cands:
            best = sens_cands[0]
            comp = graph.get_component(best.designator)
            cur_v = parse_eng_value(comp.value) if comp else None
            if cur_v and abs(best.normalized_sensitivity) > 1e-4:
                rel_err = (v_fail.target - v_fail.measured) / v_fail.measured
                step = max(-0.8, min(5.0, rel_err / best.normalized_sensitivity))
                new_v = cur_v * (1.0 + step)
                reasons.append(
                    f"根据数值灵敏度 ({best.designator}→{v_fail.metric}: {best.normalized_sensitivity:+.2f}) 调整 {best.designator}。"
                )
                _add_patch(best.designator, new_v, "沿灵敏度梯度方向修正输出电压偏差。")

    elapsed = int((time.perf_counter() - t0) * 1000)
    return AgentProposal(
        root_cause=" ".join(reasons) if reasons else "未找到需调整的可调参数，维持当前值。",
        patches=patches,
        latency_ms=elapsed,
        tokens={"prompt_tokens": 0, "completion_tokens": 0},
    )


def _normalize_relay_url(raw: str) -> str:
    url = raw.strip().rstrip("/")
    if not url.endswith("/v1") and "/v1/" not in url:
        url += "/v1"
    return url


def _sanitize_error_text(text: str, api_key: str) -> str:
    out = (text or "").strip()
    if api_key and api_key in out:
        out = out.replace(api_key, "<REDACTED>")
    return out[:400]


def resolve_effective_vendor(provider: str, model: Optional[str] = None) -> tuple[VendorConfig, str, str]:
    """Resolve effective VendorConfig, model name, and API key (supporting SPICELOOP_API_BASE/KEY relay)."""
    prov = provider.strip().lower()
    if prov not in VENDOR_REGISTRY:
        raise ValueError(
            f"Unknown provider '{provider}'. Supported: physics-guided, {', '.join(VENDOR_REGISTRY)}"
        )
    base_vendor = VENDOR_REGISTRY[prov]
    chosen_model = model or base_vendor.default_model

    relay_base = os.environ.get("SPICELOOP_API_BASE", "").strip()
    vendor_base = os.environ.get(f"{prov.upper()}_BASE_URL", "").strip()
    api_key = (
        os.environ.get(base_vendor.api_key_env, "").strip()
        or os.environ.get("SPICELOOP_API_KEY", "").strip()
    )

    effective_base = vendor_base or relay_base
    if effective_base:
        vendor = VendorConfig(
            name=base_vendor.name,
            display_name=base_vendor.display_name,
            protocol="openai",
            base_url=_normalize_relay_url(effective_base),
            default_model=chosen_model,
            api_key_env=base_vendor.api_key_env,
        )
    else:
        vendor = base_vendor
    return vendor, chosen_model, api_key


_NO_TEMP_PREFIXES = ("kimi-k3", "o1", "o3", "glm-5", "minimax", "deepseek-v4", "deepseek-r")


def _call_llm_vendor(
    vendor: VendorConfig,
    model: str,
    api_key: str,
    prompt: str,
    timeout: float = 90.0,
) -> tuple[str, dict[str, int]]:
    headers = {"Content-Type": "application/json"}
    try:
        if vendor.protocol == "openai":
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            url = f"{vendor.base_url.rstrip('/')}/chat/completions"
            body: dict[str, Any] = {
                "model": model,
                "messages": [
                    {"role": "system", "content": "Output strictly valid JSON only."},
                    {"role": "user", "content": prompt},
                ],
            }
            if not any(p in model.lower() for p in _NO_TEMP_PREFIXES):
                body["temperature"] = 0.1
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, headers=headers, json=body)
                if resp.status_code == 400 and "temperature" in body and "temperature" in resp.text.lower():
                    body.pop("temperature", None)
                    resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                data = resp.json()
            msg = data["choices"][0]["message"]
            text = msg.get("content") or ""
            if not text.strip() and msg.get("reasoning_content"):
                raise RuntimeError(
                    f"Model {model} returned empty content (reasoning only); likely hit token limit."
                )
            usage = data.get("usage") or {}
            return text, {
                "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                "completion_tokens": int(usage.get("completion_tokens", 0)),
            }

        if vendor.protocol == "anthropic":
            headers["x-api-key"] = api_key
            headers["anthropic-version"] = "2023-06-01"
            url = f"{vendor.base_url.rstrip('/')}/messages"
            body = {
                "model": model,
                "max_tokens": 1024,
                "temperature": 0.1,
                "messages": [{"role": "user", "content": prompt}],
            }
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                data = resp.json()
            text = "".join(blk.get("text", "") for blk in data.get("content", []))
            usage = data.get("usage") or {}
            return text, {
                "prompt_tokens": int(usage.get("input_tokens", 0)),
                "completion_tokens": int(usage.get("output_tokens", 0)),
            }

        if vendor.protocol == "gemini":
            url = f"{vendor.base_url.rstrip('/')}/models/{model}:generateContent?key={api_key}"
            body = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
            }
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            usage = data.get("usageMetadata") or {}
            return text, {
                "prompt_tokens": int(usage.get("promptTokenCount", 0)),
                "completion_tokens": int(usage.get("candidatesTokenCount", 0)),
            }
    except httpx.HTTPStatusError as exc:
        detail = _sanitize_error_text(exc.response.text, api_key)
        raise RuntimeError(
            f"HTTP {exc.response.status_code} from {vendor.base_url} (model={model}): {detail}"
        ) from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(
            f"Network error calling {vendor.base_url} (model={model}): {_sanitize_error_text(str(exc), api_key)}"
        ) from exc

    raise ValueError(f"Unsupported protocol: {vendor.protocol}")


def propose_patches(
    provider: str,
    model: Optional[str],
    graph: CircuitGraph,
    spec: DesignSpec,
    sim_result: SimResult,
    sensitivities: list[SensitivityItem],
) -> AgentProposal:
    """Ask either the deterministic physics-guided solver or one of 12 LLM vendors for patches."""
    prov = provider.strip().lower()
    if prov in ("physics-guided", "physics", "local", "deterministic"):
        return _propose_physics_guided(graph, spec, sim_result, sensitivities)

    vendor, chosen_model, api_key = resolve_effective_vendor(prov, model)
    if prov != "ollama" and not api_key:
        raise RuntimeError(
            f"Provider '{prov}' requires environment variable {vendor.api_key_env} or SPICELOOP_API_KEY."
        )

    prompt = _build_prompt(graph, spec, sim_result, sensitivities)
    t0 = time.perf_counter()
    raw_text, tokens = _call_llm_vendor(vendor, chosen_model, api_key, prompt)
    latency_ms = int((time.perf_counter() - t0) * 1000)

    parsed = _extract_json_block(raw_text)
    root_cause = str(parsed.get("root_cause") or "")
    patches: list[PatchAction] = []
    for item in parsed.get("patches") or []:
        des = str(item.get("designator") or "").strip()
        new_val = str(item.get("new_value") or "").strip()
        comp = graph.get_component(des)
        if not comp or not new_val:
            continue
        patches.append(
            PatchAction(
                designator=comp.designator,
                old_value=comp.value,
                new_value=new_val,
                attribute_key=comp.value_attr_key or "Value",
                reason=str(item.get("reason") or ""),
                source_file=comp.source_file,
            )
        )
    return AgentProposal(
        root_cause=root_cause,
        patches=patches,
        latency_ms=latency_ms,
        tokens=tokens,
        raw_response=raw_text,
    )
