#!/usr/bin/env python3
"""Minimal line-delimited JSON-RPC MCP bridge for AIGX resolution."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

SERVER_NAME = "aigx-mcp"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2024-11-05"


def _reader(stream):
    return getattr(stream, "buffer", stream)


def read_message(stdin):
    """Read one JSON-RPC object per line; malformed JSON is returned as a marker."""
    stream = _reader(stdin)
    while True:
        line = stream.readline()
        if not line:
            return None
        if isinstance(line, bytes):
            line = line.decode("utf-8", errors="replace")
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except (TypeError, ValueError) as exc:
            return {"_parse_error": str(exc)}


def write_message(stdout, payload):
    stream = _reader(stdout)
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n"
    try:
        stream.write(raw.encode("utf-8"))
    except TypeError:
        stream.write(raw)
    stream.flush()


def response(message_id, result):
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def error_response(message_id, code, message):
    return {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": message}}


def tool_definition():
    return {
        "name": "aigx_resolve",
        "description": "Return the AIGX boundary entry for a repository-relative file path.",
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
            check=False,
        )
    except OSError as exc:
        return 2, {"found": False, "path": path, "message": "could not run aigx-lint: {}".format(exc)}
    text = process.stdout.strip() or process.stderr.strip()
    try:
        payload = json.loads(text) if text else {"found": False, "path": path, "message": "aigx-lint returned no response"}
    except (TypeError, ValueError):
        payload = {"found": False, "path": path, "message": text or "invalid aigx-lint response"}
    return process.returncode, payload


def _invalid(message, message_id, has_id):
    return error_response(message_id, -32600, message) if has_id else None


def handle(message, root):
    if not isinstance(message, dict):
        return error_response(None, -32600, "invalid request")
    if "_parse_error" in message:
        return error_response(None, -32700, "parse error")
    has_id = "id" in message
    message_id = message.get("id")
    if message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _invalid("invalid request", message_id, has_id)
    method = message["method"]
    if method == "initialize":
        params = message.get("params", {})
        if not isinstance(params, dict):
            return error_response(message_id, -32602, "initialize params must be an object") if has_id else None
        requested = params.get("protocolVersion")
        if requested is not None and requested != PROTOCOL_VERSION:
            return error_response(message_id, -32602, "unsupported protocol version: {}".format(requested)) if has_id else None
        result = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}}, "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}}
        return response(message_id, result) if has_id else None
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return response(message_id, {}) if has_id else None
    if method == "tools/list":
        return response(message_id, {"tools": [tool_definition()]}) if has_id else None
    if method == "tools/call":
        params = message.get("params")
        if not isinstance(params, dict):
            return error_response(message_id, -32602, "tools/call params must be an object") if has_id else None
        name = params.get("name")
        arguments = params.get("arguments")
        if name != "aigx_resolve":
            return error_response(message_id, -32602, "unknown tool: {}".format(name)) if has_id else None
        if not isinstance(arguments, dict):
            return error_response(message_id, -32602, "aigx_resolve arguments must be an object") if has_id else None
        path = arguments.get("path")
        if not isinstance(path, str) or not path:
            return error_response(message_id, -32602, "aigx_resolve requires a non-empty string path") if has_id else None
        code, payload = resolve_boundary(root, path)
        result = {"content": [{"type": "text", "text": json.dumps(payload, indent=2, sort_keys=True)}], "isError": code != 0}
        return response(message_id, result) if has_id else None
    return error_response(message_id, -32601, "method not found: {}".format(method)) if has_id else None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Expose AIGX boundary resolution as an MCP stdio tool.")
    parser.add_argument("--root", default=".", help="repository root to resolve paths against")
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print("aigx-mcp: not a directory: {}".format(root), file=sys.stderr)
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
