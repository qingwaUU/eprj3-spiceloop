"""Multi-vendor compatibility benchmark runner (same project version & test suite)."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Optional

from spiceloop.agent.loop import run_heal_loop
from spiceloop.agent.providers import VENDOR_REGISTRY, resolve_effective_vendor
from spiceloop.models import BenchmarkRecord


def _safe_filename(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", text).strip("_")


def run_benchmark(
    cases_dir: str | Path,
    providers: list[str],
    out_dir: str | Path = "outputs/benchmark",
    model_overrides: Optional[dict[str, str]] = None,
    case_ids: Optional[list[str]] = None,
    max_iters: int = 5,
    allow_fallback: bool = False,
    merge: bool = False,
) -> list[BenchmarkRecord]:
    cases_root = Path(cases_dir).resolve()
    out_root = Path(out_dir).resolve()
    logs_dir = out_root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    m_ov = {k.strip().lower(): v.strip() for k, v in (model_overrides or {}).items()}
    allowed = {c.strip() for c in case_ids if c.strip()} if case_ids else None

    case_dirs = sorted(
        d
        for d in cases_root.iterdir()
        if d.is_dir() and (d / "spec.yaml").exists() and (allowed is None or d.name in allowed)
    )
    current_prov_keys = {p.strip().lower() for p in providers}
    records: list[BenchmarkRecord] = []
    if merge:
        existing_json = out_root / "benchmark_results.json"
        if existing_json.exists():
            try:
                old_raw = json.loads(existing_json.read_text(encoding="utf-8"))
                for item in old_raw:
                    old_rec = BenchmarkRecord.model_validate(item)
                    if old_rec.provider.lower() not in current_prov_keys:
                        records.append(old_rec)
            except Exception:
                pass

    for prov in providers:
        prov_key = prov.strip().lower()
        if prov_key in VENDOR_REGISTRY:
            eff_vendor, model_name, _ = resolve_effective_vendor(prov_key, m_ov.get(prov_key))
            endpoint = eff_vendor.base_url
        else:
            model_name = "physics-guided-v1"
            endpoint = "local://physics-guided"

        vendor_records: list[BenchmarkRecord] = []
        for cdir in case_dirs:
            with tempfile.TemporaryDirectory(prefix=f"spiceloop_bench_{prov_key}_") as tmp:
                work = Path(tmp) / cdir.name
                try:
                    rep = run_heal_loop(
                        project_path=cdir,
                        spec_path=cdir / "spec.yaml",
                        provider=prov_key,
                        model=model_name if prov_key in VENDOR_REGISTRY else None,
                        max_iters=max_iters,
                        out_dir=work,
                        allow_fallback=allow_fallback,
                    )
                    total_tokens = {
                        "prompt_tokens": sum(i.provider_tokens.get("prompt_tokens", 0) for i in rep.iterations),
                        "completion_tokens": sum(i.provider_tokens.get("completion_tokens", 0) for i in rep.iterations),
                    }
                    io_trace = [
                        {
                            "iteration": i.iteration,
                            "root_cause": i.root_cause,
                            "patches": [p.model_dump() for p in i.patches],
                            "llm_raw_response": i.llm_raw_response,
                            "format_validations": [
                                {"ok": fv.ok, "file": fv.file_path, "errors": fv.error_count, "warnings": fv.warning_count}
                                for fv in i.format_validations
                            ],
                            "latency_ms": i.provider_latency_ms,
                            "tokens": i.provider_tokens,
                        }
                        for i in rep.iterations
                    ]
                    final_metrics = [
                        m.model_dump() for m in ((rep.final.metrics if rep.final else []) or [])
                    ]
                    rec = BenchmarkRecord(
                        provider=prov_key,
                        model=model_name,
                        endpoint=endpoint,
                        case_name=cdir.name,
                        status=rep.status,
                        baseline_passed=bool(rep.baseline and rep.baseline.all_passed),
                        final_passed=bool(rep.final and rep.final.all_passed),
                        iterations=len(rep.iterations),
                        engine=rep.engine,
                        format_validate_ok=rep.format_validate_ok,
                        total_duration_ms=rep.total_duration_ms,
                        tokens=total_tokens,
                        applied_patches=[f"{p.designator}: {p.old_value} -> {p.new_value}" for p in rep.applied_patches],
                        final_metrics=final_metrics,
                        io_trace=io_trace,
                        error="; ".join(rep.notes) if rep.status in ("SIM_ERROR", "FAIL") and rep.notes else "",
                    )
                except Exception as exc:
                    rec = BenchmarkRecord(
                        provider=prov_key,
                        model=model_name,
                        endpoint=endpoint,
                        case_name=cdir.name,
                        status="ERROR",
                        baseline_passed=False,
                        final_passed=False,
                        iterations=0,
                        engine="",
                        format_validate_ok=None,
                        total_duration_ms=0,
                        error=str(exc)[:400],
                    )
                vendor_records.append(rec)
                records.append(rec)

        log_file = logs_dir / f"{_safe_filename(prov_key)}_{_safe_filename(model_name)}.json"
        log_file.write_text(
            json.dumps([r.model_dump() for r in vendor_records], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    (out_root / "benchmark_results.json").write_text(
        json.dumps([r.model_dump() for r in records], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Build per-vendor summary table + detailed per-case table
    by_vendor: dict[str, list[BenchmarkRecord]] = {}
    for r in records:
        by_vendor.setdefault(r.provider, []).append(r)

    lines = [
        "# SpiceLoop 多模型同题基准评测报告",
        "",
        "## 1. 厂商汇总",
        "",
        "| 厂商 (Provider) | 模型 (Model) | 端点 | PASS / 总数 | 异常拦截 (Case 4) | 错误/失败原因 | 完整日志 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for prov_key, vlist in by_vendor.items():
        model_name = vlist[0].model
        endpoint = vlist[0].endpoint
        pass_cnt = sum(1 for r in vlist if r.status == "PASS")
        normal_cnt = sum(1 for r in vlist if r.case_name != "case4_missing_gnd_exception")
        c4 = next((r.status for r in vlist if r.case_name == "case4_missing_gnd_exception"), "-")
        errs = sorted({r.error for r in vlist if r.error})
        err_txt = errs[0][:120].replace("\n", " ").replace("|", "/") if errs else "-"
        log_name = f"logs/{_safe_filename(prov_key)}_{_safe_filename(model_name)}.json"
        lines.append(
            f"| `{prov_key}` | `{model_name}` | `{endpoint}` | **{pass_cnt}/{normal_cnt}** | `{c4}` | {err_txt} | `{log_name}` |"
        )

    lines.extend(
        [
            "",
            "## 2. 逐用例明细",
            "",
            "| 厂商 (Provider) | 模型 (Model) | 用例 | 状态 | 收敛轮数 | 补丁 Diff | 仿真引擎 | format validate | 耗时(ms) | 备注 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in records:
        fv = "PASS" if r.format_validate_ok is True else ("FAIL" if r.format_validate_ok is False else "-")
        patches = ", ".join(r.applied_patches) if r.applied_patches else "-"
        err_s = r.error[:80].replace("\n", " ").replace("|", "/")
        lines.append(
            f"| `{r.provider}` | `{r.model}` | `{r.case_name}` | **{r.status}** | "
            f"{r.iterations} | `{patches}` | `{r.engine or '-'}` | {fv} | {r.total_duration_ms} | {err_s} |"
        )
    (out_root / "benchmark_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return records
