"""Heuristic, read-only Java package/import inventory, boundary rules
and package dependency graph with cycle detection."""
import argparse
import json
import re
from pathlib import Path

NAME = r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*"
PACKAGE = re.compile(r"^\s*package\s+(" + NAME + r")\s*;", re.M)
IMPORT = re.compile(r"^\s*import\s+(static\s+)?(" + NAME + r"(?:\.\*)?)\s*;", re.M)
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
            edges.add((match.group(1), found.group(2), bool(found.group(1)),
                       relative, line))
    return packages, sorted(edges)


def inventory(root):
    declared, edges = _scan(root)
    packages = {name: set() for name in declared}
    for package, imported, _static, _path, _line in edges:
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
    for package, imported, _static, relative, line in edges:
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


def _resolve(imported, static, known):
    """Classify one import against the declared packages.

    Returns (kind, target_package_or_None). Resolution is conservative:
    an import is internal only when the most specific known package
    prefix leaves exactly the imported type (one segment), a wildcard
    naming that package, or a static member of a type in it. Anything
    sharing a root segment with a known package but not resolving
    exactly -- an undeclared subpackage, a nested type, a missing
    module -- is unknown, never guessed. Imports sharing no root
    segment with any known package are external.
    """
    wildcard = imported.endswith(".*")
    name = imported[:-2] if wildcard else imported
    prefixes = [package for package in known if _matches(package, name)]
    if prefixes:
        package = max(prefixes, key=len)
        remainder = name[len(package):].lstrip(".")
        segments = remainder.split(".") if remainder else []
        if wildcard and not segments:
            return "internal", package
        if not wildcard and len(segments) == 1 and not static:
            return "internal", package
        if static and len(segments) == (1 if wildcard else 2):
            # import static pkg.Type.MEMBER / pkg.Type.*
            return "internal", package
        return "unknown", None
    roots = {package.split(".")[0] for package in known}
    if name.split(".")[0] in roots:
        return "unknown", None
    return "external", None


def _cycles(packages, internal_edges):
    """Deterministic strongly connected components that form cycles.

    Iterative Tarjan over sorted nodes and sorted adjacency, so the
    result never depends on file or set iteration order. A component
    is a cycle when it has more than one package or a self-loop.
    """
    adjacency = {package: set() for package in packages}
    for source, target in internal_edges:
        adjacency[source].add(target)
    index_of, lowlink, on_stack, stack, components = {}, {}, set(), [], []
    counter = 0
    for start in sorted(packages):
        if start in index_of:
            continue
        work = [(start, iter(sorted(adjacency[start])))]
        index_of[start] = lowlink[start] = counter
        counter += 1
        stack.append(start)
        on_stack.add(start)
        while work:
            node, neighbours = work[-1]
            advanced = False
            for neighbour in neighbours:
                if neighbour not in index_of:
                    index_of[neighbour] = lowlink[neighbour] = counter
                    counter += 1
                    stack.append(neighbour)
                    on_stack.add(neighbour)
                    work.append((neighbour, iter(sorted(adjacency[neighbour]))))
                    advanced = True
                    break
                if neighbour in on_stack:
                    lowlink[node] = min(lowlink[node], index_of[neighbour])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                lowlink[parent] = min(lowlink[parent], lowlink[node])
            if lowlink[node] == index_of[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                if len(component) > 1 or node in adjacency[node]:
                    components.append(sorted(component))
    return sorted(components)


def graph(root):
    """Resolve import edges to packages and detect dependency cycles.

    Only internal edges form the package graph; external and unknown
    edges are reported with their evidence but never guessed into the
    graph. A cycle is structural evidence from explicit imports only.
    """
    declared, edges = _scan(root)
    resolved = []
    internal = []
    for package, imported, static, relative, line in edges:
        kind, target = _resolve(imported, static, declared)
        resolved.append({
            "from": package,
            "to": target,
            "import": imported,
            "kind": kind,
            "source": {"path": relative, "line": line},
        })
        if kind == "internal":
            internal.append((package, target))
    return {
        "schema_version": 1,
        "packages": sorted(declared),
        "edges": resolved,
        "cycles": _cycles(declared, internal),
    }


def render_mermaid(result):
    """Render the internal package graph as a Mermaid flowchart.

    External and unknown edges stay in the JSON report; the diagram
    shows declared packages only, with cycle members highlighted.
    Node ids follow the sorted package order, so output is stable.
    """
    packages = result["packages"]
    ids = {package: "n%d" % position for position, package in enumerate(packages)}
    lines = ["flowchart LR"]
    for package in packages:
        lines.append('    %s["%s"]' % (ids[package], package))
    internal = sorted({(edge["from"], edge["to"]) for edge in result["edges"]
                       if edge["kind"] == "internal"})
    for source, target in internal:
        lines.append("    %s --> %s" % (ids[source], ids[target]))
    cyclic = sorted({package for cycle in result["cycles"] for package in cycle})
    if cyclic:
        lines.append("    classDef cycle fill:#f8d7da,stroke:#842029;")
        lines.append("    class %s cycle;"
                     % ",".join(ids[package] for package in cyclic))
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--rules", type=Path, metavar="FILE",
                        help="JSON boundary rules to check imports against; "
                             "exit 1 when a violation is found")
    parser.add_argument("--graph", choices=("json", "mermaid"),
                        help="print the resolved package dependency graph "
                             "with cycle detection instead of the inventory")
    parser.add_argument("--fail-on-cycles", action="store_true",
                        help="with --graph, exit 1 when a dependency cycle "
                             "is found (default: report cycles, exit 0)")
    args = parser.parse_args(argv)
    if args.rules is not None and args.graph is not None:
        parser.exit(2, "error: --rules and --graph are mutually exclusive\n")
    if args.fail_on_cycles and args.graph is None:
        parser.exit(2, "error: --fail-on-cycles requires --graph\n")
    if args.graph is not None:
        try:
            result = graph(args.root)
        except (OSError, ValueError, UnicodeError):
            parser.exit(2, "error: unreadable or unsupported source tree\n")
        if args.graph == "mermaid":
            print(render_mermaid(result), end="")
        else:
            print(json.dumps(result, sort_keys=True))
        return 1 if args.fail_on_cycles and result["cycles"] else 0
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
