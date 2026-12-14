"""Shared helpers: SQLFluff T-SQL parser, tree helpers, SQL file reader and the PASS/FAIL/REVIEW report."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from sqlfluff.core import FluffConfig, Lexer, Linter

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ETL_DIR = ROOT / "etl" / "sql"
GO = re.compile(r"(?im)^[ \t]*GO[ \t]*$")
PLACEHOLDER = re.compile(r"\{\{\s*\w+\s*\}\}|\$\(\w+\)")
_CFG = FluffConfig(overrides={"dialect": "tsql", "templater": "raw"}, ignore_local_config=True)
_LINTER, _LEXER = Linter(config=_CFG), Lexer(config=_CFG)


@dataclass
class Report:
    passes: list[str] = field(default_factory=list)
    fails: list[str] = field(default_factory=list)
    review_items: list[str] = field(default_factory=list)
    errors = property(lambda self: len(self.fails))
    reviews = property(lambda self: len(self.review_items))

    def _add(self, bucket: list[str], tag: str, msg: str) -> None:
        """Records a check outcome in its bucket and prints a tagged status line."""
        bucket.append(msg)
        print(f"[{tag}] {msg}")

    def ok(self, msg: str) -> None:
        """Records a passed check."""
        self._add(self.passes, "PASS", msg)

    def fail(self, msg: str) -> None:
        """Records a failed check (blocks exit code 0)."""
        self._add(self.fails, "FAIL", msg)

    def review(self, msg: str) -> None:
        """Flags an item that requires manual human inspection."""
        self._add(self.review_items, "REVIEW", msg)

    def finish(self) -> int:
        """Prints the final FAIL/REVIEW summary and returns exit code 0, 1, or 2."""
        print(f"\nSummary: FAIL={self.errors}, REVIEW={self.reviews}")
        return 1 if self.errors else 2 if self.reviews else 0


@cache
def parse(sql: str):
    """Parses a T-SQL string into a cached SQLFluff syntax tree."""
    return _LINTER.parse_string(sql)


def code_tokens(sql: str):
    """Returns only executable SQL tokens, stripping comments and whitespace."""
    return [s for s in _LEXER.lex(sql)[0] if s.is_code]


@cache
def _norm_text(sql: str) -> tuple[str, ...]:
    """Caches normalized lowercase tokens for a raw SQL string."""
    return tuple(s.raw.strip('[]"').lower() for s in code_tokens(sql))


def norm(x) -> tuple[str, ...]:
    """Normalizes SQL text or an AST node into lowercase, unbracketed tokens."""
    if isinstance(x, str):
        return _norm_text(x)
    return tuple(s.raw.strip('[]"').lower() for s in x.raw_segments if s.is_code)


def nodes(tree, *kinds: str, stop: str | None = None):
    """Yields matching AST nodes below tree, optionally stopping at nested statements."""
    return tree.recursive_crawl(*kinds, no_recursive_seg_type=stop) if tree is not None else iter(())


def child(node, kind: str):
    """Returns the first direct child node of the given AST kind, or None."""
    return node.get_child(kind) if node is not None else None


def name_of(node) -> tuple[str, ...]:
    """Extracts the dot-separated parts of an SQL object name in lowercase."""
    return tuple(w for w in norm(node) if w != ".")


def target(stmt) -> tuple[str, ...]:
    """Resolves the target table written by an INSERT or UPDATE statement."""
    ref = child(stmt, "table_reference")
    if ref is None:
        return ()
    name = name_of(ref)
    if stmt.is_type("update_statement") and len(name) == 1:
        for el in nodes(child(stmt, "from_clause"), "from_expression_element", stop="select_statement"):
            alias = next(nodes(child(el, "alias_expression"), "naked_identifier"), None)
            if alias is not None and alias.raw.lower() == name[0]:
                return name_of(next(nodes(el, "table_reference")))
    return name


@dataclass(frozen=True)
class SqlPart:
    name: str  # file name
    sql: str  # parseable text: GO lines blanked, placeholders replaced
    raw: str = ""  # original text (used by the SQL-injection check)
    origin: str = ""  # e.g. "6 EXEC" for SQL taken out of an EXEC string
    parsed = property(lambda self: parse(self.sql))
    label = property(lambda self: f"{self.name}:{self.origin}" if self.origin else self.name)


def read_part(path: Path) -> SqlPart:
    """Reads a SQL file and neutralizes GO lines and template placeholders for parsing."""
    raw = path.read_text(encoding="utf-8-sig")
    return SqlPart(path.name, PLACEHOLDER.sub("0", GO.sub(lambda m: " " * len(m[0]), raw)), raw)


def load_parts(etl_dir: Path, report: Report) -> list[SqlPart]:
    """Loads all ETL SQL scripts, extracts static EXEC strings, and flags runtime EXEC as REVIEW."""
    parts = []
    for path in sorted(etl_dir.glob("*.sql")):
        part = read_part(path)
        parts.append(part)
        toks = code_tokens(part.sql)
        for i, tok in enumerate(toks[:-1]):
            if tok.raw.lower() not in ("exec", "execute"):
                continue
            line, nxt = tok.pos_marker.working_line_no, [t.raw for t in toks[i + 1 : i + 4]]
            if len(nxt) == 3 and nxt[0] == "(" and nxt[2] == ")" and nxt[1].upper().startswith(("'", "N'")):
                inner = nxt[1][nxt[1].index("'") + 1 : -1].replace("''", "'")
                parts.append(SqlPart(part.name, inner, origin=f"{line} EXEC"))
            else:
                report.review(f"{part.name}:{line} EXEC — SQL text is built at run time; check it by hand.")
    return parts
