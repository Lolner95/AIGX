#!/usr/bin/env python3
"""aigx-lint - validate and resolve hierarchical AIGX genomes.

Zero dependencies (Python 3.8+ stdlib). File paths are repository-relative.
Checks use only the file's nearest ancestor genome and the root genome.
Resolution prefers the nearest ancestor genome containing a matching entry.

Usage:
  aigx_lint.py [--root DIR] [--exclude DIR] [--format text|json]
  aigx_lint.py --resolve PATH [--root DIR] [--format text|json]
  aigx_lint.py --stats [--root DIR] [--format text|json]
  aigx_lint.py --version

Exit codes: 0 = ok (including valid unindexed paths), 1 = validation errors,
2 = invalid usage, unsafe path, or operational failure.
"""

__version__ = "1.2.0"
import argparse
import json
import os
import re
import sys

RULE_RE = re.compile(r'<rule\s+id="([^"]+)"')
FILE_BLOCK_RE = re.compile(r"<file\b[^>]*>.*?</file>", re.DOTALL)
PATH_ATTR_RE = re.compile(r'<file\b[^>]*\bpath="([^"]*)"')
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
    """Validate the original spelling before removing harmless dot aliases."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path must be a non-empty repository-relative string")
    if "\x00" in path:
        raise ValueError("path must not contain NUL characters")
    raw = to_posix(path)
    components = raw.split("/")
    if raw.startswith("/"):
        raise ValueError("absolute and UNC paths are not allowed")
    if any(re.match(r"^[A-Za-z]:", part) for part in components):
        raise ValueError("drive paths are not allowed")
    if ".." in components:
        raise ValueError("parent traversal is not allowed")
    parts = [part for part in components if part not in ("", ".")]
    if not parts:
        raise ValueError("path must name a repository-relative file")
    return "/".join(parts)


def escapes_root(p):
    """Whether an entry has an unsafe lexical path (security S2)."""
    try:
        normalize_relative_path(p)
    except ValueError:
        return True
    return False


def physically_inside(root, path):
    """Resolve links, including existing parents of paths not created yet."""
    try:
        real_root = os.path.normcase(os.path.realpath(os.path.abspath(root)))
        real_path = os.path.normcase(os.path.realpath(os.path.abspath(path)))
        return os.path.commonpath([real_root, real_path]) == real_root
    except (OSError, ValueError, RuntimeError):
        return False


def safe_relative_path(root, path):
    relative = normalize_relative_path(path)
    if not physically_inside(root, os.path.join(root, *relative.split("/"))):
        raise ValueError("path escapes the repository root through a symlink or junction")
    return relative


def load_ignores(root, cli_excludes):
    """Repo-relative directory prefixes from flags and .aigxignore."""
    ig = list(cli_excludes or [])
    f = os.path.join(root, ".aigxignore")
    if os.path.exists(f):
        for line in read(f).splitlines():
            s = line.split("#", 1)[0].strip().rstrip("/")
            if s:
                ig.append(s)
    out = []
    for item in ig:
        item = to_posix(item).rstrip("/")
        while item.startswith("./"):
            item = item[2:]
        if item:
            out.append(item)
    return out


def find_aigx_dirs(root, ignores=()):
    out = []

    def excluded(path):
        rel = to_posix(os.path.relpath(path, root))
        return any(ig == "." or rel == ig or rel.startswith(ig + "/") for ig in ignores)

    for dp, dn, _fn in os.walk(root, followlinks=False):
        if excluded(dp) or not physically_inside(root, dp):
            dn[:] = []
            continue
        dn[:] = [
            d for d in dn
            if d not in SKIP_DIRS
            and not excluded(os.path.join(dp, d))
            and physically_inside(root, os.path.join(dp, d))
        ]
        if os.path.basename(dp) == ".aigx":
            out.append(dp)
    return sorted(out)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def semantic_text(path):
    return COMMENT_RE.sub("", read(path))


def text_content(s):
    return re.sub(r"\s+", " ", s).strip()


def priority(attrs):
    m = PRI_ATTR_RE.search(attrs or "")
    return m.group(1) if m else None


def entry_payload(entry):
    block = entry["block"]
    role = ROLE_TEXT_RE.search(block)
    forbid = FORBID_TEXT_RE.search(block)
    gotcha = GOTCHA_TEXT_RE.search(block)
    return {
        "path": entry["path"],
        "domain": entry.get("domain"),
        "role": text_content(role.group(1)) if role else None,
        "forbid": {
            "priority": priority(forbid.group(1)),
            "text": text_content(forbid.group(2)),
        } if forbid else None,
        "gotcha": {
            "priority": priority(gotcha.group(1)),
            "text": text_content(gotcha.group(2)),
        } if gotcha else None,
        "checks": entry["checks"],
        "block": block,
    }


def collect_rules(aigx_dir):
    """Return unique rule ids and duplicates within one genome."""
    seen, dups = set(), []
    for fn in sorted(os.listdir(aigx_dir)):
        if fn.endswith(".aigx") and fn not in NON_CONCERN:
            for rid in RULE_RE.findall(semantic_text(os.path.join(aigx_dir, fn))):
                if rid in seen:
                    dups.append(rid)
                else:
                    seen.add(rid)
    return seen, dups


def parse_entries(files_aigx_path):
    """Return entries with path, domain, checks, has_forbid and block."""
    if not os.path.exists(files_aigx_path):
        return []
    text = semantic_text(files_aigx_path)
    entries = []
    for block in FILE_BLOCK_RE.findall(text):
        m = PATH_ATTR_RE.search(block)
        if not m:
            continue
        dm = DOMAIN_ATTR_RE.search(block)
        checks = []
        for cm in CHECK_RE.finditer(block):
            ids = re.findall(r'id="([^"]+)"', cm.group(1))
            checks.extend(ids if ids else cm.group(1).split())
        entries.append({
            "path": m.group(1).strip(),
            "domain": dm.group(1).strip() if dm else None,
            "checks": checks,
            "has_forbid": bool(FORBID_RE.search(block)),
            "block": block,
        })
    return entries


def gather(root, ignores=()):
    """Return (genomes, all_rule_ids); the union is for statistics only."""
    genomes = []
    all_rules = set()
    for d in find_aigx_dirs(root, ignores):
        rules, dups = collect_rules(d)
        all_rules |= rules
        entries = parse_entries(os.path.join(d, "files.aigx"))
        genomes.append({"dir": d, "rules": rules, "dups": dups, "entries": entries})
    return genomes, all_rules


def genome_scope(root, genome):
    parent = os.path.dirname(os.path.abspath(genome["dir"]))
    scope = to_posix(os.path.relpath(parent, os.path.abspath(root)))
    return "" if scope == "." else scope


def ancestor_genomes(root, target, genomes):
    """Return lexical ancestor genomes, deepest first, then the root."""
    matches = []
    for genome in genomes:
        scope = genome_scope(root, genome)
        if not scope or target.startswith(scope + "/"):
            depth = len(scope.split("/")) if scope else 0
            matches.append((depth, genome))
    matches.sort(key=lambda item: item[0], reverse=True)
    return [genome for _depth, genome in matches]


def applicable_rules(root, target, genomes):
    ancestors = ancestor_genomes(root, target, genomes)
    if not ancestors:
        return set()
    rules = set(ancestors[0]["rules"])
    for genome in ancestors:
        if genome_scope(root, genome) == "":
            rules.update(genome["rules"])
            break
    return rules


def cmd_validate(root, fmt="text", ignores=()):
    genomes, all_rules = gather(root, ignores)
    if not genomes:
        print(f"aigx-lint: no .aigx/ genome found under {root}", file=sys.stderr)
        return 2
    errors, warnings = [], []
    seen_paths = {}
    n_entries = n_forbid = 0
    for g in genomes:
        rel = to_posix(os.path.relpath(g["dir"], root))
        for rid in g["dups"]:
            errors.append(f'[{rel}] duplicate <rule id="{rid}"> (rule ids MUST be unique)')
        if not g["rules"]:
            errors.append(f"[{rel}] no <rule id> found in any concern file (need ≥1)")
        if not os.path.exists(os.path.join(g["dir"], "protocol.aigx")):
            errors.append(f"[{rel}] missing required protocol.aigx")
        if not os.path.exists(os.path.join(g["dir"], "files.aigx")):
            errors.append(f"[{rel}] missing required files.aigx")
        elif not g["entries"]:
            errors.append(f"[{rel}] files.aigx has no <file> entries (need ≥1)")

        for e in g["entries"]:
            n_entries += 1
            if e["has_forbid"]:
                n_forbid += 1
            try:
                target = safe_relative_path(root, e["path"])
            except ValueError:
                errors.append(f'[{rel}] <file path="{e["path"]}"> escapes the repository root or is invalid')
                continue
            if not os.path.exists(os.path.join(root, *target.split("/"))):
                errors.append(f"[{rel}] file entry path does not exist: {e['path']}")
            rules = applicable_rules(root, target, genomes)
            for cid in e["checks"]:
                if cid not in rules:
                    errors.append(f"[{rel}] <check> id '{cid}' (in {e['path']}) does not resolve")
            if target in seen_paths:
                warnings.append(f"duplicate <file> entry for {target} (in {rel} and {seen_paths[target]})")
            else:
                seen_paths[target] = rel

    forbid_percent = round(100 * n_forbid / n_entries) if n_entries else 0
    if forbid_percent > 40:
        warnings.append(f"<forbid> density is {forbid_percent}% of entries — scarcity preserves salience")
    status = "FAIL" if errors else "ok"
    if fmt == "json":
        print(json.dumps({
            "ok": not errors,
            "status": status,
            "genomes": len(genomes),
            "rules": len(all_rules),
            "file_entries": n_entries,
            "errors": errors,
            "warnings": warnings,
        }, indent=2, sort_keys=True))
    else:
        for w in warnings:
            print(f"  warning: {w}")
        for er in errors:
            print(f"  error:   {er}")
        print(f"\naigx-lint: {len(genomes)} genome(s), {len(all_rules)} rules, {n_entries} file entries "
              f"-> {status} ({len(errors)} error(s), {len(warnings)} warning(s))")
    return 1 if errors else 0


def resolve_error(target, message, fmt):
    if fmt == "json":
        print(json.dumps({
            "found": False,
            "path": target if isinstance(target, str) else None,
            "exists": False,
            "message": message,
        }, indent=2, sort_keys=True))
    else:
        print(f"aigx-lint: {message}", file=sys.stderr)
    return 2


def cmd_resolve(root, target, fmt="text", ignores=()):
    try:
        target = safe_relative_path(root, target)
    except ValueError as exc:
        return resolve_error(target, f"invalid resolve path: {exc}", fmt)
    try:
        genomes, _ = gather(root, ignores)
        for g in ancestor_genomes(root, target, genomes):
            for e in g["entries"]:
                try:
                    entry_path = normalize_relative_path(e["path"])
                except ValueError:
                    continue
                if entry_path == target:
                    if fmt == "json":
                        payload = entry_payload(e)
                        payload["path"] = target
                        payload["found"] = True
                        print(json.dumps(payload, indent=2, sort_keys=True))
                    else:
                        print(e["block"])
                    return 0
        exists = os.path.exists(os.path.join(root, *target.split("/")))
    except (OSError, ValueError, RuntimeError) as exc:
        return resolve_error(target, f"could not resolve path: {exc}", fmt)
    if fmt == "json":
        print(json.dumps({
            "found": False,
            "path": target,
            "exists": exists,
            "message": f"no <file> entry for '{target}'",
        }, indent=2, sort_keys=True))
    else:
        print(f"aigx-lint: no <file> entry for '{target}'")
    return 0


def cmd_stats(root, fmt="text", ignores=()):
    genomes, all_rules = gather(root, ignores)
    if not genomes:
        print(f"aigx-lint: no .aigx/ genome found under {root}", file=sys.stderr)
        return 2
    n_entries = sum(len(g["entries"]) for g in genomes)
    n_forbid = sum(1 for g in genomes for e in g["entries"] if e["has_forbid"])
    forbid_percent = (100 * n_forbid // n_entries) if n_entries else 0
    if fmt == "json":
        print(json.dumps({
            "genomes": [{
                "path": to_posix(os.path.relpath(g["dir"], root)),
                "rules": len(g["rules"]),
                "file_entries": len(g["entries"]),
            } for g in genomes],
            "total_rules": len(all_rules),
            "file_entries": n_entries,
            "forbids": n_forbid,
            "forbid_percent": forbid_percent,
        }, indent=2, sort_keys=True))
    else:
        print(f"genomes:      {len(genomes)}")
        for g in genomes:
            print(f"  - {to_posix(os.path.relpath(g['dir'], root))}: {len(g['rules'])} rules, {len(g['entries'])} entries")
        print(f"total rules:  {len(all_rules)}")
        print(f"file entries: {n_entries}")
        print(f"forbids:      {n_forbid}  ({forbid_percent}% of entries - keep this small)")
    return 0


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] in ("lint", "validate"):
        argv = argv[1:]
    elif len(argv) >= 2 and argv[0] == "resolve":
        argv = ["--resolve=" + argv[1]] + argv[2:]
    elif argv and argv[0] == "stats":
        argv = ["--stats"] + argv[1:]
    p = argparse.ArgumentParser(prog="aigx-lint", description="Validate and resolve AIGX genomes.")
    p.add_argument("--root", default=".", help="repository root (default: current directory)")
    p.add_argument("--exclude", action="append", default=[], metavar="DIR",
                   help="repo-relative dir to skip (repeatable); also reads .aigxignore")
    p.add_argument("--resolve", metavar="PATH", help="print only the nearest indexed <file> entry for PATH")
    p.add_argument("--stats", action="store_true", help="print a summary of the genome(s)")
    p.add_argument("--format", choices=("text", "json"), default="text", help="output format (default: text)")
    p.add_argument("--version", action="version", version=f"aigx-lint {__version__}")
    args = p.parse_args(argv)
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print(f"aigx-lint: not a directory: {root}", file=sys.stderr)
        return 2
    try:
        if args.resolve is not None:
            try:
                safe_relative_path(root, args.resolve)
            except ValueError as exc:
                return resolve_error(args.resolve, f"invalid resolve path: {exc}", args.format)
        ignores = load_ignores(root, args.exclude)
        if args.resolve is not None:
            return cmd_resolve(root, args.resolve, args.format, ignores)
        if args.stats:
            return cmd_stats(root, args.format, ignores)
        return cmd_validate(root, args.format, ignores)
    except (OSError, ValueError, RuntimeError) as exc:
        if args.resolve is not None:
            return resolve_error(args.resolve, f"could not resolve path: {exc}", args.format)
        print(f"aigx-lint: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
