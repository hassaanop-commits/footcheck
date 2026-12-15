"""Discover which rows/columns are totals of which, check them, and localize broken cells.

Row relations are found top-down with a stack of "open" rows: a row is a total if the
last *j* open rows (optionally with signs, for short spans) add up to it. Accepted
components are closed and the total takes their place, so the next level up
(``Total assets = Total current + Total non-current``) is found the same way.
Column relations (a "Total" or "Change" column) are found by testing contiguous runs of
neighbouring numeric columns across all rows.

Every relation is checked in every column (or row) where it applies. A relation that holds
in some places and fails in others points at the failing cells; cells that appear in
several failing checks (a subtotal row and its grand total, or a row total and a column
total) are pinpointed exactly.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

from .numbers import Num, explain_edit, format_like
from .table import Table

TOTAL_WORDS = re.compile(
    r"\b(total|totals|subtotal|sub-total|sum|grand|net (?:income|profit|loss|assets|cash|revenue|sales)|"
    r"gross (?:profit|margin|loss)|(?:operating|net) (?:profit|loss|income)|profit|loss for|"
    r"(?:profit|loss|earnings|income) (?:before|after|for)|ebitda|ebit|surplus|deficit)\b",
    re.IGNORECASE,
)
DEDUCTION = re.compile(
    r"\b(cost|costs|expense|expenses|tax|taxation|depreciation|amorti[sz]ation|impairment|less|minus|"
    r"deduct\w*|dividends?|discounts?|returns|allowance|provision|treasury|withdrawals?|purchases?|"
    r"payments?|repayments?|write-?offs?|losses|loss on|finance charges?|interest paid|outflows?)\b",
    re.IGNORECASE,
)
MAX_SPAN = 14
SIGNED_SPAN = 4  # spans up to this length also try minus signs (costs shown as positives)


@dataclass
class Relation:
    axis: str  # "row": a total row over component rows; "col": a total column over component columns
    total: int
    terms: list[tuple[int, int]]  # (index, sign)
    inferred: bool = False  # found only by allowing one corrected cell

    def describe(self, t: Table) -> str:
        name = t.label if self.axis == "row" else t.col_name
        parts = []
        for k, (i, s) in enumerate(self.terms):
            op = ("" if k == 0 else " + ") if s > 0 else (" − " if k else "−")
            parts.append(f"{op}{name(i)}")
        return f"{name(self.total)} = {''.join(parts)}"

    def cells(self, at: int) -> list[tuple[int, int]]:
        """Cells of this relation in column/row ``at`` (total first)."""
        if self.axis == "row":
            return [(self.total, at)] + [(i, at) for i, _ in self.terms]
        return [(at, self.total)] + [(at, i) for i, _ in self.terms]


@dataclass
class Check:
    rel: int  # index into relations
    at: int  # column (row relations) or row (column relations)
    ok: bool
    expected: float  # sum of terms
    actual: float  # printed total
    tol: float
    rounding: bool = False  # off by no more than rounding of the printed figures


@dataclass
class Fix:
    row: int
    col: int
    found: str  # as extracted
    suggested: str  # formatted like the original
    value: float
    reason: str
    plausibility: float
    explains: int  # failing checks this single change resolves
    alternatives: list[tuple[int, int, str, str]] = field(default_factory=list)  # (row, col, suggested, reason)
    kind: str = "cell"  # "cell" or "row-shift"


@dataclass
class Result:
    table: Table
    relations: list[Relation]
    checks: list[Check]
    fixes: list[Fix]
    unexplained: list[Check]
    unverified_totals: list[int]

    strict: bool = False

    @property
    def failing(self) -> list[Check]:
        return [c for c in self.checks if is_failure(c, self.strict)]

    @property
    def rounding_diffs(self) -> list[Check]:
        return [] if self.strict else [c for c in self.checks if c.rounding]

    def verified_cells(self) -> set[tuple[int, int]]:
        out = set()
        for ch in self.checks:
            if ch.ok:
                out.update(self.relations[ch.rel].cells(ch.at))
        return out

    def numeric_cells(self) -> int:
        t = self.table
        return sum(1 for r in range(t.n_rows) for c in t.num_cols if t.value(r, c) is not None)

    @property
    def status(self) -> str:
        if self.failing or self.unverified_totals or self.rounding_diffs:
            return "fail" if self.failing else "warn"
        return "pass" if self.checks else "nothing-to-check"


# ---------------------------------------------------------------------------- helpers

def is_failure(c: Check, strict: bool = False) -> bool:
    """Exact mismatch. Rounding-sized differences count only in strict mode."""
    return not c.ok and (strict or not c.rounding)


def _val(grid: list[list[Num]], r: int, c: int) -> float | None:
    return grid[r][c].value


def _eval(grid, rel: Relation, at: int, abs_tol: float, rounding: bool = False):
    cells = rel.cells(at)
    if any(grid[r][c].unknown for r, c in cells):
        return None
    tot = _val(grid, *cells[0])
    terms = [_val(grid, *rc) for rc in cells[1:]]
    if all(v is None for v in terms):
        return None
    s = sum(sign * (v or 0.0) for (_, sign), v in zip(rel.terms, terms))
    if tot is None:
        # a blank total next to filled components: the extraction dropped it (unless all are zero)
        if sum(1 for v in terms if v) < 2:
            return None
        tot = float("nan")
    dec = max(grid[r][c].decimals for r, c in cells if grid[r][c].value is not None)
    unit = 10 ** -dec
    tol = max(abs_tol, (0.5 * unit * len(cells) if rounding else 1e-6 * unit))
    return s, tot, tol, sum(1 for v in terms if v)


def _score(grid, rel: Relation, ats: list[int], abs_tol: float):
    m = f = strong = 0
    for at in ats:
        e = _eval(grid, rel, at, abs_tol, rounding=True)
        if e is None:
            continue
        s, tot, tol, nonzero = e
        if abs(s - tot) <= tol:
            m += 1
            if nonzero >= 2 and tot != 0:
                strong += 1
        else:
            f += 1
    return m, f, strong


def _has_numbers(t: Table, r: int) -> bool:
    return any(t.value(r, c) is not None for c in t.num_cols)


def _sign_patterns(j: int):
    yield (1,) * j
    if j <= SIGNED_SPAN:
        for rest in itertools.product((1, -1), repeat=j - 1):
            if -1 in rest:
                yield (1,) + rest


def _canonical_signs(grid, rel: Relation, cols: list[int]) -> Relation:
    """Undo a sign pattern that only fits because a minus sign was lost.

    If, in one block, some components are printed negative and added while others are
    printed positive and subtracted, the table mixes two conventions; the subtracted
    positives are far more likely to be costs whose parentheses or minus sign were dropped.
    The relation is restored to all-plus so those cells fail and get flagged.
    """
    if all(s > 0 for _, s in rel.terms):
        return rel

    def printed_negative(i):
        vals = [grid[i][c].value for c in cols if grid[i][c].value]
        return bool(vals) and all(v < 0 for v in vals)

    def printed_positive(i):
        vals = [grid[i][c].value for c in cols if grid[i][c].value]
        return bool(vals) and all(v > 0 for v in vals)

    tail = rel.terms[1:]
    neg_added = [i for i, s in tail if s > 0 and printed_negative(i)]
    pos_subtracted = [i for i, s in rel.terms if s < 0 and printed_positive(i)]
    if neg_added and pos_subtracted and len(neg_added) >= len(pos_subtracted):
        return Relation(rel.axis, rel.total, [(i, 1) for i, _ in rel.terms], rel.inferred)
    return rel


def _table_sign_convention(t: Table, rels: list[Relation]) -> list[Relation]:
    """Use the whole table's sign convention to resolve single-column ambiguity.

    With one numeric column, "Gross profit = Revenue - Cost of sales" fits a table that prints
    costs as positives *and* a table that prints them negative but lost one minus sign. If the
    rest of the table adds negative-printed costs, a block that subtracts a positive one is the
    odd one out. Subtraction is also only accepted for rows labelled like a deduction, unless
    the table demonstrably prints costs as positives.
    """
    grid, cols = t.cells, t.num_cols

    def printed(i):
        vals = [grid[i][c].value for c in cols if grid[i][c].value]
        return 1 if vals and all(v > 0 for v in vals) else -1 if vals and all(v < 0 for v in vals) else 0

    neg_added = sum(1 for r in rels for i, sg in r.terms[1:] if sg > 0 and printed(i) < 0)
    pos_ded = sum(1 for r in rels for i, sg in r.terms if sg < 0 and printed(i) > 0
                  and t.label_col is not None and DEDUCTION.search(t.label(i)))
    out = []
    for r in rels:
        subtracted = [i for i, sg in r.terms if sg < 0]
        if not subtracted:
            out.append(r)
            continue
        odd_block = neg_added >= 2 and neg_added > 2 * pos_ded
        unlabeled = t.label_col is not None and pos_ded == 0 and not all(DEDUCTION.search(t.label(i)) for i in subtracted)
        if odd_block or unlabeled:
            out.append(Relation(r.axis, r.total, [(i, 1) for i, _ in r.terms], r.inferred))
        else:
            out.append(r)
    return out


# ------------------------------------------------------------------------- discovery

def discover(t: Table, abs_tol: float = 0.0) -> list[Relation]:
    grid = t.cells
    rels: list[Relation] = []
    open_rows: list[int] = []
    totals: set[int] = set()
    headings = [r for r in range(t.n_rows) if not _has_numbers(t, r)]
    for r in range(t.n_rows):
        if not _has_numbers(t, r):
            continue
        best = None
        for j in range(2, min(len(open_rows), MAX_SPAN) + 1):
            span = open_rows[-j:]
            # a span that crosses a section heading may only combine earlier totals
            # (Total assets = Total current + Total non-current), never loose detail rows
            if any(span[0] < h < r for h in headings) and not all(x in totals for x in span):
                continue
            for signs in _sign_patterns(j):
                rel = Relation("row", r, list(zip(span, signs)))
                m, f, strong = _score(grid, rel, t.num_cols, abs_tol)
                if strong == 0 or m < f:
                    continue
                key = (m - f, m, signs == (1,) * j, j)
                if best is None or key > best[0]:
                    best = (key, rel)
        if best:
            rel = _canonical_signs(grid, best[1], t.num_cols)
            rels.append(rel)
            totals.add(r)
            used = {i for i, _ in rel.terms}
            open_rows = [x for x in open_rows if x not in used]
        open_rows.append(r)

    rels = _table_sign_convention(t, rels)

    # column totals / differences over neighbouring numeric columns
    cols = t.num_cols
    rows = list(range(t.n_rows))
    for k, tc in enumerate(cols):
        best = None
        spans = [cols[k - j:k] for j in range(2, k + 1)] + [cols[k + 1:k + 1 + j] for j in range(2, len(cols) - k)]
        for span in spans:
            for signs in _sign_patterns(len(span)) if len(span) == 2 else [(1,) * len(span)]:
                rel = Relation("col", tc, list(zip(span, signs)))
                m, f, strong = _score(grid, rel, rows, abs_tol)
                if strong < 2 or m < 3 or m < 3 * f:
                    continue
                key = (m - f, m, len(span))
                if best is None or key > best[0]:
                    best = (key, rel)
        if best:
            rels.append(best[1])
    return rels


def run_checks(t: Table, rels: list[Relation], grid=None, abs_tol: float = 0.0) -> list[Check]:
    grid = grid or t.cells
    checks = []
    for i, rel in enumerate(rels):
        ats = t.num_cols if rel.axis == "row" else range(t.n_rows)
        for at in ats:
            e = _eval(grid, rel, at, abs_tol)
            if e is None:
                continue
            s, tot, tol, _ = e
            ok = abs(s - tot) <= tol
            rtol = _eval(grid, rel, at, abs_tol, rounding=True)[2]
            checks.append(Check(i, at, ok, s, tot, tol, rounding=(not ok and abs(s - tot) <= rtol)))
    return checks


# ---------------------------------------------------------------------- localization

def _required(grid, rel: Relation, at: int, cell: tuple[int, int]) -> float | None:
    cells = rel.cells(at)
    vals = {rc: (_val(grid, *rc) or 0.0) for rc in cells}
    if cell == cells[0]:
        return sum(sign * vals[rc] for (_, sign), rc in zip(rel.terms, cells[1:]))
    for (_, sign), rc in zip(rel.terms, cells[1:]):
        if rc == cell:
            others = sum(sg * vals[x] for (_, sg), x in zip(rel.terms, cells[1:]) if x != cell)
            return (vals[cells[0]] - others) * sign
    return None


def _with(grid, changes: dict[tuple[int, int], Num]):
    g = [row[:] for row in grid]
    for (r, c), n in changes.items():
        g[r][c] = n
    return g


def localize(t: Table, rels: list[Relation], abs_tol: float = 0.0, max_fixes: int = 12,
             strict: bool = False) -> tuple[list[Fix], list[Check]]:
    grid = [row[:] for row in t.cells]
    fixes: list[Fix] = []
    for _ in range(max_fixes):
        checks = run_checks(t, rels, grid, abs_tol)
        failing = [c for c in checks if is_failure(c, strict)]
        if not failing:
            return fixes, []
        by_cell: dict[tuple[int, int], list[Check]] = {}
        for ch in checks:
            for rc in rels[ch.rel].cells(ch.at):
                by_cell.setdefault(rc, []).append(ch)

        # whole-row shift (a value slid into the neighbouring column)
        shift = _try_row_shift(t, rels, grid, failing, abs_tol, strict)
        if shift:
            fixes.append(shift[0])
            grid = shift[1]
            continue

        cands = []
        for rc in {rc for ch in failing for rc in rels[ch.rel].cells(ch.at)}:
            mine = by_cell.get(rc, [])
            fail_here = [c for c in mine if is_failure(c, strict)]
            need = [_required(grid, rels[c.rel], c.at, rc) for c in fail_here]
            need = [v for v in need if v is not None]
            if not need:
                continue
            v = need[0]
            tol = max(_eval(grid, rels[c.rel], c.at, abs_tol, rounding=True)[2] for c in fail_here)
            agree = sum(1 for x in need if abs(x - v) <= tol)
            old = grid[rc[0]][rc[1]]
            newnum = Num(round(v, old.decimals), old.decimals, format_like(v, old, t.decimal_comma))
            trial = _with(grid, {rc: newnum})
            broken = sum(1 for c in mine if c.ok and not _check_ok(trial, rels[c.rel], c.at, abs_tol))
            if broken:
                continue
            reason, plaus = explain_edit(old, round(v, old.decimals))
            solved = frozenset((c.rel, c.at) for c, x in zip(fail_here, need) if abs(x - v) <= tol)
            cands.append((agree, plaus, rc, newnum, reason, solved))
        if not cands:
            break
        cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
        agree, plaus, rc, newnum, reason, solved = cands[0]
        # alternatives: other single cells that resolve exactly the same broken checks
        alts = [(c[2][0], c[2][1], c[3].raw, c[4]) for c in cands[1:]
                if c[5] == solved and c[1] >= plaus - 0.2][:3]
        old = grid[rc[0]][rc[1]]
        fixes.append(Fix(rc[0], rc[1], old.raw, newnum.raw, newnum.value, reason, plaus, agree, alts))
        grid = _with(grid, {rc: newnum})
    checks = run_checks(t, rels, grid, abs_tol)
    return fixes, [c for c in checks if is_failure(c, strict)]


def _check_ok(grid, rel, at, abs_tol) -> bool:
    e = _eval(grid, rel, at, abs_tol)
    return e is None or abs(e[0] - e[1]) <= e[2]


def _try_row_shift(t, rels, grid, failing, abs_tol, strict=False):
    """A whole row whose values slid one column (a merged or split cell in the PDF)."""
    rows = {}
    for ch in failing:
        for r, _ in rels[ch.rel].cells(ch.at):
            rows[r] = rows.get(r, 0) + 1
    cols = t.num_cols
    if len(cols) < 2:
        return None
    before = sum(1 for c in run_checks(t, rels, grid, abs_tol) if is_failure(c, strict))
    for r, n in sorted(rows.items(), key=lambda kv: -kv[1]):
        if n < 2:
            continue
        for d in (1, -1):  # d=1: values belong one column to the left
            new = {}
            for k, c in enumerate(cols):
                src = k + d
                new[(r, c)] = grid[r][cols[src]] if 0 <= src < len(cols) else Num(None, unknown=True)
            trial = _with(grid, new)
            after = sum(1 for c in run_checks(t, rels, trial, abs_tol) if is_failure(c, strict))
            if after == 0 or (before - after >= 2 and after <= before / 2):
                lost = [t.col_name(c) for c in cols if trial[r][c].unknown]
                where = "left" if d == 1 else "right"
                reason = f"values are shifted one column; they belong one column to the {where}"
                if lost:
                    reason += f" (the value for {', '.join(lost)} is missing from the extraction)"
                f = Fix(r, cols[0], " | ".join(grid[r][c].raw or "∅" for c in cols),
                        " | ".join("?" if trial[r][c].unknown else (trial[r][c].raw or "∅") for c in cols),
                        float("nan"), reason, 0.85, before - after, kind="row-shift")
                return f, trial
    return None


def orphan_totals(t: Table, rels: list[Relation]) -> list[int]:
    """Rows labelled like a total that no discovered relation explains."""
    covered = {r.total for r in rels if r.axis == "row"}
    return [r for r in range(t.n_rows)
            if t.label_col is not None and _has_numbers(t, r) and r not in covered
            and TOTAL_WORDS.search(t.label(r)) and not re.search(r"per share|%|ratio|margin|rate", t.label(r), re.I)]


def blank_totals(t: Table) -> list[int]:
    """Total-labelled rows with no number at all, inside a block of numbers (a dropped total)."""
    out = []
    for r in range(1, t.n_rows - 1):
        if t.label_col is None or _has_numbers(t, r) or not TOTAL_WORDS.search(t.label(r)):
            continue
        if _has_numbers(t, r - 1):
            out.append(r)
    return out


def infer_for_orphans(t: Table, rels: list[Relation], orphans: list[int], abs_tol: float = 0.0) -> list[Relation]:
    """For a total-labelled row with no relation, accept a span that holds after exactly one
    plausible single-cell correction per column (needed when the table has one numeric column)."""
    grid = t.cells
    out = []
    covered_terms = {i for r in rels if r.axis == "row" for i, _ in r.terms}
    for r in orphans:
        open_rows = [x for x in range(r) if _has_numbers(t, x) and x not in covered_terms]
        best = None
        for j in range(2, min(len(open_rows), MAX_SPAN) + 1):
            for signs in _sign_patterns(j):
                rel = Relation("row", r, list(zip(open_rows[-j:], signs)), inferred=True)
                total_plaus, ok = 0.0, True
                for c in t.num_cols:
                    e = _eval(grid, rel, c, abs_tol)
                    if e is None:
                        continue
                    if abs(e[0] - e[1]) <= e[2]:
                        total_plaus += 1.0
                        continue
                    p = max((explain_edit(grid[a][b], round(v, grid[a][b].decimals))[1]
                             for a, b in rel.cells(c)
                             if (v := _required(grid, rel, c, (a, b))) is not None), default=0.0)
                    if p < 0.7:
                        ok = False
                        break
                    total_plaus += p
                if not ok and len(t.num_cols) >= 2:
                    total_plaus, ok = _shift_explains(t, grid, rel, abs_tol)
                if ok and total_plaus > 0:
                    key = (total_plaus, signs == (1,) * j)
                    if best is None or key > best[0]:
                        best = (key, rel, 1)
                    elif key == best[0]:
                        best = (key, best[1], best[2] + 1)
        if best and best[2] == 1:  # unique explanation only
            out.append(best[1])
    return out


def _shift_explains(t: Table, grid, rel: Relation, abs_tol: float) -> tuple[float, bool]:
    """Does sliding one row of this relation back by a column make it hold everywhere?"""
    cols = t.num_cols
    for r in [rel.total] + [i for i, _ in rel.terms]:
        for d in (1, -1):
            new = {(r, c): (grid[r][cols[k + d]] if 0 <= k + d < len(cols) else Num(None, unknown=True))
                   for k, c in enumerate(cols)}
            trial = _with(grid, new)
            evals = [e for c in cols if (e := _eval(trial, rel, c, abs_tol)) is not None]
            if evals and all(abs(e[0] - e[1]) <= e[2] for e in evals) and any(e[3] >= 2 for e in evals):
                return 0.85 * len(evals), True
    return 0.0, False


def analyze(t: Table, abs_tol: float = 0.0, infer: bool = True, strict: bool = False) -> Result:
    rels = discover(t, abs_tol)
    orphans = orphan_totals(t, rels)
    if infer and orphans:
        extra = infer_for_orphans(t, rels, orphans, abs_tol)
        rels += extra
        orphans = [r for r in orphans if r not in {x.total for x in extra}]
    checks = run_checks(t, rels, abs_tol=abs_tol)
    fixes, unexplained = (localize(t, rels, abs_tol, strict=strict)
                          if any(is_failure(c, strict) for c in checks) else ([], []))
    orphans += [r for r in blank_totals(t) if r not in orphans]
    return Result(t, rels, checks, fixes, unexplained, orphans, strict)
