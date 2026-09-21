#!/usr/bin/env python3
"""aigx-mcp - minimal line-oriented MCP stdio bridge for AIGX resolution."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

SERVER_NAME = "aigx-mcp"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2024-11-05"


def read_message(stdin):
    while True:
        line = stdin.readline()
        if not line:
            return None
        if isinstance(line, bytes):
            line = line.decode("utf-8", errors="replace")
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except (TypeError, ValueError):
            return {"__aigx_parse_error__": True}


def write_message(stdout, payload):
    raw = json.dumps(payload, separators=(",", ":")) + "\n"
    try:
        stdout.write(raw)
    except TypeError:
        target = getattr(stdout, "buffer", stdout)
        target.write(raw.encode("utf-8"))
    stdout.flush()


def response(message_id, result):
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def error_response(message_id, code, message):
    return {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": message}}


def tool_definition():
    return {
        "name": "aigx_resolve",
        "description": "Return the AIGX boundary entry for a repo-relative file path.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Repo-relative path of the file about to be edited."}
            },
            "required": ["path"],
        },
    }


def resolve_boundary(root, path):
    lint_path = Path(__file__).resolve().parents[1] / "aigx-lint" / "aigx_lint.py"
    try:
        proc = subprocess.run(
            [sys.executable, str(lint_path), "--resolve", path, "--root", root, "--format", "json"],
            capture_output=True,
            text=True,
        )
    except (OSError, ValueError) as exc:
        return 2, {"found": False, "path": path, "message": str(exc)}
    output = proc.stdout.strip() or proc.stderr.strip()
    try:
        payload = json.loads(output) if output else {}
    except (TypeError, ValueError):
        payload = {"found": False, "path": path, "message": output}
    return proc.returncode, payload


def handle(message, root):
    if not isinstance(message, dict):
        return error_response(None, -32600, "invalid request")
    if message.get("__aigx_parse_error__"):
        return error_response(None, -32700, "parse error")
    method = message.get("method")
    message_id = message.get("id")
    if method == "initialize":
        return response(message_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return response(message_id, {})
    if method == "tools/list":
        return response(message_id, {"tools": [tool_definition()]})
    if method == "tools/call":
        params = message.get("params")
        if not isinstance(params, dict):
            return error_response(message_id, -32602, "tools/call params must be an object")
        name = params.get("name")
        arguments = params.get("arguments", {})
        if name != "aigx_resolve":
            return error_response(message_id, -32602, f"unknown tool: {name}")
        if not isinstance(arguments, dict):
            return error_response(message_id, -32602, "tool arguments must be an object")
        path = arguments.get("path")
        if not isinstance(path, str) or not path:
            return error_response(message_id, -32602, "aigx_resolve requires a non-empty string path")
        code, payload = resolve_boundary(root, path)
        return response(message_id, {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2, sort_keys=True)}],
            "isError": code != 0,
        })
    if message_id is None:
        return None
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
        message = read_message(sys.stdin)
        if message is None:
            break
        outgoing = handle(message, root)
        if outgoing is not None:
            write_message(sys.stdout, outgoing)
    return 0


if __name__ == "__main__":
    sys.exit(main())
