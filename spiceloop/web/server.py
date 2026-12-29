"""Stdlib ThreadingHTTPServer Web dashboard for SpiceLoop (`spiceloop ui`)."""

from __future__ import annotations

import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import yaml

from spiceloop.agent.loop import run_analyze, run_heal_loop
from spiceloop.agent.providers import VENDOR_REGISTRY
from spiceloop.eda.detector import detect_eda
from spiceloop.report.html_report import render_html_report
from spiceloop.spice.ngspice_runner import find_ngspice, get_ngspice_version

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>SpiceLoop — JLCEDA Pro SPICE 物理仿真自愈工作台</title>
<style>
  :root { --bg:#090f1d; --panel:#111827; --border:#1f2937; --text:#e5e7eb; --muted:#9ca3af; --accent:#38bdf8; --ok:#10b981; --bad:#ef4444; --warn:#f59e0b; }
  * { box-sizing: border-box; }
  body { margin:0; font-family:system-ui,-apple-system,"Segoe UI",sans-serif; background:var(--bg); color:var(--text); min-height:100vh; display:flex; flex-direction:column; }
  header { padding:14px 24px; background:#0b1222; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; }
  header h1 { margin:0; font-size:18px; letter-spacing:0.3px; }
  header h1 span { color:var(--accent); }
  .pills { display:flex; gap:8px; flex-wrap:wrap; }
  .pill { font-size:12px; padding:3px 10px; border-radius:999px; background:#1e293b; border:1px solid #334155; color:#cbd5e1; }
  .pill.ok { background:rgba(16,185,129,0.16); color:#34d399; border-color:rgba(16,185,129,0.35); }
  .pill.bad { background:rgba(239,68,68,0.16); color:#f87171; border-color:rgba(239,68,68,0.35); }
  main { flex:1; display:grid; grid-template-columns:340px 1fr; min-height:0; }
  @media (max-width: 900px) { main { grid-template-columns:1fr; } }
  aside { background:var(--panel); border-right:1px solid var(--border); padding:16px; overflow-y:auto; }
  .ctrl { margin-bottom:14px; }
  .ctrl label { display:block; font-size:12px; color:var(--muted); margin-bottom:6px; }
  select { width:100%; padding:8px 10px; border-radius:6px; background:#0b1222; color:var(--text); border:1px solid #334155; font-size:13px; }
  .case-list { display:flex; flex-direction:column; gap:8px; }
  .case-card { padding:10px 12px; border:1px solid var(--border); border-radius:8px; background:#0d1424; cursor:pointer; transition:border-color .15s; }
  .case-card:hover { border-color:#475569; }
  .case-card.active { border-color:var(--accent); background:#102036; }
  .case-card .cid { font-size:12px; color:var(--accent); font-family:ui-monospace,Consolas,monospace; }
  .case-card .cname { font-size:13px; font-weight:600; margin:2px 0; }
  .case-card .cdesc { font-size:11px; color:var(--muted); line-height:1.4; }
  .btns { display:flex; gap:8px; margin-top:14px; }
  button { flex:1; padding:9px 12px; border:none; border-radius:6px; font-weight:600; font-size:13px; cursor:pointer; }
  button.primary { background:var(--ok); color:#052e16; }
  button.secondary { background:#1e293b; color:var(--text); border:1px solid #334155; }
  button:disabled { opacity:0.5; cursor:wait; }
  section.content { display:flex; flex-direction:column; min-height:0; padding:16px; gap:12px; }
  .summary-bar { background:var(--panel); border:1px solid var(--border); border-radius:8px; padding:12px 16px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; font-size:13px; }
  iframe { flex:1; width:100%; min-height:540px; border:1px solid var(--border); border-radius:8px; background:#0b1120; }
  .empty { flex:1; display:flex; align-items:center; justify-content:center; border:1px dashed #334155; border-radius:8px; color:var(--muted); font-size:14px; min-height:420px; text-align:center; padding:24px; }
</style>
</head>
<body>
<header>
  <h1><span>SpiceLoop</span> · JLCEDA Pro `.eprj3` 物理仿真与闭环自愈工作台</h1>
  <div class="pills" id="env-pills"><span class="pill">检测环境中…</span></div>
</header>
<main>
  <aside>
    <div class="ctrl">
      <label for="provider">优化/诊断引擎（Provider）</label>
      <select id="provider"></select>
    </div>
    <div class="ctrl">
      <label>测试工程案例（`.eprj3`）</label>
      <div class="case-list" id="case-list">加载案例中…</div>
    </div>
    <div class="btns">
      <button class="secondary" id="btn-analyze">仅分析基线</button>
      <button class="primary" id="btn-heal">闭环自愈</button>
    </div>
  </aside>
  <section class="content">
    <div class="summary-bar" id="summary-bar">
      <span>选择左侧 `.eprj3` 案例并点击「闭环自愈」，实时运行 <code>ngspice</code> 与 <code>lceda-pro format validate</code>。</span>
    </div>
    <div class="empty" id="placeholder">
      <div>运行后将在此处嵌入展示完整的 HTML 工程报告<br/>（含红/绿前后对比 Bode 图、PWM/方波瞬态波形、蒙特卡洛良率分布与 Diff 表）</div>
    </div>
    <iframe id="report-frame" style="display:none;" title="SpiceLoop Report"></iframe>
  </section>
</main>
<script>
let selectedCase = null;
async function init() {
  try {
    const doc = await fetch('/api/doctor').then(r => r.json());
    const pills = [];
    pills.push(doc.eda.ok ? `<span class="pill ok">lceda-pro ${doc.eda.version || ''} ✓</span>` : `<span class="pill bad">lceda-pro 未找到</span>`);
    pills.push(doc.ngspice.found ? `<span class="pill ok">ngspice 已就绪 ✓</span>` : `<span class="pill bad">ngspice 缺失</span>`);
    document.getElementById('env-pills').innerHTML = pills.join('');
  } catch (e) {
    document.getElementById('env-pills').innerHTML = '<span class="pill bad">状态查询失败</span>';
  }
  const data = await fetch('/api/cases').then(r => r.json());
  const sel = document.getElementById('provider');
  data.providers.forEach(p => {
    const opt = document.createElement('option');
    opt.value = p.id;
    opt.textContent = p.label;
    sel.appendChild(opt);
  });
  const list = document.getElementById('case-list');
  list.innerHTML = '';
  data.cases.forEach((c, idx) => {
    const card = document.createElement('div');
    card.className = 'case-card' + (idx === 0 ? ' active' : '');
    card.innerHTML = `<div class="cid">${c.id}</div><div class="cname">${c.name}</div><div class="cdesc">${c.description}</div>`;
    card.onclick = () => {
      document.querySelectorAll('.case-card').forEach(x => x.classList.remove('active'));
      card.classList.add('active');
      selectedCase = c.id;
    };
    list.appendChild(card);
    if (idx === 0) selectedCase = c.id;
  });
}
async function runAction(mode) {
  if (!selectedCase) return;
  const prov = document.getElementById('provider').value;
  const ba = document.getElementById('btn-analyze');
  const bh = document.getElementById('btn-heal');
  ba.disabled = bh.disabled = true;
  const bar = document.getElementById('summary-bar');
  bar.innerHTML = `<span>正在执行 <code>${mode}</code>：<code>${selectedCase}</code>（${prov}）… 请稍候。</span>`;
  try {
    const resp = await fetch('/api/' + mode, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ case_id: selectedCase, provider: prov })
    });
    const res = await resp.json();
    if (!resp.ok) throw new Error(res.error || '请求失败');
    const stCls = res.status === 'PASS' ? 'ok' : 'bad';
    const patchTxt = (res.patches || []).length ? res.patches.join(' · ') : '无修改';
    bar.innerHTML = `
      <div><strong>${res.project}</strong> · <span class="pill ${stCls}">${res.baseline} → ${res.status}</span></div>
      <div class="pills">
        <span class="pill">engine: ${res.engine || 'static-only'}</span>
        <span class="pill ${res.format_validate === 'PASS' ? 'ok' : ''}">format: ${res.format_validate}</span>
        <span class="pill">${res.iterations} 轮 / ${res.duration_ms}ms</span>
        <span class="pill">${patchTxt}</span>
      </div>`;
    const frame = document.getElementById('report-frame');
    document.getElementById('placeholder').style.display = 'none';
    frame.style.display = 'block';
    frame.src = res.report_url + '?t=' + Date.now();
  } catch (err) {
    bar.innerHTML = `<span class="pill bad">错误：${err.message}</span>`;
  } finally {
    ba.disabled = bh.disabled = false;
  }
}
document.getElementById('btn-analyze').onclick = () => runAction('analyze');
document.getElementById('btn-heal').onclick = () => runAction('heal');
init();
</script>
</body>
</html>
"""


def _list_cases(cases_root: Path) -> list[dict[str, str]]:
    cases: list[dict[str, str]] = []
    if not cases_root.exists():
        return cases
    for d in sorted(cases_root.iterdir()):
        spec_file = d / "spec.yaml"
        if not d.is_dir() or not spec_file.exists():
            continue
        try:
            spec = yaml.safe_load(spec_file.read_text(encoding="utf-8")) or {}
        except Exception:
            spec = {}
        cases.append(
            {
                "id": d.name,
                "name": str(spec.get("name") or d.name),
                "description": str(spec.get("description") or ""),
            }
        )
    return cases


def _list_providers() -> list[dict[str, str]]:
    items = [{"id": "physics-guided", "label": "physics-guided（确定性物理梯度，免 Key）"}]
    for k, v in VENDOR_REGISTRY.items():
        items.append({"id": k, "label": f"{v.display_name} ({v.default_model})"})
    return items


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    repo_root: Optional[Path] = None,
) -> ThreadingHTTPServer:
    root = (repo_root or Path(__file__).resolve().parent.parent.parent).resolve()
    cases_root = root / "examples"
    reports_root = root / "outputs" / "web"
    reports_root.mkdir(parents=True, exist_ok=True)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # keep console clean

        def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_html(self, html_text: str, status: int = 200) -> None:
            raw = html_text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/" or path == "/index.html":
                self._send_html(DASHBOARD_HTML)
                return
            if path == "/api/doctor":
                eda = detect_eda(probe_bridge=True).to_dict()
                ng = find_ngspice(root)
                self._send_json(
                    {
                        "eda": eda,
                        "ngspice": {
                            "found": bool(ng),
                            "path": ng.as_posix() if ng else None,
                            "version": get_ngspice_version(ng) if ng else None,
                        },
                    }
                )
                return
            if path == "/api/cases":
                self._send_json({"cases": _list_cases(cases_root), "providers": _list_providers()})
                return
            if path.startswith("/reports/") and path.endswith("/report.html"):
                parts = path.strip("/").split("/")
                if len(parts) == 3 and ".." not in parts[1]:
                    target = (reports_root / parts[1] / "report.html").resolve()
                    if target.exists() and str(target).startswith(str(reports_root)):
                        self._send_html(target.read_text(encoding="utf-8"))
                        return
                self._send_json({"error": "Report not found"}, status=HTTPStatus.NOT_FOUND)
                return
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path not in ("/api/heal", "/api/analyze"):
                self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                case_id = str(body.get("case_id") or "").strip()
                provider = str(body.get("provider") or "physics-guided").strip()
                if not case_id or "/" in case_id or "\\" in case_id or ".." in case_id:
                    self._send_json({"error": "Invalid case_id"}, status=HTTPStatus.BAD_REQUEST)
                    return
                case_dir = (cases_root / case_id).resolve()
                spec_path = case_dir / "spec.yaml"
                if not case_dir.exists() or not spec_path.exists():
                    self._send_json({"error": f"Case not found: {case_id}"}, status=HTTPStatus.NOT_FOUND)
                    return

                rep_dir = reports_root / case_id
                rep_dir.mkdir(parents=True, exist_ok=True)
                if path == "/api/analyze":
                    rep = run_analyze(case_dir, spec_path)
                else:
                    rep = run_heal_loop(
                        project_path=case_dir,
                        spec_path=spec_path,
                        provider=provider,
                        out_dir=rep_dir / "project_copy",
                        validate_format=True,
                    )
                render_html_report(rep, rep_dir / "report.html")
                (rep_dir / "trace.json").write_text(rep.model_dump_json(indent=2), encoding="utf-8")
                base_st = "PASS" if (rep.baseline and rep.baseline.all_passed) else ("FAIL" if rep.baseline else rep.status)
                self._send_json(
                    {
                        "project": rep.project_name,
                        "status": rep.status,
                        "baseline": base_st,
                        "engine": rep.engine,
                        "iterations": len(rep.iterations),
                        "patches": [f"{p.designator}: {p.old_value} -> {p.new_value}" for p in rep.applied_patches],
                        "format_validate": "PASS" if rep.format_validate_ok is True else ("FAIL" if rep.format_validate_ok is False else "N/A"),
                        "duration_ms": rep.total_duration_ms,
                        "report_url": f"/reports/{case_id}/report.html",
                    }
                )
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    return ThreadingHTTPServer((host, port), Handler)


def serve_ui(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> int:
    server = create_server(host=host, port=port)
    url = f"http://{host}:{server.server_address[1]}/"
    print(f"SpiceLoop Web Dashboard running at {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down SpiceLoop Web Dashboard.")
    finally:
        server.server_close()
    return 0
