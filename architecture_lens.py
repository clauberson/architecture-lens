"""Heuristic, read-only Java package/import inventory."""
import argparse
import json
import re
from pathlib import Path

NAME = r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*"
PACKAGE = re.compile(r"^\s*package\s+(" + NAME + r")\s*;", re.M)
IMPORT = re.compile(r"^\s*import\s+(?:static\s+)?(" + NAME + r"(?:\.\*)?)\s*;", re.M)
MAX_BYTES = 1024 * 1024
MAX_FILES = 10000

def inventory(root):
    root = Path(root)
    if not root.is_dir():
        raise ValueError("expected directory")
    packages = {}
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
        source = raw.decode("utf-8")
        # Limited heuristic; this is not a Java lexer.
        source = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
        match = PACKAGE.search(source)
        if match:
            packages.setdefault(match.group(1), set()).update(IMPORT.findall(source))
    return {"schema_version": 1, "packages": [
        {"name": name, "imports": sorted(imports)}
        for name, imports in sorted(packages.items())]}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    try:
        result = inventory(args.root)
    except (OSError, ValueError, UnicodeError):
        parser.exit(2, "error: unreadable or unsupported source tree\n")
    print(json.dumps(result, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
