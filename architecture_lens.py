"""Read-only Java package/import inventory, boundary rules, package
dependency graph with cycle detection and base/head architecture diff.

Extraction uses a small standard-library Java lexer plus a parser for
the compilation-unit header (package and import declarations); see
docs/ADR-002-java-extractor.md for why no third-party parser is used.
"""
import argparse
import json
import re
from pathlib import Path

NAME = r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*"
PREFIX = re.compile(NAME)
RULE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
MAX_BYTES = 1024 * 1024
MAX_FILES = 10000
MAX_RULES = 1000
MAX_REPORT_BYTES = 16 * 1024 * 1024
MAX_REPORT_PACKAGES = 10000
MAX_REPORT_EDGES = 100000

# Directory components whose contents are build output, not authored
# source: Maven target/generated-sources and Gradle build/generated both
# match. Matched anywhere below the explicitly selected root; the root
# itself is never excluded because the operator chose it.
GENERATED_DIRS = frozenset({
    "generated", "generated-sources", "generated-test-sources",
})

# True Java keywords plus the literals true/false/null: none of these may
# appear as a package or import name segment. Restricted identifiers
# (record, var, yield, sealed, permits, module, ...) stay legal segments.
KEYWORDS = frozenset("""
    abstract assert boolean break byte case catch char class const continue
    default do double else enum extends final finally float for goto if
    implements import instanceof int interface long native new package
    private protected public return short static strictfp super switch
    synchronized this throw throws transient try void volatile while
    true false null _
""".split())


class ParseError(ValueError):
    """A .java file that cannot be lexed or whose header is malformed.

    Raised instead of returning a silently partial inventory: callers
    fail closed (CLI exit 2) with the file and line as evidence.
    """


def _fail(relative, line, message):
    raise ParseError("%s:%d: %s" % (relative, line, message))


def _lex(source, relative):
    """Tokenize Java source into (kind, text, line) tuples.

    Kinds are "name" (identifiers and keywords), "literal" (string, char,
    text block and numeric literals, kept whole so their contents can
    never be mistaken for declarations) and single-character symbols.
    Comments are consumed and produce no tokens. Unterminated comments
    or literals raise ParseError at the line where they start.
    """
    tokens = []
    index, line, size = 0, 1, len(source)
    if source.startswith("\ufeff"):
        index = 1
    while index < size:
        char = source[index]
        if char in " \t\f":
            index += 1
            continue
        if char in "\r\n":
            if char == "\r" and source[index + 1:index + 2] == "\n":
                index += 1
            index += 1
            line += 1
            continue
        start_line = line
        if source.startswith("//", index):
            end = index + 2
            while end < size and source[end] not in "\r\n":
                end += 1
            index = end
            continue
        if source.startswith("/*", index):
            end = source.find("*/", index + 2)
            if end < 0:
                _fail(relative, start_line, "unterminated block comment")
            line += len(re.findall(r"\r\n|\r|\n", source[index:end]))
            index = end + 2
            continue
        if source.startswith('"""', index):
            index, line = _lex_text_block(source, index, line, relative)
            tokens.append(("literal", '"""', start_line))
            continue
        if char in "\"'":
            index = _lex_quoted(source, index, relative, start_line)
            tokens.append(("literal", char, start_line))
            continue
        if char.isalpha() or char in "_$":
            end = index + 1
            while end < size and (source[end].isalnum()
                                  or source[end] in "_$"):
                end += 1
            tokens.append(("name", source[index:end], start_line))
            index = end
            continue
        if char.isdigit():
            end = index + 1
            while end < size and (source[end].isalnum()
                                  or source[end] in "_."):
                end += 1
            tokens.append(("literal", source[index:end], start_line))
            index = end
            continue
        tokens.append((char, char, start_line))
        index += 1
    return tokens


def _lex_quoted(source, index, relative, start_line):
    """Return the index just past a string or char literal."""
    quote = source[index]
    index += 1
    while index < len(source):
        char = source[index]
        if char == "\\":
            if source[index + 1:index + 2] in ("\n", "\r", ""):
                break
            index += 2
            continue
        if char == quote:
            return index + 1
        if char in "\r\n":
            break
        index += 1
    kind = "string" if quote == '"' else "char"
    _fail(relative, start_line, "unterminated %s literal" % kind)


def _lex_text_block(source, index, line, relative):
    """Return (index, line) just past a text block starting at index."""
    start_line = line
    index += 3
    while index < len(source) and source[index] in " \t\f":
        index += 1
    if source[index:index + 1] not in ("\n", "\r"):
        _fail(relative, start_line,
              "text block opening delimiter must end the line")
    while index < len(source):
        if source.startswith('"""', index):
            return index + 3, line
        char = source[index]
        if char == "\\":
            following = source[index + 1:index + 2]
            if following == "\n" or (
                    following == "\r"
                    and source[index + 2:index + 3] != "\n"):
                line += 1
            index += 2
            continue
        if char == "\n" or (
                char == "\r" and source[index + 1:index + 2] != "\n"):
            line += 1
        index += 1
    _fail(relative, start_line, "unterminated text block")


def _check_delimiters(tokens, relative):
    """Reject unbalanced (), {} and [] outside literals and comments."""
    closing = {")": "(", "}": "{", "]": "["}
    stack = []
    for kind, _text, line in tokens:
        if kind in "([{":
            stack.append((kind, line))
        elif kind in closing:
            if not stack or stack[-1][0] != closing[kind]:
                _fail(relative, line, "unbalanced %r" % kind)
            stack.pop()
    if stack:
        kind, line = stack[-1]
        _fail(relative, line, "unclosed %r" % kind)


class _Header:
    """Cursor over tokens for parsing the compilation-unit header."""

    def __init__(self, tokens, relative):
        self.tokens = tokens
        self.relative = relative
        self.position = 0

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return (None, None, self.tokens[-1][2] if self.tokens else 1)

    def take(self):
        token = self.peek()
        self.position += 1
        return token

    def expect(self, kind, what):
        token = self.take()
        if token[0] != kind:
            _fail(self.relative, token[2], "expected %s" % what)
        return token

    def qualified_name(self, what):
        """Parse name (.name)*, rejecting keywords as segments."""
        segments = []
        while True:
            kind, text, line = self.take()
            if kind != "name" or text in KEYWORDS:
                _fail(self.relative, line,
                      "expected %s name segment" % what)
            segments.append(text)
            if self.peek()[0] != ".":
                return ".".join(segments)
            following = (self.tokens[self.position + 1]
                         if self.position + 1 < len(self.tokens)
                         else (None, None, line))
            if following[0] == "*":
                return ".".join(segments)
            self.take()

    def annotations(self):
        """Consume @Name or @Name(balanced arguments) sequences."""
        while self.peek()[0] == "@":
            following = (self.tokens[self.position + 1]
                         if self.position + 1 < len(self.tokens)
                         else (None, None, self.peek()[2]))
            if following[1] == "interface":
                break  # @interface is a type declaration, not an annotation
            self.take()
            self.qualified_name("annotation")
            if self.peek()[0] == "(":
                depth = 0
                while True:
                    kind, _text, line = self.take()
                    if kind is None:
                        _fail(self.relative, line,
                              "unterminated annotation arguments")
                    if kind == "(":
                        depth += 1
                    elif kind == ")":
                        depth -= 1
                        if depth == 0:
                            break


def _parse_header(tokens, relative):
    """Return (package or None, [(imported, static, line), ...]).

    Only the compilation-unit header is parsed: optional annotations,
    an optional package declaration, then import declarations. A file
    without a package declaration (default package, module-info)
    contributes nothing, as before. A malformed package or import
    declaration, or a misplaced one after the header, is a ParseError
    rather than a silently skipped or partial result.
    """
    header = _Header(tokens, relative)
    header.annotations()
    package = None
    if header.peek()[1] == "package":
        header.take()
        package = header.qualified_name("package")
        header.expect(";", "';' after package declaration")
    imports = []
    while header.peek()[1] == "import":
        _kind, _text, line = header.take()
        static = False
        if header.peek()[1] == "static":
            header.take()
            static = True
        elif header.peek()[1] == "module":
            _fail(relative, line, "module imports are not supported")
        imported = header.qualified_name("import")
        if header.peek()[0] == ".":
            header.take()
            header.expect("*", "'*' after '.' in import declaration")
            imported += ".*"
        header.expect(";", "';' after import declaration")
        imports.append((imported, static, line))
    depth = 0
    for kind, text, line in tokens[header.position:]:
        if kind == "{":
            depth += 1
        elif kind == "}":
            depth -= 1
        elif depth == 0 and text in ("package", "import"):
            _fail(relative, line, "misplaced %s declaration" % text)
    if package is None:
        return None, []
    return package, imports


def _excluded(path, root):
    """Decide whether a discovered .java path is outside the scan scope.

    Generated-source directories are skipped by name, and a file below a
    symlinked directory is skipped even on Python versions where rglob
    recurses into links. No excluded file is opened or counted toward the
    file limit. The operator-selected root itself is always in scope.
    """
    relative = path.relative_to(root)
    if any(part in GENERATED_DIRS for part in relative.parts[:-1]):
        return True
    parent = path.parent
    while parent != root and parent != parent.parent:
        if parent.is_symlink():
            return True
        parent = parent.parent
    return False


def _scan(root):
    """Return (declared packages, sorted import evidence tuples).

    Every .java file is lexed and delimiter-checked, and its header is
    parsed; a malformed file raises ParseError so no mode reports a
    silently partial tree.
    """
    root = Path(root)
    if not root.is_dir():
        raise ValueError("expected directory")
    packages = set()
    edges = set()
    count = 0
    for path in root.rglob("*.java"):
        if path.is_symlink() or not path.is_file() or _excluded(path, root):
            continue
        count += 1
        if count > MAX_FILES:
            raise ValueError("too many files")
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("source file too large")
        relative = path.relative_to(root).as_posix()
        tokens = _lex(raw.decode("utf-8"), relative)
        _check_delimiters(tokens, relative)
        package, imports = _parse_header(tokens, relative)
        if package is None:
            continue
        packages.add(package)
        for imported, static, line in imports:
            edges.add((package, imported, static, relative, line))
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


def _violation(package, imported, config):
    """Return (is_violation, deciding_rule_id_or_None) for one import.

    The most specific matching rule decides (longest from+to prefixes);
    deny wins a tie, so a narrow allow can carve an exception out of a
    broad deny but never the reverse by accident. Edges matched by no
    rule fall back to the configured default; a default-deny violation
    has no deciding rule, hence the None id.
    """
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
            return False, None
        return True, sorted(r["id"] for r in denied)[0]
    if config["default"] == "allow":
        return False, None
    return True, None


def check(root, config):
    """Evaluate boundary rules over the import edges under root.

    A violation is structural evidence only; it says nothing about
    exploitability.
    """
    violations = []
    _declared, edges = _scan(root)
    for package, imported, _static, relative, line in edges:
        violated, rule_id = _violation(package, imported, config)
        if not violated:
            continue
        violations.append({
            "rule": rule_id,
            "from": package,
            "import": imported,
            "target": _target_package(imported),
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


def _valid_name(name):
    return (isinstance(name, str) and PREFIX.fullmatch(name) is not None
            and not any(segment in KEYWORDS
                        for segment in name.split(".")))


def _valid_import(name):
    if not isinstance(name, str):
        return False
    return _valid_name(name[:-2] if name.endswith(".*") else name)


def _valid_source(source):
    if not isinstance(source, dict) or set(source) != {"path", "line"}:
        return False
    path, line = source["path"], source["line"]
    return (isinstance(path, str) and bool(path)
            and not path.startswith("/") and "\\" not in path
            and ".." not in path.split("/")
            and isinstance(line, int) and not isinstance(line, bool)
            and line >= 1)


def _snapshot_from_inventory(report):
    """Validate an inventory report and resolve it into a snapshot.

    Inventory reports carry no source locations, so every edge keeps
    source None: missing evidence is marked downstream, never invented.
    """
    entries = report["packages"]
    if not isinstance(entries, list) or len(entries) > MAX_REPORT_PACKAGES:
        raise ValueError("invalid inventory report: packages")
    declared = []
    for entry in entries:
        if (not isinstance(entry, dict)
                or set(entry) != {"name", "imports"}
                or not _valid_name(entry["name"])
                or not isinstance(entry["imports"], list)
                or len(entry["imports"]) > MAX_REPORT_EDGES
                or not all(_valid_import(name) for name in entry["imports"])
                or len(set(entry["imports"])) != len(entry["imports"])):
            raise ValueError("invalid inventory report: package entry")
        declared.append(entry["name"])
    if len(set(declared)) != len(declared):
        raise ValueError("invalid inventory report: duplicate package")
    known = set(declared)
    edges = []
    for entry in entries:
        for imported in entry["imports"]:
            kind, target = _resolve(imported, False, known)
            edges.append({"from": entry["name"], "to": target,
                          "import": imported, "kind": kind, "source": None})
    if len(edges) > MAX_REPORT_EDGES:
        raise ValueError("invalid inventory report: too many edges")
    internal = [(edge["from"], edge["to"]) for edge in edges
                if edge["kind"] == "internal"]
    return {"packages": sorted(known), "edges": edges,
            "cycles": _cycles(known, internal)}


def _snapshot_from_graph(report):
    """Validate a graph report strictly and return it as a snapshot.

    The report must be internally consistent: known packages only,
    internal edges pointing at a declared package prefix of the
    import, external/unknown edges without a target, and cycles equal
    to the recomputed SCCs. Anything else fails closed.
    """
    packages, edges, cycles = (report["packages"], report["edges"],
                               report["cycles"])
    if (not isinstance(packages, list)
            or len(packages) > MAX_REPORT_PACKAGES
            or not all(_valid_name(name) for name in packages)
            or len(set(packages)) != len(packages)):
        raise ValueError("invalid graph report: packages")
    known = set(packages)
    roots = {name.split(".")[0] for name in known}
    if not isinstance(edges, list) or len(edges) > MAX_REPORT_EDGES:
        raise ValueError("invalid graph report: edges")
    seen = set()
    by_import = {}
    for edge in edges:
        if (not isinstance(edge, dict)
                or set(edge) != {"from", "to", "import", "kind", "source"}
                or edge["from"] not in known
                or not _valid_import(edge["import"])
                or edge["kind"] not in ("internal", "external", "unknown")
                or not _valid_source(edge["source"])):
            raise ValueError("invalid graph report: edge entry")
        name = (edge["import"][:-2] if edge["import"].endswith(".*")
                else edge["import"])
        if edge["kind"] == "internal":
            if edge["to"] not in known or not _matches(edge["to"], name):
                raise ValueError("invalid graph report: internal target")
        elif edge["to"] is not None:
            raise ValueError("invalid graph report: unresolved target")
        if edge["kind"] == "external" and name.split(".")[0] in roots:
            raise ValueError("invalid graph report: external root")
        if edge["kind"] == "unknown" and name.split(".")[0] not in roots:
            raise ValueError("invalid graph report: unknown root")
        identity = (edge["from"], edge["import"], edge["kind"], edge["to"],
                    edge["source"]["path"], edge["source"]["line"])
        if identity in seen:
            raise ValueError("invalid graph report: duplicate edge")
        seen.add(identity)
        key = (edge["from"], edge["import"])
        if by_import.setdefault(key, (edge["kind"], edge["to"])) != (
                edge["kind"], edge["to"]):
            raise ValueError("invalid graph report: conflicting edge")
    if (not isinstance(cycles, list)
            or not all(isinstance(cycle, list) and cycle
                       and all(name in known for name in cycle)
                       and cycle == sorted(set(cycle))
                       for cycle in cycles)
            or cycles != sorted(cycles)):
        raise ValueError("invalid graph report: cycles")
    internal = [(edge["from"], edge["to"]) for edge in edges
                if edge["kind"] == "internal"]
    if cycles != _cycles(known, internal):
        raise ValueError("invalid graph report: cycles do not match edges")
    return {"packages": sorted(known), "edges": edges, "cycles": cycles}


def load_snapshot(path):
    """Load one compare input: a source tree or an offline JSON report.

    Reports are the inventory or graph JSON this tool prints. They are
    validated strictly and fail closed (ValueError): an unknown schema
    or inconsistent report never produces a partial diff.
    """
    path = Path(path)
    if path.is_dir():
        result = graph(path)
        return {"packages": result["packages"], "edges": result["edges"],
                "cycles": result["cycles"]}
    if path.is_symlink() or not path.is_file():
        raise ValueError("compare input not found: %s" % path)
    with path.open("rb") as stream:
        raw = stream.read(MAX_REPORT_BYTES + 1)
    if len(raw) > MAX_REPORT_BYTES:
        raise ValueError("compare report too large: %s" % path)
    try:
        report = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("compare input is not a source tree or JSON "
                         "report: %s" % path) from error
    if not isinstance(report, dict):
        raise ValueError("invalid compare report: %s" % path)
    version = report.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool) \
            or version != 1:
        raise ValueError("unsupported compare report schema_version")
    if set(report) == {"schema_version", "packages"}:
        return _snapshot_from_inventory(report)
    if set(report) == {"schema_version", "packages", "edges", "cycles"}:
        return _snapshot_from_graph(report)
    raise ValueError("compare report must be an inventory or graph report")


def _aggregate_edges(edges):
    """Group edge occurrences by identity, keeping sorted evidence."""
    grouped = {}
    for edge in edges:
        key = (edge["from"], edge["import"], edge["kind"], edge["to"])
        entry = grouped.setdefault(key, {
            "from": edge["from"], "to": edge["to"],
            "import": edge["import"], "kind": edge["kind"], "sources": []})
        if edge["source"] is not None \
                and edge["source"] not in entry["sources"]:
            entry["sources"].append(edge["source"])
    for entry in grouped.values():
        entry["sources"].sort(key=lambda s: (s["path"], s["line"]))
        entry["evidence_absent"] = not entry["sources"]
    return grouped


def _edge_sort_key(entry):
    return (entry["from"], entry["import"], entry["kind"],
            entry["to"] or "")


def _rename_candidates(base, head, removed, added):
    """Flag probable package renames from identical outgoing imports.

    Structural evidence can never prove a rename, so a removed and an
    added package sharing exactly the same non-empty set of outgoing
    imports is only a candidate: "probable" when the pairing is unique
    on both sides, "uncertain" when several packages share the set.
    A rename that also rewrites its imports shows up as a plain
    removal plus addition, with no candidate claimed.
    """
    def outgoing(snapshot):
        imports = {}
        for edge in snapshot["edges"]:
            imports.setdefault(edge["from"], set()).add(edge["import"])
        return imports

    base_imports, head_imports = outgoing(base), outgoing(head)
    candidates = []
    for package in removed:
        signature = base_imports.get(package, set())
        if not signature:
            continue
        matches = [name for name in added
                   if head_imports.get(name, set()) == signature]
        if not matches:
            continue
        unique = len(matches) == 1 and sum(
            1 for name in removed
            if base_imports.get(name, set()) == signature) == 1
        candidates.append({
            "removed": package,
            "added": matches,
            "confidence": "probable" if unique else "uncertain",
            "basis": "identical outgoing import set",
            "imports": sorted(signature),
        })
    return candidates


def _snapshot_violations(snapshot, config):
    grouped = {}
    for edge in snapshot["edges"]:
        violated, rule_id = _violation(edge["from"], edge["import"], config)
        if not violated:
            continue
        key = (rule_id, edge["from"], edge["import"])
        entry = grouped.setdefault(key, {
            "rule": rule_id, "from": edge["from"],
            "import": edge["import"],
            "target": _target_package(edge["import"]), "sources": []})
        if edge["source"] is not None \
                and edge["source"] not in entry["sources"]:
            entry["sources"].append(edge["source"])
    for entry in grouped.values():
        entry["sources"].sort(key=lambda s: (s["path"], s["line"]))
        entry["evidence_absent"] = not entry["sources"]
    return grouped


def _policy_diff(base, head, base_config, head_config):
    base_rules = {rule["id"]: rule for rule in base_config["rules"]}
    head_rules = {rule["id"]: rule for rule in head_config["rules"]}
    base_violations = _snapshot_violations(base, base_config)
    head_violations = _snapshot_violations(head, head_config)
    sort_key = lambda entry: (entry["rule"] or "", entry["from"],
                              entry["import"])
    return {
        "default": {"base": base_config["default"],
                    "head": head_config["default"],
                    "changed": base_config["default"]
                    != head_config["default"]},
        "rules_added": [head_rules[name] for name in sorted(head_rules)
                        if name not in base_rules],
        "rules_removed": [base_rules[name] for name in sorted(base_rules)
                          if name not in head_rules],
        "rules_changed": [
            {"id": name, "base": base_rules[name], "head": head_rules[name]}
            for name in sorted(base_rules)
            if name in head_rules and base_rules[name] != head_rules[name]],
        "violations": {
            "new": sorted((head_violations[key] for key in head_violations
                           if key not in base_violations), key=sort_key),
            "resolved": sorted((base_violations[key]
                                for key in base_violations
                                if key not in head_violations), key=sort_key),
            "unchanged_count": len(set(base_violations)
                                   & set(head_violations)),
        },
    }


def compare(base, head, base_config=None, head_config=None):
    """Deterministic architecture diff between two snapshots.

    Packages and import edges are reported added/removed; an edge whose
    resolution kind or target changed is reported once as changed, not
    as a removal plus an addition. Source locations moving alone is
    not a change. Cycles are compared as component sets. Policy and
    violation changes are included only when rules are supplied (the
    same config for both sides, or one per side). Everything is
    sorted, so identical inputs always produce identical output.
    """
    base_packages, head_packages = set(base["packages"]), set(head["packages"])
    packages_added = sorted(head_packages - base_packages)
    packages_removed = sorted(base_packages - head_packages)

    base_edges = _aggregate_edges(base["edges"])
    head_edges = _aggregate_edges(head["edges"])
    changed, changed_keys = [], set()
    base_by_import = {(e["from"], e["import"]): e
                      for e in base_edges.values()}
    head_by_import = {(e["from"], e["import"]): e
                      for e in head_edges.values()}
    for key in sorted(set(base_by_import) & set(head_by_import)):
        before, after = base_by_import[key], head_by_import[key]
        if (before["kind"], before["to"]) == (after["kind"], after["to"]):
            continue
        changed.append({
            "from": key[0], "import": key[1],
            "base": {"kind": before["kind"], "to": before["to"],
                     "sources": before["sources"],
                     "evidence_absent": before["evidence_absent"]},
            "head": {"kind": after["kind"], "to": after["to"],
                     "sources": after["sources"],
                     "evidence_absent": after["evidence_absent"]},
        })
        changed_keys.add(key)
    edges_added = sorted(
        (entry for key, entry in head_edges.items()
         if key not in base_edges
         and (entry["from"], entry["import"]) not in changed_keys),
        key=_edge_sort_key)
    edges_removed = sorted(
        (entry for key, entry in base_edges.items()
         if key not in head_edges
         and (entry["from"], entry["import"]) not in changed_keys),
        key=_edge_sort_key)

    base_cycles = {tuple(cycle) for cycle in base["cycles"]}
    head_cycles = {tuple(cycle) for cycle in head["cycles"]}
    cycles_new = sorted(list(cycle) for cycle in head_cycles - base_cycles)
    cycles_resolved = sorted(list(cycle)
                             for cycle in base_cycles - head_cycles)

    policy = None
    if base_config is not None:
        policy = _policy_diff(base, head, base_config,
                              head_config if head_config is not None
                              else base_config)

    summary = {
        "packages_added": len(packages_added),
        "packages_removed": len(packages_removed),
        "edges_added": len(edges_added),
        "edges_removed": len(edges_removed),
        "edges_changed": len(changed),
        "cycles_new": len(cycles_new),
        "cycles_resolved": len(cycles_resolved),
        "violations_new": (len(policy["violations"]["new"])
                           if policy else None),
        "violations_resolved": (len(policy["violations"]["resolved"])
                                if policy else None),
    }
    policy_changed = policy is not None and (
        policy["default"]["changed"] or policy["rules_added"]
        or policy["rules_removed"] or policy["rules_changed"])
    return {
        "schema_version": 1,
        "status": ("changed" if any(summary.values()) or policy_changed
                   else "unchanged"),
        "summary": summary,
        "packages": {"added": packages_added, "removed": packages_removed},
        "edges": {"added": edges_added, "removed": edges_removed,
                  "changed": changed},
        "cycles": {"new": cycles_new, "resolved": cycles_resolved},
        "rename_candidates": _rename_candidates(
            base, head, packages_removed, packages_added),
        "policy": policy,
    }


def _markdown_cell(text):
    return str(text).replace("|", "\\|").replace("`", "'")


def _evidence(sources):
    if not sources:
        return "absent"
    return ", ".join("%s:%d" % (source["path"], source["line"])
                     for source in sources)


def render_markdown_diff(result):
    """Render a compare result as PR-ready Markdown.

    Only changes are listed; an unchanged comparison is a summary and
    one line, never a dump of the whole inventory.
    """
    summary = result["summary"]
    lines = ["## Architecture diff", ""]
    counts = [
        "%d package(s) added" % summary["packages_added"],
        "%d removed" % summary["packages_removed"],
        "%d edge(s) added" % summary["edges_added"],
        "%d removed" % summary["edges_removed"],
        "%d changed" % summary["edges_changed"],
        "%d cycle(s) new" % summary["cycles_new"],
        "%d resolved" % summary["cycles_resolved"],
    ]
    if summary["violations_new"] is not None:
        counts.append("%d violation(s) new" % summary["violations_new"])
        counts.append("%d resolved" % summary["violations_resolved"])
    lines.append("Summary: " + ", ".join(counts) + ".")
    if result["status"] == "unchanged":
        lines += ["", "No architecture changes detected."]
        return "\n".join(lines) + "\n"

    def section(title):
        lines.extend(["", "### " + title, ""])

    def package_list(title, names):
        if names:
            section(title)
            lines.extend("- `%s`" % _markdown_cell(name) for name in names)

    def edge_table(title, edges):
        if not edges:
            return
        section(title)
        lines.append("| From | Import | Kind | To | Evidence |")
        lines.append("| --- | --- | --- | --- | --- |")
        for edge in edges:
            lines.append("| `%s` | `%s` | %s | %s | %s |" % (
                _markdown_cell(edge["from"]),
                _markdown_cell(edge["import"]), edge["kind"],
                "`%s`" % _markdown_cell(edge["to"]) if edge["to"] else "—",
                _markdown_cell(_evidence(edge["sources"]))))

    package_list("Packages added", result["packages"]["added"])
    package_list("Packages removed", result["packages"]["removed"])
    edge_table("Edges added", result["edges"]["added"])
    edge_table("Edges removed", result["edges"]["removed"])
    if result["edges"]["changed"]:
        section("Edges changed")
        lines.append("| From | Import | Base | Head | Evidence |")
        lines.append("| --- | --- | --- | --- | --- |")
        for edge in result["edges"]["changed"]:
            lines.append("| `%s` | `%s` | %s → %s | %s → %s | %s |" % (
                _markdown_cell(edge["from"]),
                _markdown_cell(edge["import"]),
                edge["base"]["kind"], edge["base"]["to"] or "—",
                edge["head"]["kind"], edge["head"]["to"] or "—",
                _markdown_cell(_evidence(edge["head"]["sources"]))))
    if result["rename_candidates"]:
        section("Possible package renames")
        for candidate in result["rename_candidates"]:
            lines.append("- `%s` → %s (%s, %s; not proven)" % (
                _markdown_cell(candidate["removed"]),
                ", ".join("`%s`" % _markdown_cell(name)
                          for name in candidate["added"]),
                candidate["confidence"], candidate["basis"]))
    for title, cycles in (("Cycles new", result["cycles"]["new"]),
                          ("Cycles resolved", result["cycles"]["resolved"])):
        if cycles:
            section(title)
            lines.extend("- " + ", ".join("`%s`" % _markdown_cell(name)
                                           for name in cycle)
                         for cycle in cycles)
    policy = result["policy"]
    if policy is not None:
        if policy["default"]["changed"] or policy["rules_added"] \
                or policy["rules_removed"] or policy["rules_changed"]:
            section("Policy changes")
            if policy["default"]["changed"]:
                lines.append("- Default: `%s` → `%s`"
                             % (policy["default"]["base"],
                                policy["default"]["head"]))
            for verb, rules in (("Rule added", policy["rules_added"]),
                                ("Rule removed", policy["rules_removed"])):
                for rule in rules:
                    lines.append("- %s: `%s` (%s `%s` → `%s`)" % (
                        verb, _markdown_cell(rule["id"]), rule["effect"],
                        _markdown_cell(rule["from"]),
                        _markdown_cell(rule["to"])))
            for change in policy["rules_changed"]:
                lines.append("- Rule changed: `%s` (%s `%s` → `%s` becomes "
                             "%s `%s` → `%s`)" % (
                                 _markdown_cell(change["id"]),
                                 change["base"]["effect"],
                                 _markdown_cell(change["base"]["from"]),
                                 _markdown_cell(change["base"]["to"]),
                                 change["head"]["effect"],
                                 _markdown_cell(change["head"]["from"]),
                                 _markdown_cell(change["head"]["to"])))
        for title, violations in (
                ("Violations new", policy["violations"]["new"]),
                ("Violations resolved", policy["violations"]["resolved"])):
            if not violations:
                continue
            section(title)
            lines.append("| Rule | From | Import | Evidence |")
            lines.append("| --- | --- | --- | --- |")
            for violation in violations:
                lines.append("| %s | `%s` | `%s` | %s |" % (
                    "`%s`" % _markdown_cell(violation["rule"])
                    if violation["rule"] else "(default deny)",
                    _markdown_cell(violation["from"]),
                    _markdown_cell(violation["import"]),
                    _markdown_cell(_evidence(violation["sources"]))))
    lines += ["", "Structural evidence from explicit imports only; "
              "absent evidence is marked, never inferred."]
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
    parser.add_argument("--compare", type=Path, metavar="BASE",
                        help="compare BASE against the positional head; "
                             "each side is a source tree or an offline "
                             "inventory/graph JSON report")
    parser.add_argument("--format", choices=("json", "markdown"),
                        default="json",
                        help="with --compare, output format (default json; "
                             "markdown is PR-ready)")
    parser.add_argument("--base-rules", type=Path, metavar="FILE",
                        help="with --compare and --head-rules, boundary "
                             "rules for the base side")
    parser.add_argument("--head-rules", type=Path, metavar="FILE",
                        help="with --compare and --base-rules, boundary "
                             "rules for the head side")
    parser.add_argument("--fail-on-new-cycles", action="store_true",
                        help="with --compare, exit 1 when the head adds a "
                             "dependency cycle (default: report, exit 0)")
    parser.add_argument("--fail-on-new-violations", action="store_true",
                        help="with --compare and rules, exit 1 when the "
                             "head adds a boundary violation")
    args = parser.parse_args(argv)
    if args.compare is not None and args.graph is not None:
        parser.exit(2, "error: --compare and --graph are mutually "
                       "exclusive\n")
    if args.rules is not None and args.graph is not None:
        parser.exit(2, "error: --rules and --graph are mutually exclusive\n")
    if args.fail_on_cycles and args.graph is None:
        parser.exit(2, "error: --fail-on-cycles requires --graph "
                       "(with --compare use --fail-on-new-cycles)\n")
    if args.compare is None:
        if args.format != "json":
            parser.exit(2, "error: --format requires --compare\n")
        if args.base_rules is not None or args.head_rules is not None:
            parser.exit(2, "error: --base-rules/--head-rules require "
                           "--compare\n")
        if args.fail_on_new_cycles or args.fail_on_new_violations:
            parser.exit(2, "error: --fail-on-new-* requires --compare\n")
    else:
        if (args.base_rules is None) != (args.head_rules is None):
            parser.exit(2, "error: --base-rules and --head-rules must be "
                           "given together\n")
        if args.rules is not None and args.base_rules is not None:
            parser.exit(2, "error: --rules and --base-rules/--head-rules "
                           "are mutually exclusive\n")
        if args.fail_on_new_violations and args.rules is None \
                and args.base_rules is None:
            parser.exit(2, "error: --fail-on-new-violations requires "
                           "rules\n")
    if args.compare is not None:
        try:
            base_config = head_config = None
            if args.rules is not None:
                base_config = load_rules(args.rules)
            elif args.base_rules is not None:
                base_config = load_rules(args.base_rules)
                head_config = load_rules(args.head_rules)
        except (OSError, ValueError) as error:
            parser.exit(2, "error: invalid rules file: %s\n" % error)
        try:
            result = compare(load_snapshot(args.compare),
                             load_snapshot(args.root),
                             base_config, head_config)
        except ParseError as error:
            parser.exit(2, "error: parse failure: %s\n" % error)
        except (OSError, ValueError, UnicodeError) as error:
            parser.exit(2, "error: invalid compare input: %s\n" % error)
        if args.format == "markdown":
            print(render_markdown_diff(result), end="")
        else:
            print(json.dumps(result, sort_keys=True))
        if args.fail_on_new_cycles and result["cycles"]["new"]:
            return 1
        if args.fail_on_new_violations \
                and result["summary"]["violations_new"]:
            return 1
        return 0
    if args.graph is not None:
        try:
            result = graph(args.root)
        except ParseError as error:
            parser.exit(2, "error: parse failure: %s\n" % error)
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
        except ParseError as error:
            parser.exit(2, "error: parse failure: %s\n" % error)
        except (OSError, ValueError, UnicodeError):
            parser.exit(2, "error: unreadable or unsupported source tree\n")
        print(json.dumps(result, sort_keys=True))
        return 1 if result["violations"] else 0
    try:
        result = inventory(args.root)
    except ParseError as error:
        parser.exit(2, "error: parse failure: %s\n" % error)
    except (OSError, ValueError, UnicodeError):
        parser.exit(2, "error: unreadable or unsupported source tree\n")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
