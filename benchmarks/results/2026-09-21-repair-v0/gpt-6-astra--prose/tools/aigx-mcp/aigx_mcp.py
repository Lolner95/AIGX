#!/usr/bin/env python3
"""aigx-mcp - dependency-free MCP stdio bridge for AIGX resolution.

Each input or output line contains one JSON-RPC object. The aigx_resolve
result contains the same structured JSON as aigx-lint --resolve --format json.
"""

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path

SERVER_NAME = "aigx-mcp"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2024-11-05"


def read_message(stdin):
    """Read one newline-delimited object; return None only at EOF."""
    stream = getattr(stdin, "buffer", stdin)
    while True:
        line = stream.readline()
        if not line:
            return None
        if isinstance(line, bytes):
            line = line.decode("utf-8")
        if not line.strip():
            continue
        message = json.loads(line)
        if not isinstance(message, dict):
            raise ValueError("JSON-RPC message must be an object")
        return message


def write_message(stdout, payload):
    raw = json.dumps(payload, separators=(",", ":"), allow_nan=False) + "\n"
    stream = getattr(stdout, "buffer", None)
    if stream is not None:
        stream.write(raw.encode("utf-8"))
    else:
        stream = stdout
        try:
            stream.write(raw)
        except TypeError:
            stream.write(raw.encode("utf-8"))
    stream.flush()


def response(message_id, result):
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def error_response(message_id, code, message):
    return {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": message}}


def tool_definition():
    return {
        "name": "aigx_resolve",
        "description": (
            "Return the AIGX boundary entry for a repo-relative file path: role, forbid, gotcha, "
            "check ids, and original <file> block."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Repo-relative path of the file about to be edited.",
                }
            },
            "required": ["path"],
        },
    }


def resolve_boundary(root, path):
    if not isinstance(path, str) or not path.strip() or "\x00" in path:
        raise ValueError("aigx_resolve requires a non-empty string path without NUL characters")
    lint_path = Path(__file__).resolve().parents[1] / "aigx-lint" / "aigx_lint.py"
    proc = subprocess.run(
        [sys.executable, str(lint_path), "--resolve=" + path,
         "--root=" + os.fspath(root), "--format", "json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    text = proc.stdout.strip() or proc.stderr.strip()
    try:
        payload = json.loads(text) if text else {}
    except json.JSONDecodeError:
        payload = {"found": False, "path": path, "message": text}
    return proc.returncode, payload


def handle(message, root):
    if not isinstance(message, dict):
        return error_response(None, -32600, "JSON-RPC message must be an object")
    message_id = message.get("id")
    valid_id = (
        message_id is None
        or isinstance(message_id, str)
        or (isinstance(message_id, int) and not isinstance(message_id, bool))
        or (isinstance(message_id, float) and math.isfinite(message_id))
    )
    if not valid_id:
        return error_response(None, -32600, "invalid JSON-RPC id")
    method = message.get("method")
    if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return error_response(message_id, -32600, "invalid JSON-RPC request")

    # Notifications never receive a response and do not invoke tools.
    if "id" not in message or method == "notifications/initialized":
        return None

    params = message.get("params", {})
    if not isinstance(params, dict):
        return error_response(message_id, -32602, "params must be an object")

    if method == "initialize":
        requested = params.get("protocolVersion", PROTOCOL_VERSION)
        if not isinstance(requested, str):
            return error_response(message_id, -32602, "protocolVersion must be a string")
        # Echo the supported requested version; otherwise advertise our version.
        version = requested if requested == PROTOCOL_VERSION else PROTOCOL_VERSION
        return response(message_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })

    if method == "ping":
        return response(message_id, {})

    if method == "tools/list":
        return response(message_id, {"tools": [tool_definition()]})

    if method == "tools/call":
        name = params.get("name")
        if name != "aigx_resolve":
            return error_response(message_id, -32602, f"unknown tool: {name}")
        args = params.get("arguments", {})
        if not isinstance(args, dict):
            return error_response(message_id, -32602, "arguments must be an object")
        path = args.get("path")
        if not isinstance(path, str) or not path.strip() or "\x00" in path:
            return error_response(message_id, -32602,
                                  "aigx_resolve requires a non-empty string path without NUL characters")
        try:
            code, payload = resolve_boundary(root, path)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            code = 2
            payload = {"found": False, "path": path, "message": str(exc)}
        return response(message_id, {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2, sort_keys=True)}],
            "isError": code != 0,
        })

    return error_response(message_id, -32601, f"method not found: {method}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Expose AIGX boundary resolution as an MCP stdio tool.")
    parser.add_argument("--root", default=".", help="repository root to resolve paths against")
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print(f"aigx-mcp: not a directory: {root}", file=sys.stderr)
        return 2

    while True:
        try:
            message = read_message(sys.stdin)
        except (json.JSONDecodeError, UnicodeDecodeError):
            write_message(sys.stdout, error_response(None, -32700, "parse error"))
            continue
        except ValueError as exc:
            write_message(sys.stdout, error_response(None, -32600, str(exc)))
            continue
        if message is None:
            break
        outgoing = handle(message, root)
        if outgoing is not None:
            write_message(sys.stdout, outgoing)
    return 0


if __name__ == "__main__":
    sys.exit(main())
