#!/usr/bin/env python3
"""Validate and resolve hierarchical AIGX genomes (stdlib only)."""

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


def normalize_repo_path(value):
    """Validate and canonicalize an untrusted repository-relative path."""
    if not isinstance(value, str) or not value:
        raise ValueError("path must be a non-empty repository-relative path")
    raw = to_posix(value)
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ValueError("path must be repository-relative")
    parts = raw.split("/")
    if any(part == ".." for part in parts):
        raise ValueError("path must not contain traversal")
    normalized = [part for part in parts if part not in ("", ".")]
    if not normalized:
        raise ValueError("path must not be empty or dot-only")
    return "/".join(normalized)


def escapes_root(path):
    try:
        normalize_repo_path(path)
        return False
    except ValueError:
        return True


def real_within(root, candidate):
    root_real = os.path.realpath(root)
    candidate_real = os.path.realpath(candidate)
    try:
        return os.path.commonpath((root_real, candidate_real)) == root_real
    except ValueError:
        return False


def safe_repo_path(root, value):
    """Return (canonical relative path, native path), rejecting symlink/junction escapes."""
    relative = normalize_repo_path(value)
    candidate = os.path.join(root, *relative.split("/"))
    if not real_within(root, candidate):
        raise ValueError("path escapes the repository root through a symlink or junction")
    return relative, candidate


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


def load_ignores(root, cli_excludes):
    ignores = []
    for item in cli_excludes or []:
        try:
            ignores.append(normalize_repo_path(item))
        except ValueError:
            ignores.append(to_posix(item).strip("/"))
    ignore_file = os.path.join(root, ".aigxignore")
    if os.path.exists(ignore_file):
        for line in read(ignore_file).splitlines():
            item = line.split("#", 1)[0].strip().rstrip("/")
            if item:
                try:
                    ignores.append(normalize_repo_path(item))
                except ValueError:
                    ignores.append(to_posix(item).strip("/"))
    return [item for item in ignores if item]


def find_aigx_dirs(root, ignores=()):
    found = []
    for directory, names, _files in os.walk(root, followlinks=False):
        names[:] = [name for name in names if name not in SKIP_DIRS]
        if not real_within(root, directory):
            names[:] = []
            continue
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
        if not filename.endswith(".aigx") or filename in NON_CONCERN:
            continue
        path = os.path.join(aigx_dir, filename)
        if not os.path.isfile(path) or not real_within(os.path.dirname(aigx_dir), path):
            continue
        for rule_id in RULE_RE.findall(semantic_text(path)):
            if rule_id in seen:
                duplicates.append(rule_id)
            else:
                seen.add(rule_id)
    return seen, duplicates


def parse_entries(files_aigx_path):
    if not os.path.exists(files_aigx_path):
        return []
    entries = []
    for block in FILE_BLOCK_RE.findall(semantic_text(files_aigx_path)):
        match = PATH_ATTR_RE.search(block)
        if not match:
            continue
        domain_match = DOMAIN_ATTR_RE.search(block)
        check_match = CHECK_RE.search(block)
        checks = []
        if check_match:
            nested_ids = re.findall(r'id="([^"]+)"', check_match.group(1))
            checks = nested_ids if nested_ids else check_match.group(1).split()
        entries.append({
            "path": match.group(1).strip(),
            "domain": domain_match.group(1).strip() if domain_match else None,
            "checks": checks,
            "has_forbid": bool(FORBID_RE.search(block)),
            "block": block,
        })
    return entries


def genome_scope(root, aigx_dir):
    parent = os.path.dirname(aigx_dir)
    relative = to_posix(os.path.relpath(parent, root))
    return "" if relative == "." else relative


def gather(root, ignores=()):
    genomes = []
    for directory in find_aigx_dirs(root, ignores):
        rules, duplicates = collect_rules(directory)
        genomes.append({
            "dir": directory,
            "scope": genome_scope(root, directory),
            "rules": rules,
            "dups": duplicates,
            "entries": parse_entries(os.path.join(directory, "files.aigx")),
        })
    return genomes, set().union(*(genome["rules"] for genome in genomes)) if genomes else set()


def in_scope(path, scope):
    return not scope or path == scope or path.startswith(scope + "/")


def nearest_genome(genomes, path):
    candidates = [genome for genome in genomes if in_scope(path, genome["scope"])]
    if not candidates:
        return None
    return max(candidates, key=lambda genome: len(genome["scope"].split("/")) if genome["scope"] else 0)


def root_genome(genomes):
    return next((genome for genome in genomes if not genome["scope"]), None)


def applicable_rules(genomes, path):
    nearest = nearest_genome(genomes, path)
    root = root_genome(genomes)
    rules = set()
    if nearest is not None:
        rules.update(nearest["rules"])
    if root is not None:
        rules.update(root["rules"])
    return rules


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


def matching_entry(genome, target):
    if genome is None:
        return None
    for entry in genome["entries"]:
        try:
            if normalize_repo_path(entry["path"]) == target:
                return entry
        except ValueError:
            pass
    return None


def resolve_entry(genomes, target):
    nearest = nearest_genome(genomes, target)
    entry = matching_entry(nearest, target)
    if entry is not None:
        return entry
    root = root_genome(genomes)
    if root is not nearest:
        return matching_entry(root, target)
    return None


def cmd_validate(root, fmt="text", ignores=()):
    genomes, all_rules = gather(root, ignores)
    if not genomes:
        print("aigx-lint: no .aigx/ genome found under {}".format(root), file=sys.stderr)
        return 2
    errors, warnings, seen_paths = [], [], {}
    entries_count = forbids_count = 0
    for genome in genomes:
        relative = to_posix(os.path.relpath(genome["dir"], root))
        for rule_id in genome["dups"]:
            errors.append('[{}] duplicate <rule id="{}"> (rule ids MUST be unique)'.format(relative, rule_id))
        if not genome["rules"]:
            errors.append("[{}] no <rule id> found in any concern file (need >=1)".format(relative))
        if not os.path.exists(os.path.join(genome["dir"], "protocol.aigx")):
            errors.append("[{}] missing required protocol.aigx".format(relative))
        if not os.path.exists(os.path.join(genome["dir"], "files.aigx")):
            errors.append("[{}] missing required files.aigx".format(relative))
        elif not genome["entries"]:
            errors.append("[{}] files.aigx has no <file> entries (need >=1)".format(relative))
        for entry in genome["entries"]:
            entries_count += 1
            forbids_count += int(entry["has_forbid"])
            try:
                target, candidate = safe_repo_path(root, entry["path"])
            except ValueError as exc:
                errors.append('[{}] <file path="{}"> {}'.format(relative, entry["path"], exc))
                continue
            if not in_scope(target, genome["scope"]):
                errors.append("[{}] file entry is outside this genome subtree: {}".format(relative, entry["path"]))
            if not os.path.exists(candidate):
                errors.append("[{}] file entry path does not exist: {}".format(relative, entry["path"]))
            allowed = applicable_rules(genomes, target)
            for check_id in entry["checks"]:
                if check_id not in allowed:
                    errors.append("[{}] <check> id '{}' (in {}) does not resolve in its boundary genome".format(relative, check_id, entry["path"]))
            if target in seen_paths:
                warnings.append("duplicate <file> entry for {} (in {} and {})".format(entry["path"], relative, seen_paths[target]))
            else:
                seen_paths[target] = relative
    forbid_percent = round(100 * forbids_count / entries_count) if entries_count else 0
    if forbid_percent > 40:
        warnings.append("<forbid> density is {}% of entries — scarcity preserves salience".format(forbid_percent))
    status = "FAIL" if errors else "ok"
    if fmt == "json":
        print(json.dumps({"ok": not errors, "status": status, "genomes": len(genomes), "rules": len(all_rules), "file_entries": entries_count, "errors": errors, "warnings": warnings}, indent=2, sort_keys=True))
    else:
        for warning in warnings:
            print("  warning: {}".format(warning))
        for error in errors:
            print("  error:   {}".format(error))
        print("\naigx-lint: {} genome(s), {} rules, {} file entries -> {} ({} error(s), {} warning(s))".format(len(genomes), len(all_rules), entries_count, status, len(errors), len(warnings)))
    return 1 if errors else 0


def cmd_resolve(root, target, fmt="text", ignores=()):
    try:
        normalized, candidate = safe_repo_path(root, target)
    except ValueError as exc:
        if fmt == "json":
            print(json.dumps({"found": False, "path": target, "exists": False, "message": str(exc)}, indent=2, sort_keys=True))
        else:
            print("aigx-lint: {}".format(exc), file=sys.stderr)
        return 2
    genomes, _ = gather(root, ignores)
    entry = resolve_entry(genomes, normalized)
    if entry is not None:
        if fmt == "json":
            payload = entry_payload(entry)
            payload["found"] = True
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print(entry["block"])
        return 0
    exists = os.path.exists(candidate)
    if fmt == "json":
        print(json.dumps({"found": False, "path": normalized, "exists": exists, "message": "no <file> entry for '{}'".format(normalized)}, indent=2, sort_keys=True))
    else:
        print("aigx-lint: no <file> entry for '{}'".format(normalized), file=sys.stdout if exists else sys.stderr)
    return 0 if exists else 2


def cmd_stats(root, fmt="text", ignores=()):
    genomes, all_rules = gather(root, ignores)
    if not genomes:
        print("aigx-lint: no .aigx/ genome found under {}".format(root), file=sys.stderr)
        return 2
    entries_count = sum(len(genome["entries"]) for genome in genomes)
    forbids_count = sum(1 for genome in genomes for entry in genome["entries"] if entry["has_forbid"])
    percent = 100 * forbids_count // entries_count if entries_count else 0
    if fmt == "json":
        print(json.dumps({"genomes": [{"path": to_posix(os.path.relpath(genome["dir"], root)), "rules": len(genome["rules"]), "file_entries": len(genome["entries"])} for genome in genomes], "total_rules": len(all_rules), "file_entries": entries_count, "forbids": forbids_count, "forbid_percent": percent}, indent=2, sort_keys=True))
    else:
        print("genomes:      {}".format(len(genomes)))
        for genome in genomes:
            print("  - {}: {} rules, {} entries".format(to_posix(os.path.relpath(genome["dir"], root)), len(genome["rules"]), len(genome["entries"])))
        print("total rules:  {}".format(len(all_rules)))
        print("file entries: {}".format(entries_count))
        print("forbids:      {}  ({}% of entries - keep this small)".format(forbids_count, percent))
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
    parser.add_argument("--root", default=".")
    parser.add_argument("--exclude", action="append", default=[], metavar="DIR")
    parser.add_argument("--resolve", metavar="PATH")
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--version", action="version", version="aigx-lint {}".format(__version__))
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print("aigx-lint: not a directory: {}".format(root), file=sys.stderr)
        return 2
    ignores = load_ignores(root, args.exclude)
    if args.resolve is not None:
        return cmd_resolve(root, args.resolve, args.format, ignores)
    if args.stats:
        return cmd_stats(root, args.format, ignores)
    return cmd_validate(root, args.format, ignores)


if __name__ == "__main__":
    sys.exit(main())
