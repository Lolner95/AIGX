#!/usr/bin/env python3
"""aigx-mcp - minimal MCP stdio bridge for AIGX boundary resolution.

This server exposes one tool, `aigx_resolve`, which returns the same structured JSON as:

  python tools/aigx-lint/aigx_lint.py --resolve <path> --root . --format json

It intentionally stays tiny and dependency-free. The MCP client owns the agent workflow; this bridge only
turns AIGX's bounded-output file boundary lookup into a callable tool.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

SERVER_NAME = "aigx-mcp"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18"}
MAX_MESSAGE = 4 * 1024 * 1024


def read_message(stdin):
    raw = stdin.buffer.readline(MAX_MESSAGE + 1)
    if not raw:
        return None
    if len(raw) > MAX_MESSAGE:
        raise ValueError("message exceeds 4 MiB")
    return json.loads(raw.decode("utf-8"))


def write_message(stdout, payload):
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    stdout.buffer.write(raw + b"\n")
    stdout.buffer.flush()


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
    lint_path = Path(__file__).resolve().parents[1] / "aigx-lint" / "aigx_lint.py"
    proc = subprocess.run(
        [sys.executable, str(lint_path), "--resolve", path, "--root", root, "--format", "json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    text = proc.stdout.strip() or proc.stderr.strip()
    try:
        payload = json.loads(text) if text else {}
    except json.JSONDecodeError:
        payload = {"found": False, "path": path, "message": text}
    return proc.returncode, payload


def handle(message, root):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return error_response(None, -32600, "invalid JSON-RPC request")
    method = message.get("method")
    message_id = message.get("id")
    if message_id is None:
        return None
    if not isinstance(message.get("params", {}), dict):
        return error_response(message_id, -32602, "params must be an object")

    if method == "initialize":
        return response(message_id, {
            "protocolVersion": message.get("params", {}).get("protocolVersion") if message.get("params", {}).get("protocolVersion") in SUPPORTED_VERSIONS else PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })

    if method == "notifications/initialized":
        return None

    if method == "tools/list":
        return response(message_id, {"tools": [tool_definition(), {
            "name": "aigx_context", "description": "Return revision-bound context, expanded rules, decisions and evidence for multiple target paths. Requires Node.js.",
            "inputSchema": {"type": "object", "properties": {
                "paths": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 128},
                "task": {"type": "string"}, "budgetTokens": {"type": "integer", "minimum": 1},
                "includeHistory": {"type": "boolean"}}, "required": ["paths"], "additionalProperties": False}}]})

    if method == "ping":
        return response(message_id, {})

    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return error_response(message_id, -32602, "arguments must be an object")
        if name == "aigx_context":
            paths = args.get("paths")
            if not isinstance(paths, list) or not 1 <= len(paths) <= 128 or any(not isinstance(p, str) or not p or p.startswith("-") for p in paths):
                return error_response(message_id, -32602, "provide 1-128 path strings")
            budget = args.get("budgetTokens", 3000)
            if type(budget) is not int or not 1 <= budget <= 1000000 or not isinstance(args.get("task", ""), str):
                return error_response(message_id, -32602, "invalid task or budget")
            cli = Path(__file__).resolve().parents[2] / "packages" / "aigx" / "bin" / "aigx.mjs"
            command = ["node", str(cli), "context", *paths, "--root", root, "--budget-tokens", str(budget), "--task", args.get("task", ""), "--json"]
            if args.get("includeHistory") is True:
                command.append("--history")
            proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=30)
            try:
                payload = json.loads(proc.stdout)
            except ValueError:
                payload = {"error": proc.stderr.strip() or "context resolver failed"}
            return response(message_id, {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": proc.returncode != 0})
        if name != "aigx_resolve":
            return error_response(message_id, -32602, f"unknown tool: {name}")
        path = args.get("path")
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
        try:
            message = read_message(sys.stdin)
        except (ValueError, UnicodeError) as error:
            write_message(sys.stdout, error_response(None, -32700, str(error)))
            return 1
        if message is None:
            break
        try:
            outgoing = handle(message, root)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            outgoing = response(message.get("id"), {"content": [{"type": "text", "text": str(error)}], "isError": True})
        if outgoing is not None:
            write_message(sys.stdout, outgoing)
    return 0


if __name__ == "__main__":
    sys.exit(main())
