"""Format-validated atomic mutator for .esch2/.eprj3 schematics (with automatic rollback)."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from spiceloop.eda.cli_client import EdaCliClient
from spiceloop.eda.eprj3_parser import parse_eprj3_project
from spiceloop.models import FormatValidationResult, PatchAction


class MutationError(RuntimeError):
    """Raised when a schematic mutation fails or fails format validation."""


def copy_project_to_dir(src: str | Path, dest_dir: str | Path) -> Path:
    """Copy a project directory to a clean working directory without modifying source fixtures."""
    src_p = Path(src).resolve()
    dest_p = Path(dest_dir).resolve()
    if dest_p.exists():
        shutil.rmtree(dest_p)
    shutil.copytree(src_p, dest_p)
    return dest_p


def _update_esch2_component_value(
    file_path: Path, designator: str, new_value: str, preferred_key: str = "Value"
) -> tuple[bool, str]:
    """Rewrite matching ATTR line in an .esch2 record stream preserving exact JSON/header format."""
    lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
    records: list[tuple[Optional[dict], Optional[dict], str]] = []
    target_parent_id: Optional[str] = None

    for line in lines:
        stripped = line.strip()
        if not stripped or "||" not in stripped:
            records.append((None, None, line))
            continue
        hdr_s, body_s = stripped.split("||", 1)
        body_clean = body_s.rstrip("|").strip()
        try:
            hdr = json.loads(hdr_s)
            body = json.loads(body_clean) if body_clean else {}
        except json.JSONDecodeError:
            records.append((None, None, line))
            continue
        records.append((hdr, body, line))
        if hdr.get("type") == "ATTR":
            if str(body.get("key", "")) == "Designator" and str(body.get("value", "")).upper() == designator.upper():
                target_parent_id = str(body.get("parentId", ""))

    if not target_parent_id:
        return False, preferred_key

    # Find best matching value attribute under target_parent_id
    candidate_keys = [preferred_key, "Value", "Resistance", "Capacitance", "Inductance", "Name"]
    chosen_idx: Optional[int] = None
    chosen_key = preferred_key
    best_rank = 999

    for idx, (hdr, body, _) in enumerate(records):
        if hdr and body and hdr.get("type") == "ATTR" and str(body.get("parentId", "")) == target_parent_id:
            k = str(body.get("key", ""))
            if k in candidate_keys:
                rank = candidate_keys.index(k)
                if rank < best_rank:
                    best_rank = rank
                    chosen_idx = idx
                    chosen_key = k

    if chosen_idx is None:
        return False, preferred_key

    hdr, body, orig_chosen_line = records[chosen_idx]
    assert hdr is not None and body is not None
    trailing = "|" if orig_chosen_line.rstrip().endswith("|") else ""
    body["value"] = str(new_value)
    new_line = (
        json.dumps(hdr, ensure_ascii=False, separators=(",", ":"))
        + "||"
        + json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        + trailing
    )

    out_lines: list[str] = []
    for idx, (_, _, orig_line) in enumerate(records):
        out_lines.append(new_line if idx == chosen_idx else orig_line)

    file_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return True, chosen_key


def apply_patches_to_eprj3(
    project_path: str | Path,
    patches: list[PatchAction],
    cli_client: Optional[EdaCliClient] = None,
    validate: bool = True,
) -> list[FormatValidationResult]:
    """Apply patches atomically to .esch2 files with backup, format validate gate, and rollback."""
    graph = parse_eprj3_project(project_path)
    if not graph.schematic_files:
        raise MutationError(f"No .esch2 files found in {project_path}")

    modified_files: dict[Path, Path] = {}  # orig -> backup
    validations: list[FormatValidationResult] = []

    with tempfile.TemporaryDirectory(prefix="spiceloop_bak_") as bak_dir:
        bak_root = Path(bak_dir)
        try:
            for patch in patches:
                updated = False
                target_files = (
                    [Path(patch.source_file)]
                    if patch.source_file and Path(patch.source_file).exists()
                    else [Path(f) for f in graph.schematic_files]
                )
                for tf in target_files:
                    if tf not in modified_files:
                        bak = bak_root / f"{len(modified_files)}_{tf.name}"
                        shutil.copy2(tf, bak)
                        modified_files[tf] = bak
                    ok, key_used = _update_esch2_component_value(
                        tf, patch.designator, patch.new_value, patch.attribute_key
                    )
                    if ok:
                        patch.attribute_key = key_used
                        patch.source_file = tf.as_posix()
                        updated = True
                        break
                if not updated:
                    raise MutationError(
                        f"Could not find component {patch.designator} attribute to mutate in {project_path}"
                    )

            if validate:
                client = cli_client or EdaCliClient()
                for tf in modified_files:
                    vres = client.validate_format(tf)
                    validations.append(vres)
                    if not vres.ok:
                        raise MutationError(
                            f"lceda-pro format validate failed for {tf.name}: "
                            f"{vres.error_count} error(s) — {vres.problems[:3]}"
                        )
        except Exception:
            # Rollback every modified file on any failure
            for orig, bak in modified_files.items():
                if bak.exists():
                    shutil.copy2(bak, orig)
            raise

    return validations
