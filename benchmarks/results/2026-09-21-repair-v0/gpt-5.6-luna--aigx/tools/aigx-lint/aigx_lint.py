#!/usr/bin/env python3
"""aigx-lint - validate and resolve AIGX genomes using only the Python stdlib."""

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


def to_posix(p):
    return p.replace("\\", "/")


def normalize_relative_path(path):
    """Validate before normalizing a repository-relative path."""
    if not isinstance(path, str) or not path or "\x00" in path:
        return None
    value = to_posix(path)
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        return None
    parts = value.split("/")
    if any(part == ".." for part in parts):
        return None
    if all(part in ("", ".") for part in parts):
        return None
    clean = [part for part in parts if part not in ("", ".")]
    return "/".join(clean) if clean else None


def escapes_root(p):
    return normalize_relative_path(p) is None


def _within_root(root, rel_path):
    root_real = os.path.realpath(root)
    candidate = os.path.realpath(os.path.join(root, *rel_path.split("/")))
    try:
        return os.path.commonpath((root_real, candidate)) == root_real
    except ValueError:
        return False


def load_ignores(root, cli_excludes):
    ignores = list(cli_excludes or [])
    ignore_file = os.path.join(root, ".aigxignore")
    if os.path.exists(ignore_file):
        for line in read(ignore_file).splitlines():
            value = line.split("#", 1)[0].strip().rstrip("/")
            if value:
                ignores.append(value)
    return [to_posix(value) for value in ignores]


def find_aigx_dirs(root, ignores=()):
    found = []
    for directory, names, _files in os.walk(root):
        names[:] = [name for name in names if name not in SKIP_DIRS]
        relative = to_posix(os.path.relpath(directory, root))
        if os.path.basename(directory) == ".aigx":
            if not any(relative == ignore or relative.startswith(ignore + "/") for ignore in ignores):
                found.append(directory)
    return sorted(found)


def read(path):
    with open(path, encoding="utf-8") as stream:
        return stream.read()


def semantic_text(path):
    return COMMENT_RE.sub("", read(path))


def text_content(value):
    return re.sub(r"\s+", " ", value).strip()


def priority(attrs):
    match = PRI_ATTR_RE.search(attrs or "")
    return match.group(1) if match else None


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


def collect_rules(aigx_dir):
    seen, duplicates = set(), []
    try:
        names = sorted(os.listdir(aigx_dir))
    except OSError:
        names = []
    for name in names:
        if name.endswith(".aigx") and name not in NON_CONCERN:
            for rule_id in RULE_RE.findall(semantic_text(os.path.join(aigx_dir, name))):
                if rule_id in seen:
                    duplicates.append(rule_id)
                else:
                    seen.add(rule_id)
    return seen, duplicates


def parse_entries(files_aigx_path):
    if not os.path.exists(files_aigx_path):
        return []
    text = semantic_text(files_aigx_path)
    entries = []
    for block in FILE_BLOCK_RE.findall(text):
        path_match = PATH_ATTR_RE.search(block)
        if not path_match:
            continue
        domain_match = DOMAIN_ATTR_RE.search(block)
        checks = []
        check_match = CHECK_RE.search(block)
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
        all_rules |= rules
        genomes.append({
            "dir": directory,
            "parent": os.path.dirname(directory),
            "rules": rules,
            "dups": duplicates,
            "entries": parse_entries(os.path.join(directory, "files.aigx")),
        })
    return genomes, all_rules


def _relative_dir(root, directory):
    value = to_posix(os.path.relpath(directory, root))
    return "" if value == "." else value


def _is_under(path, directory):
    if not directory:
        return True
    return path == directory or path.startswith(directory + "/")


def nearest_genome(root, target, genomes):
    target_dir = to_posix(os.path.dirname(target))
    candidates = []
    for genome in genomes:
        boundary = _relative_dir(root, genome["parent"])
        if _is_under(target_dir, boundary):
            depth = len(boundary.split("/")) if boundary else 0
            candidates.append((depth, genome))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def applicable_rules(root, target, genomes):
    root_genome = next((g for g in genomes if _relative_dir(root, g["parent"]) == ""), None)
    nearest = nearest_genome(root, target, genomes)
    result = set(root_genome["rules"] if root_genome else ())
    if nearest is not None:
        result.update(nearest["rules"])
    return result


def cmd_validate(root, fmt="text", ignores=()):
    genomes, all_rules = gather(root, ignores)
    if not genomes:
        print(f"aigx-lint: no .aigx/ genome found under {root}", file=sys.stderr)
        return 2
    errors, warnings = [], []
    seen_paths = {}
    entries_count = forbids_count = 0
    for genome in genomes:
        relative = to_posix(os.path.relpath(genome["dir"], root))
        for rule_id in genome["dups"]:
            errors.append(f'[{relative}] duplicate <rule id="{rule_id}"> (rule ids MUST be unique)')
        if not genome["rules"]:
            errors.append(f"[{relative}] no <rule id> found in any concern file (need ≥1)")
        if not os.path.exists(os.path.join(genome["dir"], "protocol.aigx")):
            errors.append(f"[{relative}] missing required protocol.aigx")
        if not os.path.exists(os.path.join(genome["dir"], "files.aigx")):
            errors.append(f"[{relative}] missing required files.aigx")
        elif not genome["entries"]:
            errors.append(f"[{relative}] files.aigx has no <file> entries (need ≥1)")
        for entry in genome["entries"]:
            entries_count += 1
            if entry["has_forbid"]:
                forbids_count += 1
            normalized = normalize_relative_path(entry["path"])
            if normalized is None:
                errors.append(f'[{relative}] <file path="{entry["path"]}"> is not a safe repository-relative path')
                continue
            if not _within_root(root, normalized):
                errors.append(f'[{relative}] <file path="{entry["path"]}"> escapes the repository root')
                continue
            if not os.path.exists(os.path.join(root, *normalized.split("/"))):
                errors.append(f"[{relative}] file entry path does not exist: {entry['path']}")
            for check_id in entry["checks"]:
                if check_id not in applicable_rules(root, normalized, genomes):
                    errors.append(f"[{relative}] <check> id '{check_id}' (in {entry['path']}) does not resolve")
            if normalized in seen_paths:
                warnings.append(f"duplicate <file> entry for {entry['path']} (in {relative} and {seen_paths[normalized]})")
            else:
                seen_paths[normalized] = relative
    forbid_percent = round(100 * forbids_count / entries_count) if entries_count else 0
    if forbid_percent > 40:
        warnings.append(f"<forbid> density is {forbid_percent}% of entries — scarcity preserves salience")
    status = "FAIL" if errors else "ok"
    if fmt == "json":
        print(json.dumps({"ok": not errors, "status": status, "genomes": len(genomes), "rules": len(all_rules),
                          "file_entries": entries_count, "errors": errors, "warnings": warnings}, indent=2, sort_keys=True))
    else:
        for warning in warnings:
            print(f"  warning: {warning}")
        for error in errors:
            print(f"  error:   {error}")
        print(f"\naigx-lint: {len(genomes)} genome(s), {len(all_rules)} rules, {entries_count} file entries -> "
              f"{status} ({len(errors)} error(s), {len(warnings)} warning(s))")
    return 1 if errors else 0


def cmd_resolve(root, target, fmt="text", ignores=()):
    normalized = normalize_relative_path(target)
    if normalized is None or not _within_root(root, normalized):
        if fmt == "json":
            print(json.dumps({"found": False, "path": target, "exists": False,
                              "message": "path is not a safe repository-relative path"}, indent=2, sort_keys=True))
        else:
            print(f"aigx-lint: invalid repository-relative path: {target}", file=sys.stderr)
        return 2
    genomes, _ = gather(root, ignores)
    nearest = nearest_genome(root, normalized, genomes)
    root_genome = next((g for g in genomes if _relative_dir(root, g["parent"]) == ""), None)
    candidates = []
    if nearest is not None:
        candidates.append(nearest)
    if root_genome is not None and root_genome is not nearest:
        candidates.append(root_genome)
    for genome in candidates:
        for entry in genome["entries"]:
            if normalize_relative_path(entry["path"]) == normalized:
                if fmt == "json":
                    payload = entry_payload(entry)
                    payload["found"] = True
                    print(json.dumps(payload, indent=2, sort_keys=True))
                else:
                    print(entry["block"])
                return 0
    exists = os.path.exists(os.path.join(root, *normalized.split("/")))
    payload = {"found": False, "path": normalized, "exists": exists,
               "message": f"no <file> entry for '{normalized}'"}
    if fmt == "json":
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        stream = sys.stdout if exists else sys.stderr
        print(f"aigx-lint: no <file> entry for '{normalized}'", file=stream)
    return 0 if exists else 2


def cmd_stats(root, fmt="text", ignores=()):
    genomes, all_rules = gather(root, ignores)
    if not genomes:
        print(f"aigx-lint: no .aigx/ genome found under {root}", file=sys.stderr)
        return 2
    entries_count = sum(len(genome["entries"]) for genome in genomes)
    forbids_count = sum(1 for genome in genomes for entry in genome["entries"] if entry["has_forbid"])
    forbid_percent = (100 * forbids_count // entries_count) if entries_count else 0
    if fmt == "json":
        print(json.dumps({"genomes": [{"path": to_posix(os.path.relpath(g["dir"], root)), "rules": len(g["rules"]),
                                        "file_entries": len(g["entries"])} for g in genomes],
                          "total_rules": len(all_rules), "file_entries": entries_count,
                          "forbids": forbids_count, "forbid_percent": forbid_percent}, indent=2, sort_keys=True))
    else:
        print(f"genomes:      {len(genomes)}")
        for genome in genomes:
            print(f"  - {to_posix(os.path.relpath(genome['dir'], root))}: {len(genome['rules'])} rules, "
                  f"{len(genome['entries'])} entries")
        print(f"total rules:  {len(all_rules)}")
        print(f"file entries: {entries_count}")
        print(f"forbids:      {forbids_count}  ({forbid_percent}% of entries - keep this small)")
    return 0


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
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
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print(f"aigx-lint: not a directory: {root}", file=sys.stderr)
        return 2
    ignores = load_ignores(root, args.exclude)
    if args.resolve is not None:
        return cmd_resolve(root, args.resolve, args.format, ignores)
    if args.stats:
        return cmd_stats(root, args.format, ignores)
    return cmd_validate(root, args.format, ignores)


if __name__ == "__main__":
    sys.exit(main())
