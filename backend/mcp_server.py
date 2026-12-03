"""MCP server over stdio.

Same tool catalog as the HTTP API (guide SS4.1). Implemented as raw JSON-RPC 2.0
on newline-delimited stdin/stdout so it has no SDK dependency and can be tested
without spawning a subprocess.

Register with an agent, for example:
    {"mcpServers": {"skeaberg": {"command": ".venv/bin/python", "args": ["-m", "backend.mcp_server"]}}}
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from backend.core.config import settings
from backend.core.logging import configure_logging
from backend.tools.catalog import ToolError, call_tool, mcp_tool_list

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "skeaberg-terminal", "version": "0.1.0"}


def _error(msg_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle(request: dict[str, Any]) -> dict[str, Any] | None:
    method = request.get("method")
    msg_id = request.get("id")
    params = request.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method in {"notifications/initialized", "initialized"}:
        return None  # notification: no response

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": mcp_tool_list()}}

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return _error(msg_id, -32602, "arguments must be an object")
        try:
            payload = call_tool(name, args)
        except ToolError as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error": exc.code, "message": exc.message})}],
                    "isError": True,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload, default=str)}],
                "isError": False,
            },
        }

    return _error(msg_id, -32601, f"method not found: {method}")


def serve(stdin: TextIO, stdout: TextIO) -> None:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            stdout.write(json.dumps(_error(None, -32700, "parse error")) + "\n")
            stdout.flush()
            continue

        response = handle(request)
        if response is not None:
            stdout.write(json.dumps(response, default=str) + "\n")
            stdout.flush()


def main() -> None:
    configure_logging()
    if "--print-config" in sys.argv:
        cfg = {
            "mcpServers": {
                "skeaberg": {
                    "command": ".venv/bin/python",
                    "args": ["-m", "backend.mcp_server"],
                    "env": {"SKEABERG_PROVIDER": settings().provider},
                }
            }
        }
        print(json.dumps(cfg, indent=2))
        return
    serve(sys.stdin, sys.stdout)


if __name__ == "__main__":
    main()
