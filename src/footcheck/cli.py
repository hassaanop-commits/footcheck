"""``footcheck check | fix | demo``."""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import tempfile

from . import __version__
from .engine import analyze
from .report import to_dict, to_markdown, to_terminal
from .table import Table, from_rows, load


def _analyze_files(args):
    results = []
    for path in args.files:
        for t in load(path, decimal_comma=args.decimal_comma, header=not args.no_header):
            results.append(analyze(t, abs_tol=args.tolerance, strict=args.strict))
    return results


def cmd_check(args) -> int:
    results = _analyze_files(args)
    for res in results:
        print(to_terminal(res, verbose=args.verbose))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump([to_dict(r) for r in results], fh, ensure_ascii=False, indent=2)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write(to_markdown(results))
    if any(r.status == "fail" for r in results):
        return 2
    if args.fail_on_warn and any(r.status == "warn" for r in results):
        return 1
    return 0


def _apply(t: Table, res) -> list[list[str]]:
    rows = [r[:] for r in t.rows]
    for f in res.fixes:
        if f.kind == "row-shift":
            vals = f.suggested.split(" | ")
            for c, v in zip(t.num_cols, vals):
                rows[f.row][c] = "" if v in ("∅", "?") else v
        else:
            rows[f.row][f.col] = f.suggested
    return rows


def cmd_fix(args) -> int:
    results = _analyze_files(args)
    if len(results) != 1:
        sys.exit("fix takes one table (one CSV/TSV/Markdown file or a JSON file with one table)")
    res = results[0]
    print(to_terminal(res))
    rows = _apply(res.table, res)
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if any(h.strip() for h in res.table.header):
            w.writerow(res.table.header)
        w.writerows(rows)
    after = analyze(from_rows(res.table.header, rows, res.table.name, res.table.decimal_comma), strict=args.strict)
    print(f"\nwrote {args.out}: {len(res.fixes)} correction(s); re-check: {after.status}")
    return 0 if after.status in ("pass", "warn") else 2


def cmd_demo(args) -> int:
    from .synth import balance_sheet, inject

    rng = random.Random(args.seed)
    header, rows = balance_sheet(rng, ncols=2)
    t0 = from_rows(header, rows)
    injected = []
    for kind in ("digit_swap", "ocr_digit", "digit_drop"):
        hit = inject(rng, rows, kind, t0.num_cols)
        if hit:
            injected.append((kind, *hit))
    path = os.path.join(tempfile.gettempdir(), "footcheck_demo.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([header] + rows)
    print(f"wrote {path} with {len(injected)} injected extraction errors:")
    for kind, r, c, old in injected:
        print(f"  {kind:>10}: {rows[r][0]} / {header[c]}  {old} -> {rows[r][c]}")
    print()
    print(to_terminal(analyze(from_rows(header, rows, "footcheck_demo.csv")), verbose=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="footcheck", description="Check extracted tables against their own totals.")
    ap.add_argument("--version", action="version", version=f"footcheck {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("files", nargs="+", help="CSV, TSV, Markdown or JSON tables")
        p.add_argument("--decimal-comma", action="store_true", default=None,
                       help="numbers are written 1.234,56 (detected automatically if omitted)")
        p.add_argument("--no-header", action="store_true", help="first row is data, not a header")
        p.add_argument("--tolerance", type=float, default=0.0, help="absolute tolerance for a total to count as matching")
        p.add_argument("--strict", action="store_true", help="treat rounding-sized differences as errors")

    p = sub.add_parser("check", help="find totals, verify them and suggest corrections")
    common(p)
    p.add_argument("-v", "--verbose", action="store_true", help="also print the structure that was found")
    p.add_argument("--json", help="write a JSON report")
    p.add_argument("--md", help="write a Markdown report")
    p.add_argument("--fail-on-warn", action="store_true", help="exit 1 on warnings (rounding, unverified totals)")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("fix", help="apply the suggested corrections and write a CSV")
    common(p)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_fix)

    p = sub.add_parser("demo", help="corrupt a synthetic balance sheet and check it")
    p.add_argument("--seed", type=int, default=11)
    p.set_defaults(func=cmd_demo)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"footcheck: error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
