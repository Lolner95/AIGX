#!/usr/bin/env python3
"""Validate and resolve hierarchical AIGX genomes (Python 3.8+ stdlib only)."""

__version__ = "1.2.0"

import argparse
import json
import os
import re
import sys

RULE_RE = re.compile(r'<rule\s+id="([^"]+)"')
FILE_BLOCK_RE = re.compile(r"<file\b[^>]*>.*?</file>", re.DOTALL)
PATH_ATTR_RE = re.compile(r'<file\b[^>]*\bpath="([^"]+)"')
DOMAIN_ATTR_RE = re.compile(r'<file\b[^>]*\bdomain="([^"]+)"')
CHECK_RE = re.compile(r"<check>(.*?)</check>", re.DOTALL)
FORBID_RE = re.compile(r"<forbid\b")
FORBID_TEXT_RE = re.compile(r"<forbid\b([^>]*)>(.*?)</forbid>", re.DOTALL)
GOTCHA_TEXT_RE = re.compile(r"<gotcha\b([^>]*)>(.*?)</gotcha>", re.DOTALL)
ROLE_TEXT_RE = re.compile(r"<role>(.*?)</role>", re.DOTALL)
PRI_ATTR_RE = re.compile(r'\bpri="([^"]+)"')
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
SKIP_DIRS = {".git", "node_modules", "dist", "build", "__pycache__", ".venv", "venv"}
NON_CONCERN = {"files.aigx", "protocol.aigx", "product.aigx"}


def to_posix(path):
    return path.replace("\\", "/")


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def semantic_text(path):
    return COMMENT_RE.sub("", read(path))


def text_content(value):
    return re.sub(r"\s+", " ", value).strip()


def priority(attrs):
    match = PRI_ATTR_RE.search(attrs or "")
    return match.group(1) if match else None


def normalize_resolver_path(path):
    """Return a safe canonical repository-relative POSIX path, or an error message."""
    if not isinstance(path, str) or not path or not path.strip():
        return None, "path must be a non-empty repository-relative path"
    raw = to_posix(path)
    if os.path.isabs(path) or raw.startswith("/") or raw.startswith("//"):
        return None, "absolute and UNC paths are not allowed"
    if re.match(r"^[A-Za-z]:", raw):
        return None, "drive-qualified paths are not allowed"

    parts = raw.split("/")
    if any(part == ".." for part in parts):
        return None, "path traversal is not allowed"
    clean = [part for part in parts if part not in ("", ".")]
    if not clean:
        return None, "empty and dot-only paths are not allowed"
    return "/".join(clean), None


def physical_path_is_within(root, relative):
    """Reject a symlink/junction escape, including through an existing new-file parent."""
    root_real = os.path.realpath(root)
    candidate = os.path.join(root, *relative.split("/"))
    probe = candidate
    while not os.path.lexists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            return False
        probe = parent
    probe_real = os.path.realpath(probe)
    try:
        return os.path.commonpath((os.path.normcase(root_real), os.path.normcase(probe_real))) == os.path.normcase(root_real)
    except ValueError:
        return False


def safe_path(root, path):
    relative, error = normalize_resolver_path(path)
    if error:
        return None, error
    if not physical_path_is_within(root, relative):
        return None, "path escapes the repository through a symlink or junction"
    return relative, None


def load_ignores(root, cli_excludes):
    ignores = list(cli_excludes or [])
    ignore_file = os.path.join(root, ".aigxignore")
    if os.path.exists(ignore_file):
        for line in read(ignore_file).splitlines():
            value = line.split("#", 1)[0].strip().rstrip("/")
            if value:
                ignores.append(value)
    normalized = []
    for value in ignores:
        value = to_posix(value).strip("/")
        if value:
            normalized.append(value)
    return normalized


def find_aigx_dirs(root, ignores=()):
    found = []
    for directory, dirnames, _filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in SKIP_DIRS]
        if os.path.basename(directory) != ".aigx":
            continue
        relative = to_posix(os.path.relpath(directory, root))
        if any(relative == ignored or relative.startswith(ignored + "/") for ignored in ignores):
            continue
        found.append(directory)
    return sorted(found)


def collect_rules(aigx_dir):
    seen, duplicates = set(), []
    for filename in sorted(os.listdir(aigx_dir)):
        if filename.endswith(".aigx") and filename not in NON_CONCERN:
            for rule_id in RULE_RE.findall(semantic_text(os.path.join(aigx_dir, filename))):
                if rule_id in seen:
                    duplicates.append(rule_id)
                else:
                    seen.add(rule_id)
    return seen, duplicates


def parse_entries(files_path):
    if not os.path.exists(files_path):
        return []
    entries = []
    for block in FILE_BLOCK_RE.findall(semantic_text(files_path)):
        path_match = PATH_ATTR_RE.search(block)
        if not path_match:
            continue
        domain_match = DOMAIN_ATTR_RE.search(block)
        check_match = CHECK_RE.search(block)
        checks = []
        if check_match:
            ids = re.findall(r'id="([^"]+)"', check_match.group(1))
            checks = ids if ids else check_match.group(1).split()
        entries.append({
            "path": path_match.group(1).strip(),
            "domain": domain_match.group(1).strip() if domain_match else None,
            "checks": checks,
            "has_forbid": bool(FORBID_RE.search(block)),
            "block": block,
        })
    return entries


def gather(root, ignores=()):
    genomes = []
    all_rules = set()
    for directory in find_aigx_dirs(root, ignores):
        rules, duplicates = collect_rules(directory)
        entries = parse_entries(os.path.join(directory, "files.aigx"))
        scope = to_posix(os.path.relpath(os.path.dirname(directory), root))
        if scope == ".":
            scope = ""
        genome = {
            "dir": directory,
            "scope": scope,
            "rules": rules,
            "dups": duplicates,
            "entries": entries,
        }
        genomes.append(genome)
        all_rules.update(rules)
    return genomes, all_rules


def entry_payload(entry):
    block = entry["block"]
    role = ROLE_TEXT_RE.search(block)
    forbid = FORBID_TEXT_RE.search(block)
    gotcha = GOTCHA_TEXT_RE.search(block)
    return {
        "path": entry["path"],
        "domain": entry.get("domain"),
        "role": text_content(role.group(1)) if role else None,
        "forbid": {"priority": priority(forbid.group(1)), "text": text_content(forbid.group(2))} if forbid else None,
        "gotcha": {"priority": priority(gotcha.group(1)), "text": text_content(gotcha.group(2))} if gotcha else None,
        "checks": entry["checks"],
        "block": block,
    }


def in_scope(target, scope):
    return not scope or target.startswith(scope + "/")


def root_genome(genomes):
    return next((genome for genome in genomes if not genome["scope"]), None)


def entry_for(genome, target):
    if not genome:
        return None
    for entry in genome["entries"]:
        normalized, error = normalize_resolver_path(entry["path"])
        if not error and normalized == target:
            return entry
    return None


def resolve_entry(genomes, target):
    applicable = sorted((g for g in genomes if in_scope(target, g["scope"])), key=lambda g: len(g["scope"]), reverse=True)
    nearest = applicable[0] if applicable else None
    found = entry_for(nearest, target)
    if found:
        return found
    root = root_genome(genomes)
    return entry_for(root, target) if root is not nearest else None


def cmd_validate(root, fmt="text", ignores=()):
    genomes, all_rules = gather(root, ignores)
    if not genomes:
        print(f"aigx-lint: no .aigx/ genome found under {root}", file=sys.stderr)
        return 2

    errors, warnings, seen_paths = [], [], {}
    entries_count = forbid_count = 0
    root_rules = root_genome(genomes)
    root_rules = root_rules["rules"] if root_rules else set()

    for genome in genomes:
        relative = to_posix(os.path.relpath(genome["dir"], root))
        for rule_id in genome["dups"]:
            errors.append(f'[{relative}] duplicate <rule id="{rule_id}"> (rule ids MUST be unique)')
        if not genome["rules"]:
            errors.append(f"[{relative}] no <rule id> found in any concern file (need >=1)")
        if not os.path.exists(os.path.join(genome["dir"], "protocol.aigx")):
            errors.append(f"[{relative}] missing required protocol.aigx")
        if not os.path.exists(os.path.join(genome["dir"], "files.aigx")):
            errors.append(f"[{relative}] missing required files.aigx")
        elif not genome["entries"]:
            errors.append(f"[{relative}] files.aigx has no <file> entries (need >=1)")

        applicable_rules = set(genome["rules"])
        applicable_rules.update(root_rules)
        for entry in genome["entries"]:
            entries_count += 1
            forbid_count += int(entry["has_forbid"])
            target, path_error = safe_path(root, entry["path"])
            if path_error:
                errors.append(f'[{relative}] <file path="{entry["path"]}"> {path_error}')
                continue
            if not in_scope(target, genome["scope"]):
                errors.append(f"[{relative}] file entry is outside this genome subtree: {entry['path']}")
                continue
            if not os.path.exists(os.path.join(root, *target.split("/"))):
                errors.append(f"[{relative}] file entry path does not exist: {entry['path']}")
            for check_id in entry["checks"]:
                if check_id not in applicable_rules:
                    errors.append(f"[{relative}] <check> id '{check_id}' (in {entry['path']}) does not resolve in this genome or root genome")
            if target in seen_paths:
                warnings.append(f"duplicate <file> entry for {target} (in {relative} and {seen_paths[target]})")
            else:
                seen_paths[target] = relative

    forbid_percent = round(100 * forbid_count / entries_count) if entries_count else 0
    if forbid_percent > 40:
        warnings.append(f"<forbid> density is {forbid_percent}% of entries — scarcity preserves salience")
    status = "FAIL" if errors else "ok"
    if fmt == "json":
        print(json.dumps({"ok": not errors, "status": status, "genomes": len(genomes), "rules": len(all_rules), "file_entries": entries_count, "errors": errors, "warnings": warnings}, indent=2, sort_keys=True))
    else:
        for warning in warnings:
            print(f"  warning: {warning}")
        for error in errors:
            print(f"  error:   {error}")
        print(f"\naigx-lint: {len(genomes)} genome(s), {len(all_rules)} rules, {entries_count} file entries -> {status} ({len(errors)} error(s), {len(warnings)} warning(s))")
    return 1 if errors else 0


def cmd_resolve(root, requested, fmt="text", ignores=()):
    target, path_error = safe_path(root, requested)
    if path_error:
        payload = {"found": False, "path": requested, "exists": False, "message": f"invalid resolver path: {path_error}"}
        if fmt == "json":
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print(f"aigx-lint: {payload['message']}", file=sys.stderr)
        return 2

    genomes, _rules = gather(root, ignores)
    entry = resolve_entry(genomes, target)
    if entry:
        if fmt == "json":
            payload = entry_payload(entry)
            payload["found"] = True
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print(entry["block"])
        return 0

    exists = os.path.exists(os.path.join(root, *target.split("/")))
    payload = {"found": False, "path": target, "exists": exists, "message": f"no <file> entry for '{target}'"}
    if fmt == "json":
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(f"aigx-lint: {payload['message']}", file=sys.stdout if exists else sys.stderr)
    return 0 if exists else 2


def cmd_stats(root, fmt="text", ignores=()):
    genomes, all_rules = gather(root, ignores)
    if not genomes:
        print(f"aigx-lint: no .aigx/ genome found under {root}", file=sys.stderr)
        return 2
    entries_count = sum(len(genome["entries"]) for genome in genomes)
    forbid_count = sum(1 for genome in genomes for entry in genome["entries"] if entry["has_forbid"])
    forbid_percent = 100 * forbid_count // entries_count if entries_count else 0
    if fmt == "json":
        print(json.dumps({"genomes": [{"path": to_posix(os.path.relpath(g["dir"], root)), "rules": len(g["rules"]), "file_entries": len(g["entries"])} for g in genomes], "total_rules": len(all_rules), "file_entries": entries_count, "forbids": forbid_count, "forbid_percent": forbid_percent}, indent=2, sort_keys=True))
    else:
        print(f"genomes:      {len(genomes)}")
        for genome in genomes:
            print(f"  - {to_posix(os.path.relpath(genome['dir'], root))}: {len(genome['rules'])} rules, {len(genome['entries'])} entries")
        print(f"total rules:  {len(all_rules)}")
        print(f"file entries: {entries_count}")
        print(f"forbids:      {forbid_count}  ({forbid_percent}% of entries - keep this small)")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("lint", "validate"):
        argv = argv[1:]
    elif len(argv) >= 2 and argv[0] == "resolve":
        argv = ["--resolve", argv[1]] + argv[2:]
    elif argv and argv[0] == "stats":
        argv = ["--stats"] + argv[1:]

    parser = argparse.ArgumentParser(prog="aigx-lint", description="Validate and resolve AIGX genomes.")
    parser.add_argument("--root", default=".", help="repository root (default: current directory)")
    parser.add_argument("--exclude", action="append", default=[], metavar="DIR")
    parser.add_argument("--resolve", metavar="PATH")
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--version", action="version", version=f"aigx-lint {__version__}")
    args = parser.parse_args(argv)
    root = os.path.realpath(os.path.abspath(args.root))
    if not os.path.isdir(root):
        print(f"aigx-lint: not a directory: {root}", file=sys.stderr)
        return 2
    ignores = load_ignores(root, args.exclude)
    if args.resolve is not None:
        return cmd_resolve(root, args.resolve, args.format, ignores)
    if args.stats:
        return cmd_stats(root, args.format, ignores)
    return cmd_validate(root, args.format, ignores)


if __name__ == "__main__":n    sys.exit(main())
