"""Built-in verified Ngspice .MODEL / .SUBCKT library for common JLC/LCSC components."""

from __future__ import annotations

from typing import Optional

SPICE_MODELS: dict[str, tuple[str, str]] = {
    # Key: canonical uppercase name -> (spice_type_prefix, model_definition)
    "1N4148": (
        "D",
        ".model D_1N4148 D(Is=2.52e-9 Rs=0.568 N=1.752 Cjo=4e-12 M=0.4 tt=20e-9)",
    ),
    "1N5819": (
        "D",
        ".model D_1N5819 D(Is=3.1e-5 Rs=0.05 N=1.05 Cjo=1.1e-10 M=0.35 Bv=40 Ibv=1e-3)",
    ),
    "SS34": (
        "D",
        ".model D_SS34 D(Is=2.5e-5 Rs=0.04 N=1.06 Cjo=1.8e-10 M=0.4 Bv=40 Ibv=1e-3)",
    ),
    # LEDs tuned to realistic forward voltage drops at ~10mA
    "LED_RED": (
        "D",
        ".model LED_RED D(Is=1.5e-20 Rs=3.0 N=1.85 Eg=1.9 Cjo=1e-11 Bv=5)",
    ),
    "LED_GREEN": (
        "D",
        ".model LED_GREEN D(Is=1.0e-22 Rs=3.5 N=1.85 Eg=2.2 Cjo=1e-11 Bv=5)",
    ),
    "LED_BLUE": (
        "D",
        ".model LED_BLUE D(Is=1.0e-27 Rs=4.0 N=2.0 Eg=3.0 Cjo=1e-11 Bv=5)",
    ),
    "LED_WHITE": (
        "D",
        ".model LED_WHITE D(Is=5.0e-28 Rs=4.2 N=2.05 Eg=3.1 Cjo=1e-11 Bv=5)",
    ),
    # Low-side N-MOSFETs (Vto ~ 1.0V..2.0V, realistic Rds_on)
    "AO3400": (
        "M",
        ".model M_AO3400 NMOS(Level=1 Vto=1.05 Kp=18.0 Rd=0.015 Rs=0.015 Cgs=450p Cgd=110p)",
    ),
    "2N7002": (
        "M",
        ".model M_2N7002 NMOS(Level=1 Vto=2.0 Kp=0.35 Rd=0.8 Rs=0.2 Cgs=25p Cgd=10p)",
    ),
    "SI2302": (
        "M",
        ".model M_SI2302 NMOS(Level=1 Vto=1.0 Kp=10.0 Rd=0.025 Rs=0.02 Cgs=300p Cgd=80p)",
    ),
    # BJTs
    "2N2222": (
        "Q",
        ".model Q_2N2222 NPN(Is=1.4e-14 Bf=200 Vaf=74.03 Ikf=0.28 Rb=10 Rc=1)",
    ),
    "S8050": (
        "Q",
        ".model Q_S8050 NPN(Is=2.0e-14 Bf=220 Vaf=60 Ikf=0.5 Rb=8 Rc=0.8)",
    ),
}

ALIAS_MAP: dict[str, str] = {
    "LED": "LED_RED",
    "LED-RED": "LED_RED",
    "LED_R": "LED_RED",
    "LED-GREEN": "LED_GREEN",
    "LED_G": "LED_GREEN",
    "LED-BLUE": "LED_BLUE",
    "LED_B": "LED_BLUE",
    "LED-WHITE": "LED_WHITE",
    "LED_W": "LED_WHITE",
    "AO3400A": "AO3400",
    "SI2302DS": "SI2302",
    "SS8050": "S8050",
    "MMBT2222": "2N2222",
    "1N4148W": "1N4148",
    "1N4148WS": "1N4148",
}

MODEL_NAME_MAP: dict[str, str] = {
    "1N4148": "D_1N4148",
    "1N5819": "D_1N5819",
    "SS34": "D_SS34",
    "LED_RED": "LED_RED",
    "LED_GREEN": "LED_GREEN",
    "LED_BLUE": "LED_BLUE",
    "LED_WHITE": "LED_WHITE",
    "AO3400": "M_AO3400",
    "2N7002": "M_2N7002",
    "SI2302": "M_SI2302",
    "2N2222": "Q_2N2222",
    "S8050": "Q_S8050",
}


def resolve_model(hint: str, comp_type: str = "") -> Optional[tuple[str, str]]:
    """Resolve a component model name/hint to (ngspice_model_name, model_card)."""
    key = (hint or "").strip().upper()
    if key in ALIAS_MAP:
        key = ALIAS_MAP[key]
    if key in SPICE_MODELS:
        return MODEL_NAME_MAP[key], SPICE_MODELS[key][1]

    # Substring match
    for known in SPICE_MODELS:
        if known in key:
            return MODEL_NAME_MAP[known], SPICE_MODELS[known][1]
    for alias, canon in ALIAS_MAP.items():
        if alias in key:
            return MODEL_NAME_MAP[canon], SPICE_MODELS[canon][1]

    # Sensible defaults for common device classes
    if comp_type == "LED":
        return MODEL_NAME_MAP["LED_RED"], SPICE_MODELS["LED_RED"][1]
    if comp_type == "D":
        return MODEL_NAME_MAP["1N4148"], SPICE_MODELS["1N4148"][1]
    if comp_type == "M":
        return MODEL_NAME_MAP["AO3400"], SPICE_MODELS["AO3400"][1]
    if comp_type == "Q":
        return MODEL_NAME_MAP["2N2222"], SPICE_MODELS["2N2222"][1]
    return None
