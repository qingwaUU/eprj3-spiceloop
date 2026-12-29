"""CLI wrapper for downloading and extracting portable Windows ngspice."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from spiceloop.setup_ngspice import setup_ngspice  # noqa: E402


def main() -> int:
    force = "--force" in sys.argv[1:]
    try:
        setup_ngspice(repo_root=ROOT, force=force)
        return 0
    except Exception as exc:
        print(f"[setup-ngspice] FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
