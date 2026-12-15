"""Terminal, Markdown and JSON views of an analysis."""

from __future__ import annotations

from .engine import Result


def _cell(res: Result, r: int, c: int) -> str:
    return f"{res.table.label(r)} / {res.table.col_name(c)}"


def summary_line(res: Result) -> str:
    t = res.table
    ver = len(res.verified_cells())
    num = res.numeric_cells()
    badge = {"pass": "PASS", "fail": "FAIL", "warn": "WARN", "nothing-to-check": "----"}[res.status]
    parts = [f"{badge}  {t.name}: {len(res.relations)} totals found, {len(res.checks)} checks, "
             f"{ver}/{num} numbers verified"]
    if res.failing:
        parts.append(f"{len(res.failing)} broken")
    if res.rounding_diffs:
        parts.append(f"{len(res.rounding_diffs)} off by rounding")
    if res.unverified_totals:
        parts.append(f"{len(res.unverified_totals)} unverified totals")
    return ", ".join(parts)


def to_terminal(res: Result, verbose: bool = False) -> str:
    t = res.table
    lines = [summary_line(res)]
    if verbose:
        for rel in res.relations:
            lines.append(f"    {'~' if rel.inferred else '='} {rel.describe(t)}")
    for f in res.fixes:
        if f.kind == "row-shift":
            lines.append(f"  ✗ row '{t.label(f.row)}': {f.reason}")
            lines.append(f"      as extracted: {f.found}    likely: {f.suggested}")
            continue
        lines.append(f"  ✗ {_cell(res, f.row, f.col)}: {f.found or '(blank)'} → {f.suggested}   [{f.reason}]"
                     + (f"  fixes {f.explains} checks" if f.explains > 1 else ""))
        for r, c, sug, why in f.alternatives:
            lines.append(f"      or {_cell(res, r, c)} → {sug}   [{why}]")
    for ch in res.unexplained:
        rel = res.relations[ch.rel]
        lines.append(f"  ✗ {rel.describe(t)} fails at {t.col_name(ch.at) if rel.axis == 'row' else t.label(ch.at)}: "
                     f"components sum to {ch.expected:,.10g}, total is {ch.actual:,.10g} (no single-cell explanation)")
    for ch in res.rounding_diffs:
        rel = res.relations[ch.rel]
        where = t.col_name(ch.at) if rel.axis == "row" else t.label(ch.at)
        lines.append(f"  ~ {t.label(rel.total) if rel.axis == 'row' else t.col_name(rel.total)} at {where}: "
                     f"off by {ch.actual - ch.expected:+,.10g} (rounding? use --strict to treat as an error)")
    for r in res.unverified_totals:
        lines.append(f"  ? '{t.label(r)}' looks like a total but no combination of the rows above adds up to it"
                     if any(t.value(r, c) is not None for c in t.num_cols)
                     else f"  ? '{t.label(r)}' looks like a total but has no value")
    return "\n".join(lines)


def to_dict(res: Result) -> dict:
    t = res.table
    return {
        "table": t.name,
        "status": res.status,
        "numbers": res.numeric_cells(),
        "verified_numbers": len(res.verified_cells()),
        "relations": [{"axis": r.axis, "formula": r.describe(t), "inferred": r.inferred,
                       "total": r.total, "terms": [[i, s] for i, s in r.terms]} for r in res.relations],
        "checks": {"total": len(res.checks), "passed": sum(c.ok for c in res.checks),
                   "broken": len(res.failing), "rounding": len(res.rounding_diffs)},
        "fixes": [{"row": f.row, "col": f.col, "label": t.label(f.row), "column": t.col_name(f.col),
                   "kind": f.kind, "found": f.found, "suggested": f.suggested, "reason": f.reason,
                   "plausibility": round(f.plausibility, 2), "explains_checks": f.explains,
                   "alternatives": [{"row": r, "col": c, "suggested": s, "reason": w} for r, c, s, w in f.alternatives]}
                  for f in res.fixes],
        "unexplained": [{"formula": res.relations[c.rel].describe(t), "at": c.at,
                         "expected": c.expected, "actual": c.actual} for c in res.unexplained],
        "unverified_totals": [{"row": r, "label": t.label(r)} for r in res.unverified_totals],
    }


def to_markdown(results: list[Result]) -> str:
    out = ["# footcheck report", ""]
    out += ["| table | status | totals found | numbers verified | broken | suggested fixes |",
            "|---|---|---:|---:|---:|---:|"]
    for res in results:
        out.append(f"| `{res.table.name}` | {res.status} | {len(res.relations)} | "
                   f"{len(res.verified_cells())}/{res.numeric_cells()} | {len(res.failing)} | {len(res.fixes)} |")
    for res in results:
        t = res.table
        out += ["", f"## `{t.name}`", "", "**Structure found**", ""]
        out += [f"- {'(inferred) ' if r.inferred else ''}{r.describe(t)}" for r in res.relations] or ["- none"]
        if res.fixes:
            out += ["", "**Suggested corrections**", "", "| cell | extracted | suggested | why | resolves |",
                    "|---|---:|---:|---|---:|"]
            for f in res.fixes:
                cell = f"row *{t.label(f.row)}*" if f.kind == "row-shift" else f"{t.label(f.row)} / {t.col_name(f.col)}"
                out.append(f"| {cell} | {f.found or '(blank)'} | {f.suggested} | {f.reason} | {f.explains} |")
                for r, c, s, w in f.alternatives:
                    out.append(f"| *or* {t.label(r)} / {t.col_name(c)} | {t.rows[r][c] or '(blank)'} | {s} | {w} | {f.explains} |")
        if res.rounding_diffs:
            out += ["", f"{len(res.rounding_diffs)} check(s) differ by rounding only."]
        if res.unverified_totals:
            out += ["", "**Unverified totals:** " + ", ".join(f"*{t.label(r)}*" for r in res.unverified_totals)]
    return "\n".join(out) + "\n"
