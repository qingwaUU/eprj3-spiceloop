---
name: eprj3-spiceloop
description: >-
  Run automated SPICE physics simulation (DC/AC/Transient/Monte Carlo), Stage-1
  static electrical checks, sensitivity-guided root-cause diagnosis, and
  format-validated closed-loop schematic self-healing on JLCEDA Pro (.eprj3 / .esch2)
  projects using ngspice and lceda-pro CLI.
---

# SpiceLoop Skill (`eprj3-spiceloop`)

## When to use
- Verifying electrical physics of a JLCEDA Pro `.eprj3` schematic (power dissipation,
  divider accuracy, RC filter cutoff frequency, LED/MOSFET current, Monte Carlo yield).
- Detecting high-frequency schematic mistakes (`MISSING_GND`, `INVALID_VALUE`,
  `LED_NO_CURRENT_LIMIT`, `TYPEC_MISSING_CC_PULLDOWN`, `I2C_MISSING_PULLUP`).
- Automatically proposing standard E24/E12 resistor/capacitor fixes, mutating `.esch2`
  safely, gating with `lceda-pro format validate`, and re-simulating until specs pass.

## Workflow
1. Verify environment:
   ```bash
   spiceloop doctor
   ```
2. Analyze baseline (read-only):
   ```bash
   spiceloop analyze <project_dir> --spec <spec.yaml> --report report.html --json trace.json
   ```
3. Run closed-loop healing into a clean output directory:
   ```bash
   spiceloop heal <project_dir> --spec <spec.yaml> --out-dir outputs/healed --report report.html --json trace.json
   ```
   To run with a specific LLM vendor (12 supported: `deepseek`, `qwen`, `zhipu`, `moonshot`,
   `volcengine`, `minimax`, `siliconflow`, `openai`, `anthropic`, `gemini`, `grok`, `ollama`),
   set its API key env var and pass `--provider <vendor> --model <model>`.
4. Inspect the generated HTML report (`report.html`) and JSON trace (`trace.json`), checking
   `engine: "ngspice"`, `format_validate: "PASS"`, and `status: "PASS"`.
