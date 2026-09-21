#!/usr/bin/env python3
"""Minimal MCP stdio bridge for AIGX boundary resolution."""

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
    stream = getattr(stdin, "buffer", stdin)
    while True:
        line = stream.readline()
        if not line:
            return None
        if isinstance(line, bytes):
            line = line.decode("utf-8")
        line = line.strip()
        if line:
            return json.loads(line)


def write_message(stdout, payload):
    raw = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
    stream = getattr(stdout, "buffer", stdout)
    try:
        stream.write(raw)
    except TypeError:
        stream.write(raw.decode("utf-8"))
    stream.flush()


def response(message_id, result):
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def error_response(message_id, code, message):
    return {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": message}}


def tool_definition():
    return {
        "name": "aigx_resolve",
        "description": "Return the AIGX boundary entry for a repo-relative file path: role, forbid, gotcha, check ids, and original <file> block.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Repo-relative path of the file about to be edited."}},
            "required": ["path"],
        },
    }


def resolve_boundary(root, path):
    lint_path = Path(__file__).resolve().parents[1] / "aigx-lint" / "aigx_lint.py"
    try:
        process = subprocess.run(
            [sys.executable, str(lint_path), "--resolve", path, "--root", root, "--format", "json"],
            capture_output=True,
            text=True,
        )
    except (OSError, ValueError) as exc:
        return 2, {"found": False, "path": path, "message": str(exc)}
    output = process.stdout.strip() or process.stderr.strip()
    try:
        payload = json.loads(output) if output else {}
    except json.JSONDecodeError:
        payload = {"found": False, "path": path, "message": output}
    return process.returncode, payload


def invalid_request(message, code, detail):
    return error_response(message.get("id"), code, detail) if "id" in message else None


def handle(message, root):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return error_response(None, -32600, "invalid JSON-RPC request")
    method = message.get("method")
    has_id = "id" in message
    message_id = message.get("id")
    params = message.get("params")

    if method == "initialize":
        if params is not None and not isinstance(params, dict):
            return invalid_request(message, -32602, "initialize params must be an object")
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        if requested is not None and requested != PROTOCOL_VERSION:
            return invalid_request(message, -32602, f"unsupported protocol version: {requested}")
        return response(message_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }) if has_id else None

    if method == "notifications/initialized":
        return None

    if method == "ping":
        return response(message_id, {}) if has_id else None

    if method == "tools/list":
        return response(message_id, {"tools": [tool_definition()]}) if has_id else None

    if method == "tools/call":
        if not isinstance(params, dict):
            return invalid_request(message, -32602, "tools/call params must be an object")
        name = params.get("name")
        arguments = params.get("arguments", {})
        if name != "aigx_resolve":
            return invalid_request(message, -32602, f"unknown tool: {name}")
        if not isinstance(arguments, dict):
            return invalid_request(message, -32602, "tool arguments must be an object")
        path = arguments.get("path")
        if not isinstance(path, str) or not path:
            return invalid_request(message, -32602, "aigx_resolve requires a non-empty string path")
        code, payload = resolve_boundary(root, path)
        result = {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2, sort_keys=True)}],
            "isError": code != 0,
        }
        return response(message_id, result) if has_id else None

    if not has_id:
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
        try:
            message = read_message(sys.stdin)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            write_message(sys.stdout, error_response(None, -32700, "parse error"))
            continue
        if message is None:
            break
        outgoing = handle(message, root)
        if outgoing is not None:
            write_message(sys.stdout, outgoing)
    return 0


if __name__ == "__main__":
    sys.exit(main())
