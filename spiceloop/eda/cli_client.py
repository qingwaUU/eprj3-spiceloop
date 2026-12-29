"""Reliable Python wrapper around JLCEDA Pro / EasyEDA Pro CLI."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

from spiceloop.eda.detector import EdaInstallation, _extract_json_envelope, detect_eda
from spiceloop.models import FormatValidationResult

RESERVED_COMPONENT_KEYS = frozenset(
    {
        "Symbol",
        "SymbolName",
        "Device",
        "DeviceName",
        "Devices",
        "Footprint",
        "FootprintName",
        "Footprints",
        "Unique ID",
    }
)


class EdaCliError(RuntimeError):
    """Raised when an lceda-pro CLI operation fails."""


class EdaCliClient:
    def __init__(self, executable: Optional[str] = None, timeout: int = 60) -> None:
        self.timeout = timeout
        if executable:
            self.executable = executable
            self.installation = None
        else:
            inst: EdaInstallation = detect_eda(probe_bridge=False)
            if not inst.ok or not inst.executable:
                raise EdaCliError(
                    "JLCEDA Pro / EasyEDA Pro CLI not found. Install v4.1.70+ or pass executable path."
                )
            self.executable = inst.executable
            self.installation = inst

    def _run(self, args: list[str], timeout: Optional[int] = None) -> dict[str, Any]:
        cmd = [self.executable, *args]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout or self.timeout,
        )
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        env = _extract_json_envelope(combined)
        if env is None:
            raise EdaCliError(
                f"lceda-pro returned non-JSON output (rc={proc.returncode}): {combined.strip()[:500]}"
            )
        return env

    def doctor(self) -> dict[str, Any]:
        env = self._run(["doctor"], timeout=15)
        if not env.get("ok"):
            raise EdaCliError(f"doctor failed: {env.get('error')}")
        return env.get("value") or {}

    def mode_query(self) -> str:
        env = self._run(["mode", "query"], timeout=15)
        if not env.get("ok"):
            raise EdaCliError(f"mode query failed: {env.get('error')}")
        return str((env.get("value") or {}).get("mode", "UNKNOWN"))

    def validate_format(
        self, file_path: str | Path, lenient: bool = False, max_problems: int = 50
    ) -> FormatValidationResult:
        """Run `lceda-pro format validate --file <path>` checking both top-level & nested ok."""
        p = Path(file_path).resolve()
        args = ["format", "validate", "--file", p.as_posix(), "--max-problems", str(max_problems)]
        if lenient:
            args.extend(["--lenient", "true"])

        env = self._run(args, timeout=30)
        if not env.get("ok"):
            err = env.get("error") or {}
            return FormatValidationResult(
                ok=False,
                file_path=p.as_posix(),
                error_count=1,
                problems=[{"severity": "ERROR", "message": str(err)}],
                raw=env,
            )

        val = env.get("value") or {}
        summary = val.get("summary") or {}
        nested_ok = bool(val.get("ok", False))
        err_count = int(summary.get("errors", summary.get("errorCount", 0 if nested_ok else 1)))
        warn_count = int(summary.get("warnings", summary.get("warningCount", 0)))
        problems = val.get("problems") or []
        return FormatValidationResult(
            ok=nested_ok and err_count == 0,
            file_path=p.as_posix(),
            error_count=err_count,
            warning_count=warn_count,
            problems=problems,
            raw=env,
        )

    def session_list(self) -> list[dict[str, Any]]:
        env = self._run(["session", "list"], timeout=15)
        if not env.get("ok"):
            raise EdaCliError(f"session list failed: {env.get('error')}")
        return list(env.get("value") or [])

    def open_session(
        self,
        project_path: Optional[str | Path] = None,
        headless: bool = True,
        mode: Optional[str] = None,
    ) -> dict[str, Any]:
        args = ["open", "--headless", "true" if headless else "false"]
        if project_path:
            args.extend(["--path", Path(project_path).resolve().as_posix()])
        if mode:
            args.extend(["--mode", mode])
        env = self._run(args, timeout=90)
        if not env.get("ok"):
            raise EdaCliError(f"open session failed: {env.get('error')}")
        return env.get("value") or {}

    def close_session(self, session_id: str, destroy: bool = True) -> dict[str, Any]:
        args = ["session", "close", "--session", session_id]
        if destroy:
            args.append("--destroy")
        env = self._run(args, timeout=30)
        if not env.get("ok"):
            raise EdaCliError(f"session close failed: {env.get('error')}")
        return env.get("value") or {}

    def invoke_js(
        self,
        session_id: str,
        js_code: str,
        args: Optional[dict[str, Any]] = None,
        timeout_ms: int = 60000,
    ) -> Any:
        """Invoke async JavaScript in an editor session via --code-file (avoids Windows 32KB limit)."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".js", encoding="utf-8", delete=False
        ) as tf:
            tf.write(js_code)
            code_file = Path(tf.name)
        try:
            cli_args = [
                "invoke",
                "--session",
                session_id,
                "--code-file",
                code_file.as_posix(),
                "--timeout",
                str(timeout_ms),
            ]
            if args is not None:
                cli_args.extend(["--args", json.dumps(args, ensure_ascii=False)])
            env = self._run(cli_args, timeout=max(30, int(timeout_ms / 1000) + 15))
            if not env.get("ok"):
                raise EdaCliError(f"invoke failed: {env.get('error')}")
            return env.get("value")
        finally:
            code_file.unlink(missing_ok=True)

    def get_project_identity(self, session_id: str) -> dict[str, str]:
        code = """
await eda.dmt_Project.waitForReady(undefined, 30000).catch(() => false);
const proj = await eda.dmt_Project.getCurrentProjectInfo();
if (!proj) throw new Error('No open project in session');
const schs = (await eda.dmt_Schematic.getAllSchematicsInfo()) || [];
if (!schs.length) throw new Error('No schematic found in project');
const sch = schs[0];
const pages = sch.page || [];
const page = pages[0];
if (!page) throw new Error('No schematic page found');
return {
  projectId: proj.uuid,
  projectName: proj.name,
  schematicName: sch.name,
  pageName: page.name,
  pageUuid: page.uuid
};
"""
        return self.invoke_js(session_id, code)

    def get_editor_runtime_info(self, session_id: str) -> dict[str, Any]:
        code = """
return {
  version: eda.sys_Environment.getEditorCurrentVersion(),
  isClient: eda.sys_Environment.isClient(),
  isHalfOfflineMode: eda.sys_Environment.isHalfOfflineMode(),
  projectsPaths: await eda.sys_FileSystem.getProjectsPaths().catch(() => [])
};
"""
        return dict(self.invoke_js(session_id, code) or {})

    def export_schematic_png_b64(self, session_id: str) -> str:
        code = """
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 30000 }).catch(() => null);
const file = await eda.sch_ManufactureData.getPngFile().catch(() => null);
if (!file) return '';
const b64 = await new Promise((resolve) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result || '').split(',')[1] || '');
  reader.onerror = () => resolve('');
  reader.readAsDataURL(file);
});
return b64;
"""
        return str(self.invoke_js(session_id, code) or "")

    def export_netlist_json(self, session_id: str) -> str:
        code = """
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(() => null);
const text = await eda.sch_Netlist.getNetlist('JLCEDA');
return text || '';
"""
        return str(self.invoke_js(session_id, code) or "")

    def export_ngspice_netlist(self, session_id: str, file_name: str = "spiceloop_export") -> str:
        code = """
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(() => null);
const file = await eda.sch_ManufactureData.getSimulationNetlistFile(__CLI__.args.fileName, 'Ngspice');
if (!file) return '';
return await file.text();
"""
        return str(self.invoke_js(session_id, code, args={"fileName": file_name}) or "")

    def run_schematic_drc(self, session_id: str) -> list[dict[str, Any]]:
        code = """
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(() => null);
const violations = await eda.sch_Drc.check(true, false, true);
return Array.isArray(violations) ? violations : [];
"""
        res = self.invoke_js(session_id, code)
        return list(res) if isinstance(res, list) else []

    def update_component_value(
        self,
        session_id: str,
        identity: dict[str, str],
        designator: str,
        new_value: str,
        property_key: str = "Value",
    ) -> dict[str, Any]:
        """Update a component property via SCH_SourcePrimitiveComponent.update and wait for barriers."""
        if property_key in RESERVED_COMPONENT_KEYS:
            raise EdaCliError(
                f"Property key '{property_key}' is reserved by SCH_SourcePrimitiveComponent.update."
            )
        code = """
const { projectId, schematicName, pageName, designator, newValue, propertyKey } = __CLI__.args;
const got = await eda.sch_SourcePrimitiveComponent.get({ projectId, schematicName, pageName, designator });
if (!got.ok) throw new Error(`${got.error.code}: ${got.error.message}`);
const detail = got.value;
const rawProps = detail.properties || {};
const reserved = new Set(['Symbol','SymbolName','Device','DeviceName','Devices','Footprint','FootprintName','Footprints','Unique ID']);
const nextProps = {};
for (const [k, v] of Object.entries(rawProps)) {
  if (!reserved.has(k) && v !== undefined && v !== null) nextProps[k] = String(v);
}
nextProps[propertyKey] = String(newValue);
const upd = await eda.sch_SourcePrimitiveComponent.update({
  projectId,
  schematicName,
  pageName,
  primitiveId: detail.primitiveId,
  properties: nextProps
});
if (!upd.ok) throw new Error(`${upd.error.code}: ${upd.error.message}`);
const persisted = await eda.sch_SourceDocument.waitForPersistReady({ projectId, timeoutMs: 60000 });
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(() => null);
return { updated: upd.value, persisted };
"""
        payload = {
            "projectId": identity["projectId"],
            "schematicName": identity["schematicName"],
            "pageName": identity["pageName"],
            "designator": designator,
            "newValue": new_value,
            "propertyKey": property_key,
        }
        return dict(self.invoke_js(session_id, code, args=payload) or {})
