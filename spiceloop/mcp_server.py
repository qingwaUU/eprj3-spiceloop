"""Standard stdio JSON-RPC 2.0 MCP Server exposing SpiceLoop tools."""

from __future__ import annotations

import json
import sys
from typing import Any

from spiceloop.agent.loop import run_analyze, run_heal_loop
from spiceloop.eda.detector import detect_eda
from spiceloop.spice.ngspice_runner import find_ngspice, get_ngspice_version

TOOLS = [
    {
        "name": "spiceloop_doctor",
        "description": "Detect JLCEDA Pro CLI (lceda-pro), ngspice executable, and runtime readiness.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "spiceloop_analyze",
        "description": "Run Stage-1 static guard and SPICE simulation (OP/AC/TRAN/Monte Carlo) on a .eprj3 project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "Path to .eprj3 project or case folder"},
                "spec_path": {"type": "string", "description": "Path to spec.yaml"},
            },
            "required": ["project_path", "spec_path"],
        },
    },
    {
        "name": "spiceloop_heal",
        "description": "Run closed-loop SPICE simulation, root-cause diagnosis, format-validated .eprj3 mutation, and re-verification.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string"},
                "spec_path": {"type": "string"},
                "out_dir": {"type": "string"},
                "provider": {"type": "string", "default": "physics-guided"},
                "max_iters": {"type": "integer", "default": 5},
            },
            "required": ["project_path", "spec_path"],
        },
    },
]


def handle_request(req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "eprj3-spiceloop", "version": "0.1.0"},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        try:
            if name == "spiceloop_doctor":
                eda = detect_eda(probe_bridge=True).to_dict()
                ng = find_ngspice()
                data = {
                    "eda": eda,
                    "ngspice": {"found": bool(ng), "path": ng.as_posix() if ng else None, "version": get_ngspice_version(ng) if ng else None},
                }
            elif name == "spiceloop_analyze":
                rep = run_analyze(args["project_path"], args["spec_path"])
                data = rep.model_dump()
            elif name == "spiceloop_heal":
                rep = run_heal_loop(
                    args["project_path"],
                    args["spec_path"],
                    provider=args.get("provider", "physics-guided"),
                    max_iters=int(args.get("max_iters", 5)),
                    out_dir=args.get("out_dir"),
                )
                data = rep.model_dump()
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {name}"},
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]},
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0
