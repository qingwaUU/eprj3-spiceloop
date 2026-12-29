"""Pydantic v2 data models for SpiceLoop."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class PinConnection(BaseModel):
    pin_number: str
    pin_name: str = ""
    net: str = ""


class Component(BaseModel):
    designator: str
    primitive_id: str = ""
    comp_type: Literal[
        "R", "C", "L", "D", "LED", "Q", "M", "U", "J", "V", "I", "X", "OTHER"
    ] = "OTHER"
    value: str = ""
    numeric_value: Optional[float] = None
    package: str = ""
    rated_power_w: Optional[float] = None
    spice_model: str = ""
    pins: list[PinConnection] = Field(default_factory=list)
    properties: dict[str, str] = Field(default_factory=dict)
    source_file: str = ""
    value_attr_id: str = ""
    value_attr_key: str = "Value"
    locked: bool = False


class Net(BaseModel):
    name: str
    connections: list[tuple[str, str]] = Field(
        default_factory=list, description="List of (designator, pin_number)"
    )


class CircuitGraph(BaseModel):
    project_name: str = "Untitled"
    project_path: str = ""
    schematic_files: list[str] = Field(default_factory=list)
    components: list[Component] = Field(default_factory=list)
    nets: list[Net] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def get_component(self, designator: str) -> Optional[Component]:
        for c in self.components:
            if c.designator.upper() == designator.upper():
                return c
        return None

    def get_net(self, net_name: str) -> Optional[Net]:
        for n in self.nets:
            if n.name.upper() == net_name.upper():
                return n
        return None


class SourceSpec(BaseModel):
    name: str
    node_pos: str
    node_neg: str = "GND"
    source_type: Literal["DC", "PULSE", "SINE", "AC"] = "DC"
    dc_value: float = 0.0
    ac_mag: float = 0.0
    pulse_v1: float = 0.0
    pulse_v2: float = 3.3
    pulse_delay: str = "100u"
    pulse_rise: str = "1u"
    pulse_fall: str = "1u"
    pulse_width: str = "2m"
    pulse_period: str = "4m"
    sine_offset: float = 0.0
    sine_amp: float = 1.0
    sine_freq: float = 1000.0


class SpecRequirement(BaseModel):
    id: str
    description: str = ""
    metric: str = Field(
        description=(
            "Metric name, e.g. 'v(V_OUT)', 'p(R1)', 'i(D1)', 'fc_hz(V_OUT)', "
            "'v_avg(V_OUT)', 'mc_yield_pct'"
        )
    )
    analysis: Literal["op", "ac", "tran", "monte_carlo"] = "op"
    target: Optional[float] = None
    tolerance_pct: Optional[float] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    unit: str = ""


class TunableParam(BaseModel):
    designator: str
    series: Literal["E24", "E12"] = "E24"
    min_value: float
    max_value: float
    unit: str = ""
    note: str = ""


class MonteCarloConfig(BaseModel):
    enabled: bool = True
    runs: int = 30
    r_tol_pct: float = 5.0
    c_tol_pct: float = 10.0
    seed: int = 42


class AnalysisConfig(BaseModel):
    op: bool = True
    ac: bool = False
    ac_output_node: str = "V_OUT"
    ac_input_node: str = "V_IN"
    ac_f_start: float = 1.0
    ac_f_stop: float = 1_000_000.0
    ac_points_per_dec: int = 20
    tran: bool = False
    tran_step: str = "20u"
    tran_stop: str = "5m"
    tran_probe_nodes: list[str] = Field(default_factory=list)
    monte_carlo: MonteCarloConfig = Field(default_factory=MonteCarloConfig)


class DesignSpec(BaseModel):
    name: str
    description: str = ""
    derating_factor: float = 0.70
    sources: list[SourceSpec] = Field(default_factory=list)
    analyses: AnalysisConfig = Field(default_factory=AnalysisConfig)
    requirements: list[SpecRequirement] = Field(default_factory=list)
    tunables: list[TunableParam] = Field(default_factory=list)
    model_overrides: dict[str, str] = Field(default_factory=dict)


class StaticFinding(BaseModel):
    rule_id: str
    severity: Literal["ERROR", "WARNING", "INFO"]
    message: str
    components: list[str] = Field(default_factory=list)
    nets: list[str] = Field(default_factory=list)
    remediation: str = ""


class SimMetric(BaseModel):
    requirement_id: str
    metric: str
    analysis: str
    measured: Optional[float] = None
    unit: str = ""
    target: Optional[float] = None
    min_allowed: Optional[float] = None
    max_allowed: Optional[float] = None
    passed: bool = False
    detail: str = ""


class PowerCheck(BaseModel):
    designator: str
    package: str
    power_w: float
    rated_power_w: float
    derated_limit_w: float
    utilization_pct: float
    passed: bool


class MonteCarloSummary(BaseModel):
    runs: int
    metric: str
    min_value: float
    max_value: float
    mean_value: float
    std_value: float
    yield_pct: float
    samples: list[float] = Field(default_factory=list)
    target_min: Optional[float] = None
    target_max: Optional[float] = None


class SimWaveform(BaseModel):
    kind: Literal["ac_bode", "tran", "dc_nodes"]
    x_label: str
    y_label: str
    x_values: list[float] = Field(default_factory=list)
    series: dict[str, list[float]] = Field(default_factory=dict)


class SimResult(BaseModel):
    engine: Literal["ngspice", "mna-fallback"]
    ok: bool = True
    node_voltages: dict[str, float] = Field(default_factory=dict)
    branch_currents: dict[str, float] = Field(default_factory=dict)
    component_powers: dict[str, float] = Field(default_factory=dict)
    ac_cutoff_hz: dict[str, float] = Field(default_factory=dict)
    tran_summary: dict[str, float] = Field(default_factory=dict)
    waveforms: list[SimWaveform] = Field(default_factory=list)
    monte_carlo: list[MonteCarloSummary] = Field(default_factory=list)
    metrics: list[SimMetric] = Field(default_factory=list)
    power_checks: list[PowerCheck] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str = ""
    raw_netlist: str = ""
    all_passed: bool = False


class SensitivityItem(BaseModel):
    designator: str
    metric: str
    base_value: float
    perturbed_value: float
    base_metric: float
    perturbed_metric: float
    normalized_sensitivity: float = Field(
        description="(dM/M) / (dP/P) dimensionless elasticity"
    )


class PatchAction(BaseModel):
    designator: str
    old_value: str
    new_value: str
    attribute_key: str = "Value"
    reason: str = ""
    source_file: str = ""


class FormatValidationResult(BaseModel):
    ok: bool
    file_path: str
    error_count: int = 0
    warning_count: int = 0
    problems: list[dict[str, Any]] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)


class IterationRecord(BaseModel):
    iteration: int
    root_cause: str = ""
    patches: list[PatchAction] = Field(default_factory=list)
    format_validations: list[FormatValidationResult] = Field(default_factory=list)
    drc_ok: Optional[bool] = None
    drc_violations: list[dict[str, Any]] = Field(default_factory=list)
    sim_result: SimResult
    provider_latency_ms: int = 0
    provider_tokens: dict[str, int] = Field(default_factory=dict)
    llm_raw_response: str = ""


class HealReport(BaseModel):
    project_name: str
    project_path: str
    working_project_path: str
    spec_name: str
    provider: str
    model: str = ""
    engine: str = ""
    status: Literal["PASS", "FAIL", "STATIC_ERROR", "SIM_ERROR"]
    static_findings: list[StaticFinding] = Field(default_factory=list)
    baseline: Optional[SimResult] = None
    final: Optional[SimResult] = None
    sensitivities: list[SensitivityItem] = Field(default_factory=list)
    iterations: list[IterationRecord] = Field(default_factory=list)
    applied_patches: list[PatchAction] = Field(default_factory=list)
    format_validate_ok: Optional[bool] = None
    repro_command: str = ""
    total_duration_ms: int = 0
    notes: list[str] = Field(default_factory=list)


class BenchmarkRecord(BaseModel):
    provider: str
    model: str
    endpoint: str = ""
    case_name: str
    status: str
    baseline_passed: bool
    final_passed: bool
    iterations: int
    engine: str
    format_validate_ok: Optional[bool]
    total_duration_ms: int
    tokens: dict[str, int] = Field(default_factory=dict)
    applied_patches: list[str] = Field(default_factory=list)
    final_metrics: list[dict[str, Any]] = Field(default_factory=list)
    io_trace: list[dict[str, Any]] = Field(default_factory=list)
    error: str = ""
