"""Tables as extracted: CSV/TSV, Markdown pipe tables, or JSON (list of rows or records)."""

from __future__ import annotations

import csv
import io
import json
import os
from dataclasses import dataclass, field

from .numbers import Num, detect_decimal_comma, parse


@dataclass
class Table:
    header: list[str]
    rows: list[list[str]]  # raw cell text, rectangular
    label_col: int | None
    num_cols: list[int]  # columns treated as numeric
    cells: list[list[Num]] = field(default_factory=list)  # parsed, same shape as rows
    decimal_comma: bool = False
    name: str = "table"

    @property
    def n_rows(self) -> int:
        return len(self.rows)

    def label(self, r: int) -> str:
        if self.label_col is None:
            return f"row {r}"
        return self.rows[r][self.label_col].strip() or f"row {r}"

    def col_name(self, c: int) -> str:
        h = self.header[c].strip() if c < len(self.header) else ""
        return h or f"col {c}"

    def value(self, r: int, c: int) -> float | None:
        return self.cells[r][c].value


def _rectangular(rows: list[list[str]]) -> list[list[str]]:
    w = max((len(r) for r in rows), default=0)
    return [[("" if x is None else str(x)) for x in r] + [""] * (w - len(r)) for r in rows]


def from_rows(header: list[str], rows: list[list], name: str = "table",
              decimal_comma: bool | None = None, label_col: int | None = None) -> Table:
    rows = _rectangular([list(map(lambda x: "" if x is None else str(x), r)) for r in rows])
    width = max(len(header), len(rows[0]) if rows else 0)
    header = list(header) + [""] * (width - len(header))
    rows = [r + [""] * (width - len(r)) for r in rows]
    flat = [c for r in rows for c in r]
    dc = detect_decimal_comma(flat) if decimal_comma is None else decimal_comma
    parsed = [[parse(c, dc) for c in r] for r in rows]
    num_cols = []
    for c in range(width):
        filled = [parsed[r][c] for r in range(len(rows)) if rows[r][c].strip()]
        if filled and sum(n.is_number for n in filled) / len(filled) >= 0.6:
            num_cols.append(c)
    if label_col is None:
        text_cols = [c for c in range(width) if c not in num_cols]
        label_col = text_cols[0] if text_cols else None
    num_cols = [c for c in num_cols if c != label_col]
    return Table(header=header, rows=rows, label_col=label_col, num_cols=num_cols,
                 cells=parsed, decimal_comma=dc, name=name)


def _markdown(text: str) -> tuple[list[str], list[list[str]]]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("|")]
    out = []
    for ln in lines:
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if all(set(c) <= set(":- ") and c for c in cells):
            continue  # separator row
        out.append(cells)
    if not out:
        raise ValueError("no Markdown table found")
    return out[0], out[1:]


def load(path: str, decimal_comma: bool | None = None, header: bool = True) -> list[Table]:
    """Load one file. JSON may hold several tables (a list of {"header", "rows"} objects)."""
    name = os.path.basename(path)
    with open(path, encoding="utf-8-sig") as fh:
        text = fh.read()
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        data = json.loads(text)
        items = data if isinstance(data, list) and data and isinstance(data[0], dict) and "rows" in data[0] else [data]
        tables = []
        for k, item in enumerate(items):
            tname = f"{name}#{item.get('name', k)}" if isinstance(item, dict) and len(items) > 1 else name
            if isinstance(item, dict) and "rows" in item:
                rows = item["rows"]
                if rows and isinstance(rows[0], dict):
                    hdr = list(rows[0].keys())
                    rows = [[r.get(h) for h in hdr] for r in rows]
                else:
                    hdr = item.get("header") or [""] * len(rows[0])
                tables.append(from_rows(hdr, rows, tname, decimal_comma))
            elif isinstance(item, list) and item and isinstance(item[0], dict):
                hdr = list(item[0].keys())
                tables.append(from_rows(hdr, [[r.get(h) for h in hdr] for r in item], tname, decimal_comma))
            elif isinstance(item, list):
                tables.append(from_rows(item[0] if header else [], item[1:] if header else item, tname, decimal_comma))
            else:
                raise ValueError("JSON must be a list of rows, a list of records, or {header, rows}")
        return tables
    if ext in (".md", ".markdown") or text.lstrip().startswith("|"):
        hdr, rows = _markdown(text)
        return [from_rows(hdr, rows, name, decimal_comma)]
    dialect = "excel-tab" if ext == ".tsv" or ("\t" in text.splitlines()[0] if text else False) else "excel"
    rows = list(csv.reader(io.StringIO(text), dialect=dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise ValueError(f"{path}: empty")
    return [from_rows(rows[0] if header else [], rows[1:] if header else rows, name, decimal_comma)]
