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
    if not isinstance(path, str) or not path or "\x00" in path:
        raise ValueError("path must be a non-empty repository-relative path")
    q = to_posix(path)
    if not q or q.startswith("/") or re.match(r"^[A-Za-z]:", q):
        raise ValueError("absolute, drive-qualified, or UNC paths are not allowed")
    parts = q.split("/")
    if any(part == ".." for part in parts):
        raise ValueError("parent traversal is not allowed")
    parts = [part for part in parts if part not in ("", ".")]
    if not parts:
        raise ValueError("empty or dot-only paths are not allowed")
    return "/".join(parts)


def escapes_root(p):
    try:
        normalize_relative_path(p)
    except (TypeError, ValueError):
        return True
    return False


def physical_inside(root, relative_path):
    try:
        real_root = os.path.realpath(root)
        candidate = os.path.join(real_root, *relative_path.split("/"))
        real_candidate = os.path.realpath(candidate)
        return os.path.normcase(os.path.commonpath([real_root, real_candidate])) == os.path.normcase(real_root)
    except (OSError, ValueError):
        return False


def load_ignores(root, cli_excludes):
    ignores = list(cli_excludes or [])
    path = os.path.join(root, ".aigxignore")
    if os.path.exists(path):
        for line in read(path).splitlines():
            value = line.split("#", 1)[0].strip().rstrip("/")
            if value:
                ignores.append(value)
    return [to_posix(value) for value in ignores]


def find_aigx_dirs(root, ignores=()):
    result = []
    for directory, subdirs, _files in os.walk(root):
        subdirs[:] = [name for name in subdirs if name not in SKIP_DIRS]
        if os.path.basename(directory) != ".aigx":
            continue
        relative = to_posix(os.path.relpath(directory, root))
        if any(relative == item or relative.startswith(item + "/") for item in ignores):
            subdirs[:] = []
            continue
        result.append(directory)
    return sorted(result)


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
    for filename in sorted(os.listdir(aigx_dir)):
        if filename.endswith(".aigx") and filename not in NON_CONCERN:
            for rule_id in RULE_RE.findall(semantic_text(os.path.join(aigx_dir, filename))):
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
        path_match = PATH_ATTR_RE.search(block)
        if not path_match:
            continue
        domain_match = DOMAIN_ATTR_RE.search(block)
        check_match = CHECK_RE.search(block)
        checks = []
        if check_match:
            checks = re.findall(r'id="([^"]+)"', check_match.group(1))
            if not checks:
                checks = check_match.group(1).split()
        entries.append({
            "path": path_match.group(1).strip(),
            "domain": domain_match.group(1).strip() if domain_match else None,
            "checks": checks,
            "has_forbid": bool(FORBID_RE.search(block)),
            "block": block,
        })
    return entries


def gather(root, ignores=()):
    genomes, all_rules = [], set()
    for directory in find_aigx_dirs(root, ignores):
        rules, duplicates = collect_rules(directory)
        all_rules.update(rules)
        genomes.append({
            "dir": directory,
            "rules": rules,
            "dups": duplicates,
            "entries": parse_entries(os.path.join(directory, "files.aigx")),
        })
    return genomes, all_rules


def genome_boundary(g, root):
    return to_posix(os.path.relpath(os.path.dirname(g["dir"]), root))


def is_under(relative_path, boundary):
    return boundary in ("", ".") or relative_path == boundary or relative_path.startswith(boundary + "/")


def root_genome(genomes, root):
    for genome in genomes:
        if os.path.abspath(os.path.dirname(genome["dir"])) == os.path.abspath(root):
            return genome
    return None


def applicable_rules(genome, genomes, root):
    root_rules = root_genome(genomes, root)
    rules = set(genome["rules"])
    if root_rules is not None:
        rules.update(root_rules["rules"])
    return rules


def cmd_validate(root, fmt="text", ignores=()):
    genomes, all_rules = gather(root, ignores)
    if not genomes:
        print(f"aigx-lint: no .aigx/ genome found under {root}", file=sys.stderr)
        return 2
    errors, warnings = [], []
    seen_paths = {}
    entries_count = forbids_count = 0
    for genome in genomes:
        relative_genome = to_posix(os.path.relpath(genome["dir"], root))
        for rule_id in genome["dups"]:
            errors.append(f'[{relative_genome}] duplicate <rule id="{rule_id}"> (rule ids MUST be unique)')
        if not genome["rules"]:
            errors.append(f"[{relative_genome}] no <rule id> found in any concern file (need ≥1)")
        if not os.path.exists(os.path.join(genome["dir"], "protocol.aigx")):
            errors.append(f"[{relative_genome}] missing required protocol.aigx")
        if not os.path.exists(os.path.join(genome["dir"], "files.aigx")):
            errors.append(f"[{relative_genome}] missing required files.aigx")
        elif not genome["entries"]:
            errors.append(f"[{relative_genome}] files.aigx has no <file> entries (need ≥1)")

        rules = applicable_rules(genome, genomes, root)
        boundary = genome_boundary(genome, root)
        for entry in genome["entries"]:
            entries_count += 1
            if entry["has_forbid"]:
                forbids_count += 1
            try:
                normalized = normalize_relative_path(entry["path"])
            except ValueError as exc:
                errors.append(f'[{relative_genome}] <file path="{entry["path"]}"> is invalid: {exc}')
                continue
            if not physical_inside(root, normalized):
                errors.append(f'[{relative_genome}] <file path="{entry["path"]}"> escapes the repository through a symlink or junction')
                continue
            if not is_under(normalized, boundary):
                errors.append(f'[{relative_genome}] file entry is outside its indexed subtree: {entry["path"]}')
                continue
            if not os.path.exists(os.path.join(root, *normalized.split("/"))):
                errors.append(f"[{relative_genome}] file entry path does not exist: {entry['path']}")
            for check_id in entry["checks"]:
                if check_id not in rules:
                    errors.append(f"[{relative_genome}] <check> id '{check_id}' (in {entry['path']}) does not resolve")
            if normalized in seen_paths:
                warnings.append(f"duplicate <file> entry for {normalized} (in {relative_genome} and {seen_paths[normalized]})")
            else:
                seen_paths[normalized] = relative_genome

    forbid_percent = round(100 * forbids_count / entries_count) if entries_count else 0
    if forbid_percent > 40:
        warnings.append(f"<forbid> density is {forbid_percent}% of entries — scarcity preserves salience")
    status = "FAIL" if errors else "ok"
    if fmt == "json":
        print(json.dumps({
            "ok": not errors,
            "status": status,
            "genomes": len(genomes),
            "rules": len(all_rules),
            "file_entries": entries_count,
            "errors": errors,
            "warnings": warnings,
        }, indent=2, sort_keys=True))
    else:
        for warning in warnings:
            print(f"  warning: {warning}")
        for error in errors:
            print(f"  error:   {error}")
        print(f"\naigx-lint: {len(genomes)} genome(s), {len(all_rules)} rules, {entries_count} file entries -> {status} ({len(errors)} error(s), {len(warnings)} warning(s))")
    return 1 if errors else 0


def find_entry(genome, normalized):
    for entry in genome["entries"]:
        try:
            if normalize_relative_path(entry["path"]) == normalized:
                return entry
        except ValueError:
            continue
    return None


def nearest_genome(genomes, root, normalized):
    candidates = [g for g in genomes if is_under(normalized, genome_boundary(g, root))]
    return max(candidates, key=lambda g: len(genome_boundary(g, root).split("/")) if genome_boundary(g, root) not in ("", ".") else 0) if candidates else None


def cmd_resolve(root, target, fmt="text", ignores=()):
    original_target = target
    try:
        normalized = normalize_relative_path(target)
    except ValueError as exc:
        payload = {"found": False, "path": original_target, "exists": False, "message": f"invalid resolver path: {exc}"}
        if fmt == "json":
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print(f"aigx-lint: {payload['message']}", file=sys.stderr)
        return 2
    if not physical_inside(root, normalized):
        payload = {"found": False, "path": normalized, "exists": False, "message": f"path '{normalized}' escapes the repository through a symlink or junction"}
        if fmt == "json":
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print(f"aigx-lint: {payload['message']}", file=sys.stderr)
        return 2

    genomes, _all_rules = gather(root, ignores)
    selected = nearest_genome(genomes, root, normalized)
    entry = find_entry(selected, normalized) if selected else None
    if entry is None:
        root_boundary = root_genome(genomes, root)
        if root_boundary is not None and root_boundary is not selected:
            entry = find_entry(root_boundary, normalized)
    if entry is not None:
        if fmt == "json":
            payload = entry_payload(entry)
            payload["found"] = True
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print(entry["block"])
        return 0

    exists = os.path.exists(os.path.join(root, *normalized.split("/")))
    payload = {"found": False, "path": normalized, "exists": exists, "message": f"no <file> entry for '{normalized}'"}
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
    entries_count = sum(len(g["entries"]) for g in genomes)
    forbids_count = sum(1 for g in genomes for e in g["entries"] if e["has_forbid"])
    forbid_percent = 100 * forbids_count // entries_count if entries_count else 0
    if fmt == "json":
        print(json.dumps({
            "genomes": [{"path": to_posix(os.path.relpath(g["dir"], root)), "rules": len(g["rules"]), "file_entries": len(g["entries"])} for g in genomes],
            "total_rules": len(all_rules),
            "file_entries": entries_count,
            "forbids": forbids_count,
            "forbid_percent": forbid_percent,
        }, indent=2, sort_keys=True))
    else:
        print(f"genomes:      {len(genomes)}")
        for genome in genomes:
            print(f"  - {to_posix(os.path.relpath(genome['dir'], root))}: {len(genome['rules'])} rules, {len(genome['entries'])} entries")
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
    parser.add_argument("--exclude", action="append", default=[], metavar="DIR", help="repo-relative dir to skip (repeatable); also reads .aigxignore")
    parser.add_argument("--resolve", metavar="PATH", help="print only the <file> entry for PATH")
    parser.add_argument("--stats", action="store_true", help="print a summary of the genome(s)")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="output format (default: text)")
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
