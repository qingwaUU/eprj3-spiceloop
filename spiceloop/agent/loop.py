"""Closed-loop SpiceLoop self-healing orchestrator."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import yaml

from spiceloop.agent.providers import propose_patches
from spiceloop.eda.cli_client import EdaCliClient, EdaCliError
from spiceloop.eda.eprj3_parser import parse_eprj3_project
from spiceloop.eda.mutator import apply_patches_to_eprj3, copy_project_to_dir
from spiceloop.models import DesignSpec, HealReport, IterationRecord
from spiceloop.spice.evaluator import compute_sensitivities, evaluate_simulation
from spiceloop.spice.ngspice_runner import run_simulation
from spiceloop.spice.static_guard import has_fatal_static_errors, run_static_guard


def load_spec(spec_path: str | Path) -> DesignSpec:
    data = yaml.safe_load(Path(spec_path).read_text(encoding="utf-8"))
    return DesignSpec.model_validate(data)


def run_analyze(
    project_path: str | Path,
    spec_path: str | Path,
    allow_fallback: bool = False,
) -> HealReport:
    """Run Stage-1 static guard + baseline SPICE simulation + sensitivity ranking (read-only)."""
    t0 = time.perf_counter()
    proj = Path(project_path).resolve()
    spec = load_spec(spec_path)
    graph = parse_eprj3_project(proj)
    findings = run_static_guard(graph, spec)

    if has_fatal_static_errors(findings):
        return HealReport(
            project_name=graph.project_name,
            project_path=proj.as_posix(),
            working_project_path=proj.as_posix(),
            spec_name=spec.name,
            provider="none",
            status="STATIC_ERROR",
            static_findings=findings,
            repro_command=f"spiceloop analyze {proj.name} --spec {Path(spec_path).name}",
            total_duration_ms=int((time.perf_counter() - t0) * 1000),
            notes=["Stage-1 static guard blocked simulation due to fatal topology/value errors."],
        )

    sim = run_simulation(graph, spec, include_monte_carlo=True, allow_fallback=allow_fallback)
    if not sim.ok:
        return HealReport(
            project_name=graph.project_name,
            project_path=proj.as_posix(),
            working_project_path=proj.as_posix(),
            spec_name=spec.name,
            provider="none",
            engine=sim.engine,
            status="SIM_ERROR",
            static_findings=findings,
            baseline=sim,
            total_duration_ms=int((time.perf_counter() - t0) * 1000),
            notes=[sim.error],
        )

    evaluate_simulation(graph, spec, sim)
    sens = compute_sensitivities(graph, spec, sim)

    return HealReport(
        project_name=graph.project_name,
        project_path=proj.as_posix(),
        working_project_path=proj.as_posix(),
        spec_name=spec.name,
        provider="none",
        engine=sim.engine,
        status="PASS" if sim.all_passed else "FAIL",
        static_findings=findings,
        baseline=sim,
        final=sim,
        sensitivities=sens,
        repro_command=f"spiceloop analyze {proj.name} --spec {Path(spec_path).name}",
        total_duration_ms=int((time.perf_counter() - t0) * 1000),
    )


def run_heal_loop(
    project_path: str | Path,
    spec_path: str | Path,
    provider: str = "physics-guided",
    model: Optional[str] = None,
    max_iters: int = 5,
    out_dir: Optional[str | Path] = None,
    in_place: bool = False,
    use_cli_drc: bool = False,
    validate_format: bool = True,
    allow_fallback: bool = False,
) -> HealReport:
    """Execute full closed-loop: Static Guard -> Sim -> Sensitivity -> Agent Patch -> Validate -> Re-Sim."""
    t0 = time.perf_counter()
    src_proj = Path(project_path).resolve()
    spec = load_spec(spec_path)

    if in_place:
        work_proj = src_proj
    elif out_dir:
        work_proj = copy_project_to_dir(src_proj, out_dir)
    else:
        work_proj = src_proj

    graph = parse_eprj3_project(work_proj)
    findings = run_static_guard(graph, spec)

    repro_cmd = (
        f"spiceloop heal {project_path} --spec {spec_path} --provider {provider}"
        + (f" --model {model}" if model else "")
        + (f" --out-dir {out_dir}" if out_dir else "")
    )

    if has_fatal_static_errors(findings):
        return HealReport(
            project_name=graph.project_name,
            project_path=src_proj.as_posix(),
            working_project_path=work_proj.as_posix(),
            spec_name=spec.name,
            provider=provider,
            model=model or "",
            status="STATIC_ERROR",
            static_findings=findings,
            repro_command=repro_cmd,
            total_duration_ms=int((time.perf_counter() - t0) * 1000),
            notes=["Stage-1 static guard blocked simulation and mutation due to fatal errors."],
        )

    cli_client: Optional[EdaCliClient] = None
    notes: list[str] = []
    if validate_format:
        try:
            cli_client = EdaCliClient()
        except EdaCliError as exc:
            notes.append(f"CLI format validator unavailable: {exc}")
            validate_format = False

    baseline = run_simulation(graph, spec, include_monte_carlo=True, allow_fallback=allow_fallback)
    if not baseline.ok:
        return HealReport(
            project_name=graph.project_name,
            project_path=src_proj.as_posix(),
            working_project_path=work_proj.as_posix(),
            spec_name=spec.name,
            provider=provider,
            model=model or "",
            engine=baseline.engine,
            status="SIM_ERROR",
            static_findings=findings,
            baseline=baseline,
            repro_command=repro_cmd,
            total_duration_ms=int((time.perf_counter() - t0) * 1000),
            notes=[baseline.error],
        )

    evaluate_simulation(graph, spec, baseline)
    sensitivities = compute_sensitivities(graph, spec, baseline)

    current_sim = baseline
    iterations: list[IterationRecord] = []
    applied_patches = []
    format_ok_overall: Optional[bool] = None

    for it in range(1, max_iters + 1):
        if current_sim.all_passed:
            break

        proposal = propose_patches(provider, model, graph, spec, current_sim, sensitivities)
        if not proposal.patches:
            notes.append(f"Iteration {it}: agent returned no actionable patches.")
            break

        fvals = apply_patches_to_eprj3(
            work_proj,
            proposal.patches,
            cli_client=cli_client,
            validate=validate_format,
        )
        if fvals:
            all_fv_ok = all(v.ok for v in fvals)
            format_ok_overall = all_fv_ok if format_ok_overall is None else (format_ok_overall and all_fv_ok)

        drc_ok: Optional[bool] = None
        drc_viols: list[dict] = []
        if use_cli_drc and cli_client:
            try:
                sess = cli_client.open_session(work_proj, headless=True)
                sid = sess["sessionId"]
                try:
                    drc_viols = cli_client.run_schematic_drc(sid)
                    drc_ok = len(drc_viols) == 0
                finally:
                    cli_client.close_session(sid, destroy=True)
            except Exception as exc:
                notes.append(f"Optional live SCH_Drc skipped: {exc}")

        graph = parse_eprj3_project(work_proj)
        next_sim = run_simulation(graph, spec, include_monte_carlo=True, allow_fallback=allow_fallback)
        evaluate_simulation(graph, spec, next_sim)

        applied_patches.extend(proposal.patches)
        iterations.append(
            IterationRecord(
                iteration=it,
                root_cause=proposal.root_cause,
                patches=proposal.patches,
                format_validations=fvals,
                drc_ok=drc_ok,
                drc_violations=drc_viols,
                sim_result=next_sim,
                provider_latency_ms=proposal.latency_ms,
                provider_tokens=proposal.tokens,
                llm_raw_response=proposal.raw_response,
            )
        )
        current_sim = next_sim
        if not current_sim.all_passed:
            sensitivities = compute_sensitivities(graph, spec, current_sim)

    return HealReport(
        project_name=graph.project_name,
        project_path=src_proj.as_posix(),
        working_project_path=work_proj.as_posix(),
        spec_name=spec.name,
        provider=provider,
        model=model or "",
        engine=current_sim.engine,
        status="PASS" if current_sim.all_passed else "FAIL",
        static_findings=findings,
        baseline=baseline,
        final=current_sim,
        sensitivities=sensitivities,
        iterations=iterations,
        applied_patches=applied_patches,
        format_validate_ok=format_ok_overall,
        repro_command=repro_cmd,
        total_duration_ms=int((time.perf_counter() - t0) * 1000),
        notes=notes,
    )
