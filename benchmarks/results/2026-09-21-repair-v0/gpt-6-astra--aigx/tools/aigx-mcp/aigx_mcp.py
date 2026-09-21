#!/usr/bin/env python3
"""Minimal dependency-free MCP stdio bridge for AIGX boundary resolution.

Messages are UTF-8 JSON-RPC objects, one per line. The aigx_resolve tool
returns the structured JSON from aigx-lint --resolve PATH --format json.
"""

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
    raw = stream.readline()
    if raw == b"" or raw == "":
        return None
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    message = json.loads(raw)
    if not isinstance(message, dict):
        raise ValueError("expected one JSON-RPC object per line")
    return message


def write_message(stdout, payload):
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=True) + "\n"
    stream = getattr(stdout, "buffer", stdout)
    if stream is not stdout:
        stream.write(text.encode("utf-8"))
    else:
        try:
            stream.write(text)
        except TypeError:
            stream.write(text.encode("utf-8"))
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
    if not isinstance(path, str) or not path or "\x00" in path:
        return 2, {
            "found": False,
            "path": path if isinstance(path, str) else None,
            "message": "aigx_resolve requires a non-empty string path without NUL characters",
        }
    lint_path = Path(__file__).resolve().parents[1] / "aigx-lint" / "aigx_lint.py"
    try:
        proc = subprocess.run(
            [sys.executable, str(lint_path), "--resolve=" + path,
             "--root", os.fspath(root), "--format", "json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as exc:
        return 2, {"found": False, "path": path, "message": str(exc)}
    text = proc.stdout.strip() or proc.stderr.strip()
    try:
        payload = json.loads(text) if text else {}
    except json.JSONDecodeError:
        payload = {"found": False, "path": path, "message": text}
    return proc.returncode, payload


def handle(message, root):
    if not isinstance(message, dict):
        return error_response(None, -32600, "invalid JSON-RPC request")
    message_id = message.get("id")
    if (isinstance(message_id, bool)
            or (message_id is not None and not isinstance(message_id, (str, int, float)))):
        return error_response(None, -32600, "invalid JSON-RPC request id")
    method = message.get("method")
    if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return error_response(message_id, -32600, "invalid JSON-RPC request")

    # Notifications never receive responses and cannot invoke request-only tools.
    if "id" not in message or method == "notifications/initialized":
        return None

    params = message.get("params", {})
    if not isinstance(params, dict):
        return error_response(message_id, -32602, "params must be an object")

    if method == "initialize":
        requested_version = params.get("protocolVersion", PROTOCOL_VERSION)
        if not isinstance(requested_version, str):
            return error_response(message_id, -32602, "protocolVersion must be a string")
        # This is the supported version, also offered when negotiation is needed.
        version = requested_version if requested_version == PROTOCOL_VERSION else PROTOCOL_VERSION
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
            return error_response(message_id, -32602, "tool arguments must be an object")
        path = args.get("path")
        if not isinstance(path, str) or not path or "\x00" in path:
            return error_response(message_id, -32602,
                                  "aigx_resolve requires a non-empty string path without NUL characters")
        code, payload = resolve_boundary(root, path)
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
        except (json.JSONDecodeError, UnicodeError):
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
