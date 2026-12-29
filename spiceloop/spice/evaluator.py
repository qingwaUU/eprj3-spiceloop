"""Metric evaluator, package power derating check, E24/E12 snapping, and sensitivity analysis."""

from __future__ import annotations

import math
from typing import Optional

from spiceloop.eda.eprj3_parser import parse_eng_value
from spiceloop.models import (
    CircuitGraph,
    DesignSpec,
    PowerCheck,
    SensitivityItem,
    SimMetric,
    SimResult,
)
from spiceloop.spice.ngspice_runner import _extract_primary_metric_value, run_simulation

E24_MANTISSAS = [
    1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0,
    2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3,
    4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1,
]

E12_MANTISSAS = [
    1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2,
]


def snap_to_series(value: float, series: str = "E24") -> float:
    """Snap a positive float value to the nearest standard E24 or E12 value."""
    if value <= 0:
        return value
    table = E12_MANTISSAS if series.upper() == "E12" else E24_MANTISSAS
    exp = math.floor(math.log10(value))
    best = value
    best_rel = float("inf")
    for e in (exp - 1, exp, exp + 1):
        scale = 10.0 ** e
        for m in table:
            cand = m * scale
            rel = abs(cand - value) / value
            if rel < best_rel:
                best_rel = rel
                best = cand
    return round(best, 12)


def extract_metric(res: SimResult, metric: str) -> Optional[float]:
    m = metric.strip().lower()
    if m == "mc_yield_pct":
        if res.monte_carlo:
            return res.monte_carlo[0].yield_pct
        return None
    return _extract_primary_metric_value(res, metric)


def evaluate_simulation(graph: CircuitGraph, spec: DesignSpec, res: SimResult) -> SimResult:
    """Populate metrics, power_checks, and all_passed on a SimResult."""
    metrics: list[SimMetric] = []
    all_ok = res.ok

    for req in spec.requirements:
        measured = extract_metric(res, req.metric)
        lo = req.min_value
        hi = req.max_value
        if req.target is not None and req.tolerance_pct is not None:
            delta = abs(req.target) * (req.tolerance_pct / 100.0)
            if lo is None:
                lo = req.target - delta
            if hi is None:
                hi = req.target + delta

        if measured is None:
            passed = False
            detail = f"Metric '{req.metric}' not produced by simulation."
        else:
            ok_lo = lo is None or measured >= lo
            ok_hi = hi is None or measured <= hi
            passed = ok_lo and ok_hi
            if passed:
                detail = "OK"
            elif not ok_lo:
                detail = f"Below min ({measured:.4g} < {lo:.4g} {req.unit})"
            else:
                detail = f"Above max ({measured:.4g} > {hi:.4g} {req.unit})"

        metrics.append(
            SimMetric(
                requirement_id=req.id,
                metric=req.metric,
                analysis=req.analysis,
                measured=measured,
                unit=req.unit,
                target=req.target,
                min_allowed=lo,
                max_allowed=hi,
                passed=passed,
                detail=detail,
            )
        )
        if not passed:
            all_ok = False

    power_checks: list[PowerCheck] = []
    for c in graph.components:
        if c.comp_type != "R":
            continue
        p = res.component_powers.get(c.designator.upper())
        if p is None:
            continue
        rated = c.rated_power_w or 0.1
        limit = rated * spec.derating_factor
        util = 100.0 * p / max(limit, 1e-9)
        ok_p = p <= limit
        power_checks.append(
            PowerCheck(
                designator=c.designator,
                package=c.package or "0603",
                power_w=p,
                rated_power_w=rated,
                derated_limit_w=limit,
                utilization_pct=util,
                passed=ok_p,
            )
        )
        if not ok_p:
            all_ok = False

    res.metrics = metrics
    res.power_checks = power_checks
    res.all_passed = all_ok
    return res


def compute_sensitivities(
    graph: CircuitGraph,
    spec: DesignSpec,
    baseline: SimResult,
    perturb_pct: float = 5.0,
) -> list[SensitivityItem]:
    """Compute dimensionless elasticity (dM/M)/(dP/P) for each tunable component."""
    items: list[SensitivityItem] = []
    failing_reqs = [m for m in baseline.metrics if not m.passed and m.metric.lower() != "mc_yield_pct"]
    target_reqs = failing_reqs if failing_reqs else [m for m in baseline.metrics if m.metric.lower() != "mc_yield_pct"]
    if not target_reqs or not spec.tunables:
        return items

    for tun in spec.tunables:
        comp = graph.get_component(tun.designator)
        if not comp:
            continue
        base_v = parse_eng_value(comp.value)
        if not base_v:
            continue
        pert_v = base_v * (1.0 + perturb_pct / 100.0)
        sim_p = run_simulation(
            graph,
            spec,
            value_overrides={tun.designator.upper(): pert_v},
            include_monte_carlo=False,
            include_waveforms=False,
        )
        if not sim_p.ok:
            continue
        for req_m in target_reqs:
            bm = req_m.measured
            pm = extract_metric(sim_p, req_m.metric)
            if bm is None or pm is None or abs(bm) < 1e-12:
                continue
            elast = ((pm - bm) / bm) / (perturb_pct / 100.0)
            items.append(
                SensitivityItem(
                    designator=tun.designator,
                    metric=req_m.metric,
                    base_value=base_v,
                    perturbed_value=pert_v,
                    base_metric=bm,
                    perturbed_metric=pm,
                    normalized_sensitivity=round(elast, 4),
                )
            )

    items.sort(key=lambda x: abs(x.normalized_sensitivity), reverse=True)
    return items
