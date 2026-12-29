"""Multi-vendor compatibility benchmark runner (same project version & test suite)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Optional

from spiceloop.agent.loop import run_heal_loop
from spiceloop.agent.providers import VENDOR_REGISTRY
from spiceloop.models import BenchmarkRecord


def run_benchmark(
    cases_dir: str | Path,
    providers: list[str],
    out_dir: str | Path = "outputs/benchmark",
    model_overrides: Optional[dict[str, str]] = None,
    max_iters: int = 5,
) -> list[BenchmarkRecord]:
    cases_root = Path(cases_dir).resolve()
    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    m_ov = model_overrides or {}

    case_dirs = sorted(
        d for d in cases_root.iterdir() if d.is_dir() and (d / "spec.yaml").exists()
    )
    records: list[BenchmarkRecord] = []

    for prov in providers:
        prov_key = prov.strip().lower()
        model_name = m_ov.get(prov_key) or (
            VENDOR_REGISTRY[prov_key].default_model if prov_key in VENDOR_REGISTRY else "physics-guided-v1"
        )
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
                    )
                    total_tokens = {
                        "prompt_tokens": sum(i.provider_tokens.get("prompt_tokens", 0) for i in rep.iterations),
                        "completion_tokens": sum(i.provider_tokens.get("completion_tokens", 0) for i in rep.iterations),
                    }
                    records.append(
                        BenchmarkRecord(
                            provider=prov_key,
                            model=model_name,
                            case_name=cdir.name,
                            status=rep.status,
                            baseline_passed=bool(rep.baseline and rep.baseline.all_passed),
                            final_passed=bool(rep.final and rep.final.all_passed),
                            iterations=len(rep.iterations),
                            engine=rep.engine,
                            format_validate_ok=rep.format_validate_ok,
                            total_duration_ms=rep.total_duration_ms,
                            tokens=total_tokens,
                        )
                    )
                except Exception as exc:
                    records.append(
                        BenchmarkRecord(
                            provider=prov_key,
                            model=model_name,
                            case_name=cdir.name,
                            status="ERROR",
                            baseline_passed=False,
                            final_passed=False,
                            iterations=0,
                            engine="",
                            format_validate_ok=None,
                            total_duration_ms=0,
                            error=str(exc),
                        )
                    )

    (out_root / "benchmark_results.json").write_text(
        json.dumps([r.model_dump() for r in records], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Render Markdown summary matrix
    lines = [
        "# SpiceLoop 多模型同题基准评测报告",
        "",
        "| 厂商 (Provider) | 模型 (Model) | 用例 | 状态 | 收敛轮数 | 仿真引擎 | format validate | 耗时(ms) | 备注 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in records:
        fv = "PASS" if r.format_validate_ok is True else ("FAIL" if r.format_validate_ok is False else "-")
        lines.append(
            f"| {r.provider} | `{r.model}` | `{r.case_name}` | **{r.status}** | "
            f"{r.iterations} | `{r.engine or '-'}` | {fv} | {r.total_duration_ms} | {r.error[:60]} |"
        )
    (out_root / "benchmark_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return records
