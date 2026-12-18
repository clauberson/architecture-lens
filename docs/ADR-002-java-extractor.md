# ADR-002: Java extractor — standard-library lexer and header parser

Status: accepted (2026-12-18). Supersedes the line-based heuristic
described in ADR-001's foundation; ADR-001's standard-library decision
stands.

## Context

Extraction needs exactly three things from each `.java` file: the
package declaration, the import declarations (including `static` and
wildcard forms), and the source line of each import as evidence. It must
not run builds or project code, must be deterministic, and must fail
closed: a malformed file must never produce a silently partial
inventory, because boundary rules and cycle detection treat the result
as evidence.

The previous implementation matched `package`/`import` with per-line
regular expressions after blanking comments with another regex. That
misread real code: declaration-looking text inside string literals and
text blocks was reported as imports, a `/*` inside a string started a
phantom comment that could swallow real declarations, multiline
package/import declarations were missed entirely, and malformed files
were silently skipped or partially read.

## Options considered

Facts below were checked on 2026-12-18; anything not verified is marked
as such.

### javalang (pure Python)

- License: MIT. Pure Python, one runtime dependency (`six`).
- Targets the Java 8 language specification
  (https://github.com/c2nes/javalang). Text blocks (Java 15), records
  (16), sealed classes (17) and later syntax are outside its grammar,
  so modern files would fail or misparse — disqualifying for a tool
  whose evidence must cover current code.
- Maintenance appears dormant: the latest release found was 0.13.0
  (2020). Newer forks exist but were not evaluated as a trust decision.

### tree-sitter-java with py-tree-sitter

- License: MIT for both the grammar and the Python bindings.
- Maintained grammar tracking modern Java (exact version ceiling not
  verified), error-tolerant concrete syntax tree with source positions.
- Costs: two third-party packages, compiled native wheels per platform
  (binary supply-chain surface in a security tool that currently ships
  inspectable source only), and the end of the zero-install quick start.
  Error tolerance also needs care: `ERROR` nodes must be detected and
  turned into explicit failures, or malformed files would again yield
  partial evidence.

### JavaParser (JVM)

- License: dual LGPL-3.0-or-later / Apache-2.0, so licensing is not a
  blocker. Actively maintained, with language levels spanning old and
  current Java versions (exact ceiling not pinned here).
- Costs: it is a JVM library. Using it means requiring a JDK/JRE,
  shipping or fetching a jar, and running a subprocess — against this
  project's local, no-subprocess, standard-library foundation
  (ADR-001) and a large operational cost for reading two declaration
  kinds.

### Own lexer + header parser (chosen)

- A small Java lexer in the standard library (comments, string/char
  literals, text blocks, identifiers, numbers, symbols; line tracking
  through all of them) plus a parser for the compilation-unit header:
  optional annotations, optional package declaration, import
  declarations. The rest of the file is lexically validated and
  delimiter-checked, not grammar-parsed.
- License: this project's Apache-2.0; no third-party code, no new
  dependency, no subprocess, no network.
- Java version support: the header grammar and lexical rules are
  version-agnostic for everything the extractor reports; text blocks
  are lexed correctly, and body syntax from newer Java versions does
  not affect extraction because bodies are not grammar-parsed. Module
  imports (`import module ...`, Java 25) are rejected explicitly
  instead of being silently misreported.
- Costs: we own the maintenance, and this is not a full Java parser
  (see limitations). The scope is deliberately the smallest grammar
  that makes package/import evidence trustworthy.

## Decision

Implement the extractor as a standard-library lexer plus header parser
in `architecture_lens.py`, with explicit parse failures: any file that
cannot be lexed (unterminated comment, string, char literal or text
block), has unbalanced delimiters, or has a malformed or misplaced
package/import declaration aborts the whole scan. The CLI reports
`error: parse failure: <path>:<line>: <reason>` and exits `2`, the same
code already used for unreadable trees and invalid rules; no mode
prints a partial report.

## Consequences and limitations

- Declaration-looking text in comments, javadoc, strings, char
  literals, text blocks and annotation arguments is never reported;
  multiline declarations are found, with the import keyword's line as
  evidence.
- Not a full Java parser: type/member grammar, semantic checks
  (duplicate imports, annotation placement rules beyond the header)
  and symbol resolution are out of scope. A syntactically invalid
  method body with balanced delimiters and valid literals can pass.
- Unicode escapes (`\uXXXX`) are not translated before lexing, so a
  declaration spelled with them is a parse failure, not a silent miss.
- Files without a package declaration (default package,
  `module-info.java`) still contribute nothing, but are now lexically
  validated like every other file.
- Revisit trigger: if a future feature needs an AST beyond the header
  (call graph, type hierarchy), re-evaluate tree-sitter-java first,
  with wheel provenance and `ERROR`-node handling as explicit gates.
