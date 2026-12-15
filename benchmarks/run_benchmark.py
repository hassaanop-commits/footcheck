"""Detection and correction accuracy on synthetic statements with injected extraction errors.

    python benchmarks/run_benchmark.py            # 3,000 corrupted + 900 clean tables
    python benchmarks/run_benchmark.py 500        # quicker

Tables: balance sheets and income statements with 1-3 year columns (costs printed negative,
in parentheses or as positives) and regional tables with a Total column. Each corrupted table
gets one error. "detected" = the table is not reported clean. "fixed" = the first suggested
correction is at the corrupted cell and restores the original value exactly. "in suggestions"
also counts the case where the right cell is listed as an equally good alternative.
"""

from __future__ import annotations

import random
import sys
import time
from collections import Counter, defaultdict

from footcheck.engine import analyze
from footcheck.synth import ERRORS, GENERATORS, inject
from footcheck.table import from_rows

KINDS = ERRORS + ("row_shift",)


def make(rng):
    g = rng.choice(list(GENERATORS))
    ncols = rng.choice([1, 2, 3])
    h, rows = GENERATORS[g](rng) if g == "segments" else GENERATORS[g](rng, ncols=ncols)
    return g, h, rows


def main(n: int = 3000) -> None:
    rng = random.Random(2026)
    by_kind: dict[str, Counter] = defaultdict(Counter)
    by_shape: dict[str, Counter] = defaultdict(Counter)
    t0 = time.perf_counter()
    done = 0
    while done < n:
        g, h, rows = make(rng)
        clean = from_rows(h, [r[:] for r in rows])
        kind = KINDS[done % len(KINDS)]
        if kind == "row_shift":
            if len(clean.num_cols) < 2:
                continue
            cand = [r for r in range(len(rows)) if all(rows[r][c].strip() for c in clean.num_cols)]
            r = rng.choice(cand)
            vals = [rows[r][c] for c in clean.num_cols]
            for c, v in zip(clean.num_cols, [""] + vals[:-1]):
                rows[r][c] = v
            target = (r, None)
        else:
            hit = inject(rng, rows, kind, clean.num_cols)
            if hit is None:
                continue
            target = hit[:2]
        done += 1
        res = analyze(from_rows(h, rows))
        shape = f"{'balance sheet' if g == 'balance_sheet' else 'income statement' if g == 'income_statement' else 'region x quarter'}, " \
                f"{len(clean.num_cols) if g != 'segments' else '5'} col"
        for bucket in (by_kind[kind], by_shape[shape]):
            bucket["n"] += 1
            bucket["detected"] += res.status != "pass"
            if kind == "row_shift":
                hit_ok = any(f.kind == "row-shift" and f.row == target[0] for f in res.fixes)
                bucket["fixed"] += hit_ok
                bucket["suggested"] += hit_ok
                continue
            r, c = target
            want = clean.cells[r][c].value
            f = next((f for f in res.fixes if f.kind == "cell"), None)
            if f and (f.row, f.col) == (r, c) and f.value == want:
                bucket["fixed"] += 1
                bucket["suggested"] += 1
            elif f and any((ar, ac) == (r, c) for ar, ac, _, _ in f.alternatives):
                bucket["suggested"] += 1

    clean_runs = flagged = 0
    for g in GENERATORS:
        for _ in range(300):
            h, rows = GENERATORS[g](rng) if g == "segments" else GENERATORS[g](rng, ncols=rng.choice([1, 2, 3]))
            res = analyze(from_rows(h, rows))
            clean_runs += 1
            flagged += res.status != "pass"
    elapsed = time.perf_counter() - t0

    def table(title, groups):
        print(f"\n| {title} | tables | detected | fixed exactly | right cell in suggestions |")
        print("|---|---:|---:|---:|---:|")
        tot = Counter()
        for k, s in groups:
            tot.update(s)
            print(f"| {k} | {s['n']} | {s['detected'] / s['n']:.1%} | {s['fixed'] / s['n']:.1%} | {s['suggested'] / s['n']:.1%} |")
        print(f"| **all** | {tot['n']} | {tot['detected'] / tot['n']:.1%} | {tot['fixed'] / tot['n']:.1%} | {tot['suggested'] / tot['n']:.1%} |")

    print(f"{done} corrupted tables, {clean_runs} clean tables, {elapsed:.1f}s total "
          f"({1000 * elapsed / (done + clean_runs):.1f} ms per table)")
    table("error", [(k, by_kind[k]) for k in KINDS])
    table("table shape", sorted(by_shape.items()))
    print(f"\nClean tables flagged (false alarms): {flagged}/{clean_runs} ({flagged / clean_runs:.1%})")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 3000)
