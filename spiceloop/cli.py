"""Command-line interface for SpiceLoop (`spiceloop`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from spiceloop.setup_ngspice import setup_ngspice
from spiceloop.agent.benchmark import run_benchmark
from spiceloop.agent.loop import run_analyze, run_heal_loop
from spiceloop.eda.detector import detect_eda
from spiceloop.mcp_server import serve_stdio
from spiceloop.report.html_report import render_html_report
from spiceloop.spice.ngspice_runner import find_ngspice, get_ngspice_version
from spiceloop.web.server import serve_ui


def _cmd_doctor(_args: argparse.Namespace) -> int:
    eda = detect_eda(probe_bridge=True)
    ng = find_ngspice()
    payload = {
        "python": sys.version.split()[0],
        "eda": eda.to_dict(),
        "ngspice": {
            "found": bool(ng),
            "path": ng.as_posix() if ng else None,
            "version": get_ngspice_version(ng) if ng else None,
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if eda.ok and ng else 1


def _cmd_setup_ngspice(args: argparse.Namespace) -> int:
    exe = setup_ngspice(force=args.force)
    print(f"Ready: {exe}")
    return 0


def _write_outputs(report, report_path: str | None, json_path: str | None) -> None:
    if json_path:
        jp = Path(json_path).resolve()
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    if report_path:
        render_html_report(report, report_path)


def _cmd_analyze(args: argparse.Namespace) -> int:
    allow_fb = bool(args.allow_fallback and not args.no_fallback)
    rep = run_analyze(args.project, args.spec, allow_fallback=allow_fb)
    _write_outputs(rep, args.report, args.json)
    print(
        json.dumps(
            {
                "project": rep.project_name,
                "status": rep.status,
                "engine": rep.engine,
                "static_findings": len(rep.static_findings),
                "duration_ms": rep.total_duration_ms,
                "report": args.report,
                "json": args.json,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if rep.status == "PASS" else 2


def _cmd_heal(args: argparse.Namespace) -> int:
    allow_fb = bool(args.allow_fallback and not args.no_fallback)
    rep = run_heal_loop(
        project_path=args.project,
        spec_path=args.spec,
        provider=args.provider,
        model=args.model,
        max_iters=args.max_iters,
        out_dir=args.out_dir,
        in_place=args.in_place,
        use_cli_drc=args.cli_drc,
        validate_format=not args.no_format_validate,
        allow_fallback=allow_fb,
    )
    _write_outputs(rep, args.report, args.json)
    base_status = "PASS" if (rep.baseline and rep.baseline.all_passed) else ("FAIL" if rep.baseline else rep.status)
    print(
        json.dumps(
            {
                "project": rep.project_name,
                "status": rep.status,
                "baseline": base_status,
                "healed": rep.status,
                "engine": rep.engine,
                "provider": rep.provider,
                "iterations": len(rep.iterations),
                "patches": [f"{p.designator}: {p.old_value} -> {p.new_value}" for p in rep.applied_patches],
                "format_validate": "PASS" if rep.format_validate_ok is True else ("FAIL" if rep.format_validate_ok is False else "N/A"),
                "static_errors": [f.rule_id for f in rep.static_findings if f.severity == "ERROR"],
                "duration_ms": rep.total_duration_ms,
                "report": args.report,
                "json": args.json,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if rep.status == "PASS" else 2


def _cmd_benchmark(args: argparse.Namespace) -> int:
    providers = [p.strip() for p in args.providers.split(",") if p.strip()]
    case_ids = [c.strip() for c in args.case_ids.split(",") if c.strip()] if args.case_ids else None
    model_map: dict[str, str] = {}
    if args.model_map:
        for pair in args.model_map.split(","):
            if "=" in pair:
                k, v = pair.split("=", 1)
                model_map[k.strip().lower()] = v.strip()
    recs = run_benchmark(
        cases_dir=args.cases,
        providers=providers,
        out_dir=args.out_dir,
        model_overrides=model_map or None,
        case_ids=case_ids,
        max_iters=args.max_iters,
        allow_fallback=args.allow_fallback,
        merge=args.merge,
    )
    print(f"Benchmark finished: {len(recs)} runs saved to {args.out_dir}")
    return 0


def _cmd_mcp(_args: argparse.Namespace) -> int:
    return serve_stdio()


def _cmd_ui(args: argparse.Namespace) -> int:
    return serve_ui(host=args.host, port=args.port, open_browser=not args.no_browser)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="spiceloop",
        description="SpiceLoop: Automated SPICE simulation & closed-loop schematic self-healing for JLCEDA Pro (.eprj3)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Check lceda-pro CLI, ngspice, and Python environment")
    p_doc.set_defaults(func=_cmd_doctor)

    p_ng = sub.add_parser("setup-ngspice", help="Download and install portable Windows ngspice")
    p_ng.add_argument("--force", action="store_true", help="Re-download even if already installed")
    p_ng.set_defaults(func=_cmd_setup_ngspice)

    p_an = sub.add_parser("analyze", help="Analyze an .eprj3 project (static guard + SPICE baseline)")
    p_an.add_argument("project", help="Path to .eprj3 project or case folder")
    p_an.add_argument("--spec", required=True, help="Path to spec.yaml")
    p_an.add_argument("--report", help="Output HTML report path")
    p_an.add_argument("--json", help="Output JSON report path")
    p_an.add_argument("--allow-fallback", action="store_true", help="Allow linear NumPy MNA fallback if ngspice is missing")
    p_an.add_argument("--no-fallback", action="store_true", help="Disallow fallback (default; kept for compatibility)")
    p_an.set_defaults(func=_cmd_analyze)

    p_he = sub.add_parser("heal", help="Run closed-loop self-healing on an .eprj3 project")
    p_he.add_argument("project", help="Path to .eprj3 project or case folder")
    p_he.add_argument("--spec", required=True, help="Path to spec.yaml")
    p_he.add_argument("--provider", default="physics-guided", help="physics-guided or vendor key (deepseek, qwen, openai, ...)")
    p_he.add_argument("--model", help="Override default model name for the selected provider")
    p_he.add_argument("--max-iters", type=int, default=5, help="Max self-healing iterations")
    p_he.add_argument("--out-dir", help="Copy project here before mutating (keeps source clean)")
    p_he.add_argument("--in-place", action="store_true", help="Mutate source project in place")
    p_he.add_argument("--cli-drc", action="store_true", help="Also run live headless lceda-pro SCH_Drc check")
    p_he.add_argument("--no-format-validate", action="store_true", help="Skip lceda-pro format validate gate")
    p_he.add_argument("--allow-fallback", action="store_true", help="Allow linear NumPy MNA fallback if ngspice is missing")
    p_he.add_argument("--no-fallback", action="store_true", help="Disallow fallback (default; kept for compatibility)")
    p_he.add_argument("--report", help="Output HTML report path")
    p_he.add_argument("--json", help="Output JSON trace path")
    p_he.set_defaults(func=_cmd_heal)

    p_bm = sub.add_parser("benchmark", help="Run the same test suite across one or more providers")
    p_bm.add_argument("--cases", default="examples", help="Directory containing case folders")
    p_bm.add_argument("--case-ids", help="Optional comma-separated subset of case folder names")
    p_bm.add_argument("--providers", default="physics-guided", help="Comma-separated provider list")
    p_bm.add_argument("--model-map", help="Optional comma-separated overrides, e.g. openai=gpt-5.5,deepseek=deepseek-chat")
    p_bm.add_argument("--out-dir", default="outputs/benchmark", help="Output directory")
    p_bm.add_argument("--allow-fallback", action="store_true", help="Allow linear NumPy MNA fallback if ngspice is missing")
    p_bm.add_argument("--merge", action="store_true", help="Merge results into existing benchmark_results.json for other providers")
    p_bm.add_argument("--max-iters", type=int, default=5)
    p_bm.set_defaults(func=_cmd_benchmark)

    p_mcp = sub.add_parser("mcp", help="Start stdio JSON-RPC 2.0 MCP server")
    p_mcp.set_defaults(func=_cmd_mcp)

    p_ui = sub.add_parser("ui", help="Start zero-dependency local Web dashboard")
    p_ui.add_argument("--host", default="127.0.0.1", help="Bind host (default 127.0.0.1)")
    p_ui.add_argument("--port", type=int, default=8765, help="Bind port (default 8765)")
    p_ui.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    p_ui.set_defaults(func=_cmd_ui)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
