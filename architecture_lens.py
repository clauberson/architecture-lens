"""Heuristic, read-only Java package/import inventory and boundary rules."""
import argparse
import json
import re
from pathlib import Path

NAME = r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*"
PACKAGE = re.compile(r"^\s*package\s+(" + NAME + r")\s*;", re.M)
IMPORT = re.compile(r"^\s*import\s+(?:static\s+)?(" + NAME + r"(?:\.\*)?)\s*;", re.M)
PREFIX = re.compile(NAME)
RULE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
MAX_BYTES = 1024 * 1024
MAX_FILES = 10000
MAX_RULES = 1000


def _strip_comments(source):
    # Blank comments out instead of deleting them so line numbers in the
    # remaining text still match the original file. Limited heuristic;
    # this is not a Java lexer.
    return COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), source)


def _scan(root):
    """Return (declared packages, sorted import evidence tuples)."""
    root = Path(root)
    if not root.is_dir():
        raise ValueError("expected directory")
    packages = set()
    edges = set()
    count = 0
    for path in root.rglob("*.java"):
        if path.is_symlink() or not path.is_file():
            continue
        count += 1
        if count > MAX_FILES:
            raise ValueError("too many files")
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("source file too large")
        source = _strip_comments(raw.decode("utf-8"))
        match = PACKAGE.search(source)
        if not match:
            continue
        packages.add(match.group(1))
        relative = path.relative_to(root).as_posix()
        for found in IMPORT.finditer(source):
            line = source.count("\n", 0, found.start()) + 1
            edges.add((match.group(1), found.group(1), relative, line))
    return packages, sorted(edges)


def inventory(root):
    declared, edges = _scan(root)
    packages = {name: set() for name in declared}
    for package, imported, _path, _line in edges:
        packages[package].add(imported)
    return {"schema_version": 1, "packages": [
        {"name": name, "imports": sorted(imports)}
        for name, imports in sorted(packages.items())]}


def load_rules(path):
    """Load and strictly validate a boundary-rules JSON file.

    Any structural problem raises ValueError: an invalid policy must fail
    closed instead of silently checking nothing.
    """
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("rules file not found")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("rules file too large")
    try:
        config = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("rules file is not valid JSON") from error
    if not isinstance(config, dict):
        raise ValueError("rules file must contain a JSON object")
    unknown = set(config) - {"schema_version", "default", "rules"}
    if unknown:
        raise ValueError("unknown rules keys: " + ", ".join(sorted(unknown)))
    if config.get("schema_version") != 1:
        raise ValueError("unsupported rules schema_version")
    default = config.get("default", "allow")
    if default not in ("allow", "deny"):
        raise ValueError("default must be 'allow' or 'deny'")
    rules = config.get("rules")
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        raise ValueError("rules must be a list of at most %d entries" % MAX_RULES)
    if not rules and default != "deny":
        raise ValueError("rules must not be empty unless default is 'deny'")
    seen = set()
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {"id", "effect", "from", "to"}:
            raise ValueError("each rule needs exactly id, effect, from and to")
        if not isinstance(rule["id"], str) or not RULE_ID.fullmatch(rule["id"]):
            raise ValueError("invalid rule id")
        if rule["id"] in seen:
            raise ValueError("duplicate rule id: " + rule["id"])
        seen.add(rule["id"])
        if rule["effect"] not in ("allow", "deny"):
            raise ValueError("rule effect must be 'allow' or 'deny'")
        for key in ("from", "to"):
            if not isinstance(rule[key], str) or not PREFIX.fullmatch(rule[key]):
                raise ValueError("rule %s must be a package prefix" % key)
    return {"default": default, "rules": rules}


def _matches(prefix, package):
    return package == prefix or package.startswith(prefix + ".")


def _target_package(imported):
    # Imports name a type (or a static member); the boundary is the
    # package above it. Wildcard imports already name the package.
    if imported.endswith(".*"):
        return imported[:-2]
    return imported.rpartition(".")[0] or imported


def check(root, config):
    """Evaluate boundary rules over the import edges under root.

    The most specific matching rule decides (longest from+to prefixes);
    deny wins a tie, so a narrow allow can carve an exception out of a
    broad deny but never the reverse by accident. Edges matched by no
    rule fall back to the configured default. A violation is structural
    evidence only; it says nothing about exploitability.
    """
    violations = []
    _declared, edges = _scan(root)
    for package, imported, relative, line in edges:
        target = _target_package(imported)
        matching = [rule for rule in config["rules"]
                    if _matches(rule["from"], package)
                    and _matches(rule["to"], target)]
        if matching:
            specificity = max(len(r["from"]) + len(r["to"]) for r in matching)
            deciding = [r for r in matching
                        if len(r["from"]) + len(r["to"]) == specificity]
            denied = [r for r in deciding if r["effect"] == "deny"]
            if not denied:
                continue
            rule_id = sorted(r["id"] for r in denied)[0]
        elif config["default"] == "allow":
            continue
        else:
            rule_id = None
        violations.append({
            "rule": rule_id,
            "from": package,
            "import": imported,
            "target": target,
            "source": {"path": relative, "line": line},
        })
    return {
        "schema_version": 1,
        "status": "fail" if violations else "pass",
        "edges_checked": len(edges),
        "violations": violations,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--rules", type=Path, metavar="FILE",
                        help="JSON boundary rules to check imports against; "
                             "exit 1 when a violation is found")
    args = parser.parse_args(argv)
    if args.rules is not None:
        try:
            config = load_rules(args.rules)
        except (OSError, ValueError) as error:
            parser.exit(2, "error: invalid rules file: %s\n" % error)
        try:
            result = check(args.root, config)
        except (OSError, ValueError, UnicodeError):
            parser.exit(2, "error: unreadable or unsupported source tree\n")
        print(json.dumps(result, sort_keys=True))
        return 1 if result["violations"] else 0
    try:
        result = inventory(args.root)
    except (OSError, ValueError, UnicodeError):
        parser.exit(2, "error: unreadable or unsupported source tree\n")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
