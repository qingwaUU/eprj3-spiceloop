"""Cross-platform detector for JLCEDA Pro (lceda-pro) / EasyEDA Pro (easyeda-pro) CLI."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


@dataclass
class EdaInstallation:
    ok: bool = False
    distribution: Optional[str] = None
    edition: Optional[str] = None
    product: Optional[str] = None
    install_dir: Optional[str] = None
    executable: Optional[str] = None
    command: Optional[str] = None
    on_path: bool = False
    version: Optional[str] = None
    build_id: Optional[str] = None
    cli_capable: bool = False
    doctor: dict[str, Any] = field(default_factory=dict)
    mode: Optional[str] = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "distribution": self.distribution,
            "edition": self.edition,
            "product": self.product,
            "installDir": self.install_dir,
            "executable": self.executable,
            "command": self.command,
            "onPath": self.on_path,
            "version": self.version,
            "buildId": self.build_id,
            "cliCapable": self.cli_capable,
            "doctor": self.doctor,
            "mode": self.mode,
            "warnings": self.warnings,
        }


def _extract_json_envelope(text: str) -> Optional[dict[str, Any]]:
    text = text.strip()
    if not text:
        return None
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _windows_registry_candidates() -> list[Path]:
    if sys.platform != "win32":
        return []
    candidates: list[Path] = []
    try:
        import winreg

        roots = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]
        for hkey, subkey_path in roots:
            try:
                with winreg.OpenKey(hkey, subkey_path) as root:
                    count, _, _ = winreg.QueryInfoKey(root)
                    for i in range(count):
                        try:
                            name = winreg.EnumKey(root, i)
                            with winreg.OpenKey(root, name) as item:
                                disp, _ = winreg.QueryValueEx(item, "DisplayName")
                                if any(k in str(disp) for k in ("嘉立创EDA", "EasyEDA Pro", "LCEDA Pro")):
                                    loc, _ = winreg.QueryValueEx(item, "InstallLocation")
                                    if loc:
                                        p = Path(str(loc))
                                        for exe_name in ("lceda-pro.exe", "easyeda-pro.exe"):
                                            exe = p / exe_name
                                            if exe.exists():
                                                candidates.append(exe)
                        except OSError:
                            continue
            except OSError:
                continue
    except ImportError:
        pass
    return candidates


def _common_candidates() -> list[Path]:
    found: list[Path] = []
    env_override = os.environ.get("LCEDA_PRO_PATH") or os.environ.get("EASYEDA_PRO_PATH")
    if env_override:
        p = Path(env_override)
        if p.exists():
            found.append(p)

    for cmd in ("lceda-pro", "easyeda-pro"):
        which = shutil.which(cmd)
        if which:
            found.append(Path(which))

    if sys.platform == "win32":
        found.extend(_windows_registry_candidates())
        common = [
            r"D:\lceda-pro\lceda-pro.exe",
            r"C:\lceda-pro\lceda-pro.exe",
            r"C:\Program Files\lceda-pro\lceda-pro.exe",
            r"C:\Program Files\LCEDA-Pro\lceda-pro.exe",
            r"C:\Program Files\EasyEDA Pro\easyeda-pro.exe",
            r"D:\easyeda-pro\easyeda-pro.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\lceda-pro\lceda-pro.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\easyeda-pro\easyeda-pro.exe"),
        ]
        for c in common:
            p = Path(c)
            if p.exists():
                found.append(p)
    elif sys.platform == "darwin":
        for app in (
            "/Applications/LCEDA-Pro.app/Contents/MacOS/LCEDA-Pro",
            "/Applications/EasyEDA-Pro.app/Contents/MacOS/EasyEDA-Pro",
        ):
            p = Path(app)
            if p.exists():
                found.append(p)
    else:
        for loc in ("/opt/lceda-pro/lceda-pro", "/opt/easyeda-pro/easyeda-pro"):
            p = Path(loc)
            if p.exists():
                found.append(p)

    # Deduplicate preserving order
    unique: list[Path] = []
    seen: set[str] = set()
    for p in found:
        key = str(p.resolve()).lower()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def detect_eda(probe_bridge: bool = True, timeout: int = 15) -> EdaInstallation:
    """Detect installed JLCEDA Pro / EasyEDA Pro CLI client."""
    candidates = _common_candidates()
    if not candidates:
        return EdaInstallation(
            ok=False,
            warnings=["No JLCEDA Pro / EasyEDA Pro desktop client (v4.1.70+) detected."],
        )

    exe = candidates[0]
    name_low = exe.name.lower()
    is_mainland = "lceda" in name_low
    distribution = "lceda-pro" if is_mainland else "easyeda-pro"
    edition = "mainland" if is_mainland else "international"
    product = "JLCEDA Pro" if is_mainland else "EasyEDA Pro"
    on_path = shutil.which(distribution) is not None

    inst = EdaInstallation(
        ok=True,
        distribution=distribution,
        edition=edition,
        product=product,
        install_dir=exe.parent.as_posix(),
        executable=exe.as_posix(),
        command=distribution,
        on_path=on_path,
    )
    if not on_path:
        inst.warnings.append(f"{distribution} is not on PATH; using absolute path {inst.executable}")

    # Probe --help for exact version and CLI capability
    try:
        res = subprocess.run(
            [str(exe), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        out = (res.stdout or "") + "\n" + (res.stderr or "")
        m = re.search(r"(JLCEDA Pro|EasyEDA Pro)\s+([0-9]+\.[0-9]+\.[0-9]+)(?:\.([0-9a-fA-F]+))?", out)
        if m:
            inst.version = m.group(2)
            inst.build_id = m.group(3)
            inst.cli_capable = True
        elif "Usage:" in out:
            inst.cli_capable = True
    except Exception as exc:
        inst.warnings.append(f"Failed to probe --help: {exc}")

    if probe_bridge and inst.cli_capable:
        try:
            doc_res = subprocess.run(
                [str(exe), "doctor"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            env = _extract_json_envelope((doc_res.stdout or "") + "\n" + (doc_res.stderr or ""))
            if env and env.get("ok"):
                inst.doctor = env.get("value") or {}
        except Exception as exc:
            inst.warnings.append(f"Failed to probe doctor: {exc}")

        try:
            mode_res = subprocess.run(
                [str(exe), "mode", "query"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            env = _extract_json_envelope((mode_res.stdout or "") + "\n" + (mode_res.stderr or ""))
            if env and env.get("ok"):
                inst.mode = (env.get("value") or {}).get("mode")
        except Exception as exc:
            inst.warnings.append(f"Failed to probe mode query: {exc}")

    return inst
