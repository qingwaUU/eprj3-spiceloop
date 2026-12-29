"""Download and extract official portable 64-bit Windows ngspice into .tools/ngspice/."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

import httpx
import py7zr

CANDIDATE_URLS = [
    "https://downloads.sourceforge.net/project/ngspice/ng-spice-rework/47/ngspice-47_64.7z",
    "https://downloads.sourceforge.net/project/ngspice/ng-spice-rework/46/ngspice-46_64.7z",
    "https://downloads.sourceforge.net/project/ngspice/ng-spice-rework/45.2/ngspice-45.2_64.7z",
    "https://downloads.sourceforge.net/project/ngspice/ng-spice-rework/44.2/ngspice-44.2_64.7z",
    "https://downloads.sourceforge.net/project/ngspice/ng-spice-rework/44/ngspice-44_64.7z",
    "https://downloads.sourceforge.net/project/ngspice/ng-spice-rework/43/ngspice-43_64.7z",
]

SF_RSS_URL = "https://sourceforge.net/projects/ngspice/rss?path=/ng-spice-rework"


def find_existing_ngspice(tools_dir: Path) -> Optional[Path]:
    if not tools_dir.exists():
        return None
    for name in ("ngspice_con.exe", "ngspice.exe"):
        matches = list(tools_dir.rglob(name))
        if matches:
            return matches[0]
    return None


def discover_rss_urls() -> list[str]:
    urls: list[str] = []
    try:
        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            resp = client.get(SF_RSS_URL, headers={"User-Agent": "SpiceLoop-Setup/0.1"})
            if resp.status_code == 200:
                found = re.findall(
                    r"https://sourceforge\.net/projects/ngspice/files/ng-spice-rework/[^\"'<>\s]*_64\.7z/download",
                    resp.text,
                )
                for u in found:
                    if u not in urls:
                        urls.append(u)
    except Exception:
        pass
    return urls


def download_archive(url: str, dest: Path) -> bool:
    print(f"[setup-ngspice] Trying: {url}", flush=True)
    try:
        with httpx.Client(
            timeout=httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0),
            follow_redirects=True,
        ) as client:
            with client.stream(
                "GET", url, headers={"User-Agent": "curl/8.4.0", "Accept": "*/*"}
            ) as resp:
                if resp.status_code != 200:
                    print(f"[setup-ngspice] HTTP {resp.status_code}", flush=True)
                    return False
                ct = resp.headers.get("content-type", "").lower()
                if "text/html" in ct:
                    print(f"[setup-ngspice] Unexpected HTML response ({ct})", flush=True)
                    return False
                total = int(resp.headers.get("content-length") or 0)
                downloaded = 0
                with dest.open("wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=131072):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                if downloaded < 1_000_000:
                    print(f"[setup-ngspice] File too small ({downloaded} bytes), skipping", flush=True)
                    return False
                size_mb = downloaded / (1024 * 1024)
                print(
                    f"[setup-ngspice] Downloaded {size_mb:.2f} MB (expected {total / (1024 * 1024):.2f} MB)",
                    flush=True,
                )
                return True
    except Exception as exc:
        print(f"[setup-ngspice] Error downloading {url}: {exc}", flush=True)
        return False


def setup_ngspice(repo_root: Optional[Path] = None, force: bool = False) -> Path:
    if repo_root is None:
        repo_root = Path(__file__).resolve().parent.parent
    tools_dir = repo_root / ".tools" / "ngspice"

    if not force:
        existing = find_existing_ngspice(tools_dir)
        if existing:
            print(f"[setup-ngspice] Already installed: {existing}", flush=True)
            return existing

    if sys.platform != "win32":
        sys_bin = shutil.which("ngspice")
        if sys_bin:
            return Path(sys_bin)
        raise RuntimeError(
            "Automated ngspice setup is intended for Windows. On Linux/macOS please install via "
            "apt/brew (e.g., `apt install ngspice` or `brew install ngspice`)."
        )

    candidates = CANDIDATE_URLS + [
        u.replace("https://sourceforge.net/projects/", "https://downloads.sourceforge.net/project/")
        .replace("/files/", "/")
        .removesuffix("/download")
        for u in discover_rss_urls()
        if "_dll_" not in u and "_fftw_" not in u
    ]
    seen: set[str] = set()
    ordered = [u for u in candidates if not (u in seen or seen.add(u))]

    with tempfile.TemporaryDirectory(prefix="spiceloop_ngspice_") as tmp:
        archive = Path(tmp) / "ngspice_64.7z"
        success = False
        for url in ordered:
            if download_archive(url, archive):
                success = True
                break
        if not success:
            raise RuntimeError(
                "Could not download portable Windows ngspice from SourceForge. "
                "Please manually download ngspice-XX_64.7z from https://sourceforge.net/projects/ngspice/files/ "
                f"and extract it into {tools_dir}."
            )

        if tools_dir.exists():
            shutil.rmtree(tools_dir)
        tools_dir.mkdir(parents=True, exist_ok=True)
        print(f"[setup-ngspice] Extracting to {tools_dir} ...", flush=True)
        with py7zr.SevenZipFile(archive, mode="r") as z:
            z.extractall(path=tools_dir)

    exe = find_existing_ngspice(tools_dir)
    if not exe:
        raise RuntimeError(f"Extraction succeeded but ngspice executable not found under {tools_dir}")

    ver = subprocess.run([str(exe), "-v"], capture_output=True, text=True, timeout=15)
    print(f"[setup-ngspice] Installed: {exe}", flush=True)
    print(f"[setup-ngspice] Version output:\n{(ver.stdout or ver.stderr).strip()[:400]}", flush=True)
    return exe
