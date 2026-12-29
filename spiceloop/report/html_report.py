"""Generate crisp self-contained HTML engineering reports with inline SVG waveforms."""

from __future__ import annotations

import html
import math
from pathlib import Path
from typing import Optional

from spiceloop.models import HealReport, MonteCarloSummary, SimWaveform


def _svg_ac_bode(
    base_wf: Optional[SimWaveform],
    final_wf: Optional[SimWaveform],
    target_fc: Optional[float] = None,
) -> str:
    wf = final_wf or base_wf
    if not wf or not wf.x_values or not wf.series:
        return ""
    w, h, ml, mr, mt, mb = 720, 270, 56, 24, 24, 42
    pw, ph = w - ml - mr, h - mt - mb

    all_x = list(wf.x_values)
    if base_wf and base_wf.x_values:
        all_x.extend(base_wf.x_values)
    min_lx = math.log10(max(min(all_x), 1e-3))
    max_lx = math.log10(max(max(all_x), 1e-2))

    all_y: list[float] = []
    for s in (base_wf.series.values() if base_wf else []):
        all_y.extend(s)
    for s in (final_wf.series.values() if final_wf else []):
        all_y.extend(s)
    min_y = min(all_y) - 3.0
    max_y = max(all_y) + 3.0
    if abs(max_y - min_y) < 1e-6:
        max_y += 1.0

    def sx(freq: float) -> float:
        lx = math.log10(max(freq, 1e-6))
        return ml + pw * (lx - min_lx) / max(max_lx - min_lx, 1e-6)

    def sy(db: float) -> float:
        return mt + ph * (1.0 - (db - min_y) / max(max_y - min_y, 1e-6))

    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="AC Bode Magnitude">',
        f'<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="#0f172a" stroke="#334155" rx="4"/>',
    ]
    # Grid lines (decades)
    for exp in range(int(math.floor(min_lx)), int(math.ceil(max_lx)) + 1):
        f = 10.0 ** exp
        if min_lx <= exp <= max_lx:
            x = sx(f)
            parts.append(f'<line x1="{x:.1f}" y1="{mt}" x2="{x:.1f}" y2="{mt+ph}" stroke="#1e293b" stroke-dasharray="3,3"/>')
            lbl = f"{int(f)}Hz" if f < 1000 else (f"{int(f/1000)}k" if f < 1e6 else f"{int(f/1e6)}M")
            parts.append(f'<text x="{x:.1f}" y="{mt+ph+16}" fill="#94a3b8" font-size="11" text-anchor="middle">{lbl}</text>')

    for step in range(5):
        val = min_y + (max_y - min_y) * step / 4.0
        y = sy(val)
        parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml+pw}" y2="{y:.1f}" stroke="#1e293b"/>')
        parts.append(f'<text x="{ml-8}" y="{y+4:.1f}" fill="#94a3b8" font-size="11" text-anchor="end">{val:.0f} dB</text>')

    # Target -3dB marker
    if target_fc and target_fc > 0:
        tx = sx(target_fc)
        parts.append(f'<line x1="{tx:.1f}" y1="{mt}" x2="{tx:.1f}" y2="{mt+ph}" stroke="#f59e0b" stroke-width="1.5" stroke-dasharray="5,4"/>')
        parts.append(f'<text x="{tx+4:.1f}" y="{mt+14}" fill="#fbbf24" font-size="11">Target {target_fc:.0f}Hz</text>')

    # Baseline curve (red dashed)
    if base_wf:
        for _, ys in base_wf.series.items():
            pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(base_wf.x_values, ys))
            parts.append(f'<polyline fill="none" stroke="#ef4444" stroke-width="2" stroke-dasharray="6,3" points="{pts}"/>')

    # Final healed curve (emerald solid)
    if final_wf and final_wf is not base_wf:
        for _, ys in final_wf.series.items():
            pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(final_wf.x_values, ys))
            parts.append(f'<polyline fill="none" stroke="#10b981" stroke-width="2.5" points="{pts}"/>')

    parts.append(f'<text x="{ml+pw/2:.1f}" y="{h-8}" fill="#cbd5e1" font-size="11" text-anchor="middle">Frequency (log scale)  —  <tspan fill="#ef4444">Baseline</tspan> / <tspan fill="#10b981">Healed</tspan></text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_tran(
    base_wf: Optional[SimWaveform],
    final_wf: Optional[SimWaveform],
) -> str:
    wf = final_wf or base_wf
    if not wf or not wf.x_values or not wf.series:
        return ""
    w, h, ml, mr, mt, mb = 720, 270, 56, 24, 24, 42
    pw, ph = w - ml - mr, h - mt - mb

    # Pick current series if present, else V(V_OUT), else first series
    def pick_series(wave: Optional[SimWaveform]) -> tuple[str, list[float]]:
        if not wave or not wave.series:
            return "", []
        for k, v in wave.series.items():
            if k.startswith("I("):
                return k, v
        for k, v in wave.series.items():
            if k.upper() == "V(V_OUT)":
                return k, v
        k = next(iter(wave.series))
        return k, wave.series[k]

    b_name, b_y = pick_series(base_wf)
    f_name, f_y = pick_series(final_wf)
    xs = wf.x_values
    min_x, max_x = min(xs), max(xs)
    all_y = (b_y or []) + (f_y or [])
    min_y = min(all_y) * 0.9 if min(all_y) > 0 else min(all_y) - 0.5
    max_y = max(all_y) * 1.1 if max(all_y) > 0 else max(all_y) + 0.5
    if abs(max_y - min_y) < 1e-6:
        max_y += 1.0

    def sx(xv: float) -> float:
        return ml + pw * (xv - min_x) / max(max_x - min_x, 1e-6)

    def sy(yv: float) -> float:
        return mt + ph * (1.0 - (yv - min_y) / max(max_y - min_y, 1e-6))

    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Transient Waveform">',
        f'<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="#0f172a" stroke="#334155" rx="4"/>',
    ]
    for step in range(5):
        yv = min_y + (max_y - min_y) * step / 4.0
        y = sy(yv)
        parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml+pw}" y2="{y:.1f}" stroke="#1e293b"/>')
        parts.append(f'<text x="{ml-8}" y="{y+4:.1f}" fill="#94a3b8" font-size="11" text-anchor="end">{yv:.1f}</text>')
    for step in range(5):
        xv = min_x + (max_x - min_x) * step / 4.0
        x = sx(xv)
        parts.append(f'<text x="{x:.1f}" y="{mt+ph+16}" fill="#94a3b8" font-size="11" text-anchor="middle">{xv:.2f}ms</text>')

    if base_wf and b_y:
        pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(base_wf.x_values, b_y))
        parts.append(f'<polyline fill="none" stroke="#ef4444" stroke-width="2" stroke-dasharray="6,3" points="{pts}"/>')
    if final_wf and f_y and final_wf is not base_wf:
        pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(final_wf.x_values, f_y))
        parts.append(f'<polyline fill="none" stroke="#10b981" stroke-width="2.5" points="{pts}"/>')

    label = html.escape(f_name or b_name)
    parts.append(f'<text x="{ml+pw/2:.1f}" y="{h-8}" fill="#cbd5e1" font-size="11" text-anchor="middle">{label} vs Time (ms) — <tspan fill="#ef4444">Baseline</tspan> / <tspan fill="#10b981">Healed</tspan></text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_monte_carlo(mc: MonteCarloSummary) -> str:
    if not mc.samples:
        return ""
    w, h, ml, mr, mt, mb = 720, 190, 48, 24, 24, 38
    pw, ph = w - ml - mr, h - mt - mb
    bins = 12
    lo = min(mc.samples)
    hi = max(mc.samples)
    if mc.target_min is not None:
        lo = min(lo, mc.target_min)
    if mc.target_max is not None:
        hi = max(hi, mc.target_max)
    span = max(hi - lo, 1e-6)
    counts = [0] * bins
    for s in mc.samples:
        bi = min(bins - 1, max(0, int((s - lo) / span * bins)))
        counts[bi] += 1
    max_c = max(counts) or 1
    bw = pw / bins

    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Monte Carlo Distribution">',
        f'<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="#0f172a" stroke="#334155" rx="4"/>',
    ]
    for i, cnt in enumerate(counts):
        bx = ml + i * bw + 2
        bh = ph * cnt / max_c * 0.88
        by = mt + ph - bh
        center = lo + (i + 0.5) / bins * span
        in_spec = (mc.target_min is None or center >= mc.target_min) and (
            mc.target_max is None or center <= mc.target_max
        )
        color = "#10b981" if in_spec else "#ef4444"
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(bw-4, 2):.1f}" height="{bh:.1f}" fill="{color}" opacity="0.85" rx="2"/>')

    parts.append(f'<text x="{ml}" y="{mt+ph+16}" fill="#94a3b8" font-size="11">{lo:.3g}</text>')
    parts.append(f'<text x="{ml+pw}" y="{mt+ph+16}" fill="#94a3b8" font-size="11" text-anchor="end">{hi:.3g}</text>')
    parts.append(
        f'<text x="{ml+pw/2:.1f}" y="{h-6}" fill="#cbd5e1" font-size="11" text-anchor="middle">'
        f'Monte Carlo {html.escape(mc.metric)} (N={mc.runs}, Yield={mc.yield_pct:.1f}%)</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def render_html_report(report: HealReport, out_path: str | Path) -> Path:
    dest = Path(out_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)

    status_color = "#10b981" if report.status == "PASS" else "#ef4444"
    fv_badge = (
        '<span class="badge pass">format validate: PASS</span>'
        if report.format_validate_ok is True
        else ('<span class="badge fail">format validate: FAIL</span>' if report.format_validate_ok is False else '<span class="badge muted">format validate: N/A</span>')
    )
    eng_badge = f'<span class="badge info">engine: {html.escape(report.engine or "static-only")}</span>'

    # Static findings rows
    finding_rows = []
    for f in report.static_findings:
        sev_cls = "fail" if f.severity == "ERROR" else ("warn" if f.severity == "WARNING" else "info")
        finding_rows.append(
            f"<tr><td><span class='badge {sev_cls}'>{html.escape(f.severity)}</span></td>"
            f"<td><code>{html.escape(f.rule_id)}</code></td>"
            f"<td>{html.escape(f.message)}</td>"
            f"<td>{html.escape(f.remediation)}</td></tr>"
        )
    findings_html = (
        "<table><thead><tr><th>级别</th><th>规则</th><th>问题描述</th><th>修复建议</th></tr></thead><tbody>"
        + "".join(finding_rows)
        + "</tbody></table>"
        if finding_rows
        else "<p class='muted'>第一阶段静态防呆检查全部通过，未发现隐患。</p>"
    )

    # Metrics before/after table
    metric_rows = []
    base_map = {m.requirement_id: m for m in (report.baseline.metrics if report.baseline else [])}
    final_list = (report.final.metrics if report.final else []) or (report.baseline.metrics if report.baseline else [])
    for m in final_list:
        bm = base_map.get(m.requirement_id)
        b_val = f"{bm.measured:.4g} {bm.unit}" if (bm and bm.measured is not None) else "-"
        f_val = f"{m.measured:.4g} {m.unit}" if m.measured is not None else "-"
        b_cls = "pass" if (bm and bm.passed) else "fail"
        f_cls = "pass" if m.passed else "fail"
        bounds = f"[{m.min_allowed:.4g}, {m.max_allowed:.4g}]" if (m.min_allowed is not None and m.max_allowed is not None) else (
            f"≤ {m.max_allowed:.4g}" if m.max_allowed is not None else (f"≥ {m.min_allowed:.4g}" if m.min_allowed is not None else "-")
        )
        metric_rows.append(
            f"<tr><td><code>{html.escape(m.metric)}</code></td>"
            f"<td>{html.escape(m.analysis)}</td>"
            f"<td>{html.escape(bounds)} {html.escape(m.unit)}</td>"
            f"<td><span class='badge {b_cls}'>{html.escape(b_val)}</span></td>"
            f"<td><span class='badge {f_cls}'>{html.escape(f_val)}</span></td></tr>"
        )
    metrics_html = (
        "<table><thead><tr><th>指标</th><th>分析域</th><th>目标区间</th><th>修复前 (Baseline)</th><th>修复后 (Healed)</th></tr></thead><tbody>"
        + "".join(metric_rows)
        + "</tbody></table>"
        if metric_rows
        else "<p class='muted'>未执行物理仿真指标评估。</p>"
    )

    # Power derating table
    power_rows = []
    base_pwr = {p.designator: p for p in (report.baseline.power_checks if report.baseline else [])}
    final_pwr = (report.final.power_checks if report.final else []) or []
    for p in final_pwr:
        bp = base_pwr.get(p.designator)
        b_txt = f"{bp.power_w*1000:.2f} mW ({bp.utilization_pct:.0f}%)" if bp else "-"
        f_cls = "pass" if p.passed else "fail"
        power_rows.append(
            f"<tr><td><strong>{html.escape(p.designator)}</strong></td>"
            f"<td>{html.escape(p.package)}</td>"
            f"<td>{p.rated_power_w*1000:.1f} mW / {p.derated_limit_w*1000:.1f} mW</td>"
            f"<td>{html.escape(b_txt)}</td>"
            f"<td><span class='badge {f_cls}'>{p.power_w*1000:.2f} mW ({p.utilization_pct:.0f}%)</span></td></tr>"
        )
    power_html = (
        "<table><thead><tr><th>位号</th><th>封装</th><th>额定 / 降额上限</th><th>修复前功耗</th><th>修复后功耗</th></tr></thead><tbody>"
        + "".join(power_rows)
        + "</tbody></table>"
        if power_rows
        else ""
    )

    # Patch diff table
    patch_rows = []
    for p in report.applied_patches:
        patch_rows.append(
            f"<tr><td><strong>{html.escape(p.designator)}</strong></td>"
            f"<td><code>{html.escape(p.old_value)}</code> → <code>{html.escape(p.new_value)}</code></td>"
            f"<td><code>{html.escape(p.attribute_key)}</code></td>"
            f"<td>{html.escape(p.reason)}</td></tr>"
        )
    patches_html = (
        "<table><thead><tr><th>位号</th><th>参数变更 (Diff)</th><th>属性键</th><th>根因与理由</th></tr></thead><tbody>"
        + "".join(patch_rows)
        + "</tbody></table>"
        if patch_rows
        else "<p class='muted'>无需修改原理图元件参数。</p>"
    )

    # Inline SVG plots
    charts_html = ""
    base_ac = next((w for w in (report.baseline.waveforms if report.baseline else []) if w.kind == "ac_bode"), None)
    final_ac = next((w for w in (report.final.waveforms if report.final else []) if w.kind == "ac_bode"), None)
    if base_ac or final_ac:
        fc_target = next((m.target for m in final_list if m.metric.lower().startswith("fc_hz(") and m.target), None)
        charts_html += "<h3>AC 幅频响应 (Bode 图前后对比)</h3>" + _svg_ac_bode(base_ac, final_ac, fc_target)

    base_tr = next((w for w in (report.baseline.waveforms if report.baseline else []) if w.kind == "tran"), None)
    final_tr = next((w for w in (report.final.waveforms if report.final else []) if w.kind == "tran"), None)
    if base_tr or final_tr:
        charts_html += "<h3>瞬态时域响应 (前后对比)</h3>" + _svg_tran(base_tr, final_tr)

    if report.final and report.final.monte_carlo:
        charts_html += "<h3>蒙特卡洛容差分布 (最终方案)</h3>" + _svg_monte_carlo(report.final.monte_carlo[0])

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>SpiceLoop Report — {html.escape(report.project_name)}</title>
<style>
  :root {{ --bg: #0b1120; --card: #111827; --border: #1f2937; --text: #e5e7eb; --muted: #9ca3af; }}
  body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 24px; line-height: 1.5; }}
  .container {{ max-width: 960px; margin: 0 auto; }}
  header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); padding-bottom: 16px; margin-bottom: 20px; flex-wrap: wrap; gap: 12px; }}
  h1 {{ margin: 0; font-size: 22px; }}
  h2 {{ font-size: 16px; margin: 22px 0 10px; border-left: 3px solid #38bdf8; padding-left: 10px; }}
  h3 {{ font-size: 14px; color: #cbd5e1; margin: 16px 0 8px; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
  .badges {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }}
  .badge.pass {{ background: rgba(16,185,129,0.18); color: #34d399; border: 1px solid rgba(16,185,129,0.35); }}
  .badge.fail {{ background: rgba(239,68,68,0.18); color: #f87171; border: 1px solid rgba(239,68,68,0.35); }}
  .badge.warn {{ background: rgba(245,158,11,0.18); color: #fbbf24; border: 1px solid rgba(245,158,11,0.35); }}
  .badge.info {{ background: rgba(56,189,248,0.16); color: #7dd3fc; border: 1px solid rgba(56,189,248,0.3); }}
  .badge.muted {{ background: #1f2937; color: #9ca3af; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }}
  th {{ color: #94a3b8; font-weight: 600; background: #0f172a; }}
  code {{ background: #1e293b; padding: 1px 5px; border-radius: 4px; font-family: ui-monospace, Consolas, monospace; font-size: 12px; }}
  pre {{ background: #0f172a; border: 1px solid var(--border); padding: 10px 12px; border-radius: 6px; overflow-x: auto; font-size: 12px; }}
  .chart-svg {{ width: 100%; height: auto; display: block; margin-bottom: 12px; }}
  .status-pill {{ font-size: 16px; font-weight: 700; color: {status_color}; }}
  .muted {{ color: var(--muted); font-size: 13px; }}
</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>SpiceLoop 物理仿真与自愈报告 — {html.escape(report.project_name)}</h1>
      <div class="muted">规格：{html.escape(report.spec_name)} · Provider：<code>{html.escape(report.provider)}</code> · 迭代：{len(report.iterations)} 轮 · 耗时：{report.total_duration_ms} ms</div>
    </div>
    <div class="badges">
      <span class="status-pill">{html.escape(report.status)}</span>
      {eng_badge}
      {fv_badge}
    </div>
  </header>

  <div class="card">
    <h2>1. 物理指标对比 (Baseline → Healed)</h2>
    {metrics_html}
  </div>

  {f'<div class="card"><h2>2. 仿真波形与容差分布</h2>{charts_html}</div>' if charts_html else ''}

  {f'<div class="card"><h2>3. 封装功率与热降额检查</h2>{power_html}</div>' if power_html else ''}

  <div class="card">
    <h2>4. 原理图原地修改清单 (.esch2 Diff)</h2>
    {patches_html}
  </div>

  <div class="card">
    <h2>5. 第一阶段静态防呆排雷</h2>
    {findings_html}
  </div>

  <div class="card">
    <h2>6. 可复现命令</h2>
    <pre>{html.escape(report.repro_command)}</pre>
  </div>
</div>
</body>
</html>
"""
    dest.write_text(html_doc, encoding="utf-8")
    return dest
