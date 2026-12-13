"""Shared T-SQL AST parser (SQLFluff), scope helpers, dynamic SQL extractor, and reporter."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from sqlfluff.core import FluffConfig, Lexer, Linter

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ETL_DIR = ROOT / "etl" / "sql"

CONFIG = FluffConfig(overrides={"dialect": "tsql", "templater": "raw"}, ignore_local_config=True)
LINTER = Linter(config=CONFIG)
LEXER = Lexer(config=CONFIG)

TEMPLATE_DEFAULTS = {
    "etl_date": "2025-12-31",
    "scd_date": "2026-01-01",
    "run_id": "00000000-0000-0000-0000-000000000000",
    "max_rejects": "0",
}


@dataclass
class Report:
    passes: list[str] = field(default_factory=list)
    fails: list[str] = field(default_factory=list)
    review_items: list[str] = field(default_factory=list)

    @property
    def errors(self) -> int:
        return len(self.fails)

    @property
    def reviews(self) -> int:
        return len(self.review_items)

    def ok(self, msg: str) -> None:
        self.passes.append(msg)
        print(f"[PASS] {msg}")

    def fail(self, msg: str) -> None:
        self.fails.append(msg)
        print(f"[FAIL] {msg}")

    def review(self, msg: str) -> None:
        self.review_items.append(msg)
        print(f"[REVIEW] {msg}")

    def finish(self) -> int:
        print(f"\nSummary: FAIL={self.errors}, REVIEW={self.reviews}")
        return 1 if self.errors else (2 if self.reviews else 0)


@cache
def parse(sql: str):
    return LINTER.parse_string(sql)


@cache
def tokens(sql: str):
    segs, _ = LEXER.lex(sql)
    return tuple(s for s in segs if s.is_code)


def ident(text: str) -> str:
    return text.strip('[]"').lower()


def norm(sql_or_node) -> tuple[str, ...]:
    segs = tokens(sql_or_node) if isinstance(sql_or_node, str) else sql_or_node.raw_segments
    return tuple(ident(s.raw) for s in segs if s.is_code)


def nodes(tree, *kinds: str):
    if tree is not None:
        yield from tree.recursive_crawl(*kinds)


def child(node, kind: str):
    return node.get_child(kind) if node is not None else None


def obj_name(node) -> tuple[str, ...]:
    return tuple(w for w in norm(node) if w != ".")


def in_scope(node, *kinds: str):
    for item in node.segments:
        if item.is_type("select_statement", "update_statement", "insert_statement"):
            continue
        if item.is_type(*kinds):
            yield item
        yield from in_scope(item, *kinds)


def aliases(query) -> dict[str, tuple[str, ...]]:
    from_clause = child(query, "from_clause")
    if from_clause is None:
        return {}
    out: dict[str, tuple[str, ...]] = {}
    for elem in in_scope(from_clause, "from_expression_element"):
        tbl = child(child(elem, "table_expression"), "table_reference")
        if tbl is None or child(tbl, "datatype_method"):
            continue
        name = obj_name(tbl)
        alias_node = child(elem, "alias_expression")
        alias_id = next(nodes(alias_node, "naked_identifier", "quoted_identifier"), None)
        out[ident(alias_id.raw) if alias_id else name[-1]] = name
    return out


def target(stmt) -> tuple[str, ...]:
    tbl = child(stmt, "table_reference")
    if tbl is None:
        return ()
    name = obj_name(tbl)
    if stmt.is_type("update_statement") and len(name) == 1:
        return aliases(stmt).get(name[0], name)
    return name


@dataclass(frozen=True)
class SqlPart:
    name: str
    sql: str
    raw_sql: str = ""
    origin: str = ""

    @property
    def parsed(self):
        return parse(self.sql)

    @property
    def label(self) -> str:
        return f"{self.name}:{self.origin}" if self.origin else self.name


def read_sql_part(path: Path) -> SqlPart:
    raw = path.read_text(encoding="utf-8-sig")
    cleaned = re.sub(r"(?im)^[ \t]*(?:GO|:on\s+error\s+exit)[ \t]*$", lambda m: " " * len(m[0]), raw)
    cleaned = re.sub(
        r"\{\{\s*(\w+)\s*\}\}|\$\((\w+)\)",
        lambda m: TEMPLATE_DEFAULTS.get((m.group(1) or m.group(2)).lower(), "placeholder"),
        cleaned,
    )
    return SqlPart(name=path.name, sql=cleaned, raw_sql=raw)


def load_parts(etl_dir: Path, report: Report, review_dynamic: bool = True) -> list[SqlPart]:
    parts: list[SqlPart] = []
    for path in sorted(etl_dir.glob("*.sql")):
        part = read_sql_part(path)
        parts.append(part)
        toks = tokens(part.sql)
        words = [t.raw.lower() for t in toks]
        for idx, word in enumerate(words):
            if word not in ("exec", "execute") or idx + 1 >= len(words):
                continue
            nxt = words[idx + 1 : idx + 5]
            line = toks[idx].pos_marker.working_line_no
            if nxt[0] == "(" and len(nxt) >= 3 and nxt[2] == ")" and toks[idx + 2].raw.upper().startswith(("'", "N'")):
                lit = toks[idx + 2].raw
                inner = lit[lit.index("'") + 1 : -1].replace("''", "'")
                parts.append(SqlPart(name=part.name, sql=inner, raw_sql=inner, origin=f"{line} EXEC"))
            elif nxt[0] == "(" or nxt[0] == "sp_executesql" or nxt[:3] == ["sys", ".", "sp_executesql"]:
                if review_dynamic:
                    report.review(f"{part.name}:{line} EXEC — dynamic SQL depends on runtime state.")
    return parts
