import json
import random

import pytest

from footcheck import analyze, from_rows, load
from footcheck.cli import main
from footcheck.numbers import explain_edit, format_like, parse
from footcheck.synth import GENERATORS, balance_sheet, income_statement, inject, segment_table

BS_ROWS = [
    ["Current assets", "", ""],
    ["Cash", "1,200", "1,050"],
    ["Receivables", "3,450", "3,100"],
    ["Inventories", "2,970", "2,640"],
    ["Total current assets", "7,620", "6,790"],
    ["Non-current assets", "", ""],
    ["Property, plant and equipment", "12,400", "11,900"],
    ["Intangibles", "860", "910"],
    ["Total non-current assets", "13,260", "12,810"],
    ["Total assets", "20,880", "19,600"],
]


def table(rows, header=("", "2026", "2025")):
    return from_rows(list(header), [r[:] for r in rows])


@pytest.mark.parametrize("raw,value", [
    ("(1,234)", -1234), ("-1,234", -1234), ("1,234-", -1234), ("—", 0), ("$1,200", 1200),
    ("Rs. 5,000", 5000), ("12.5%", 12.5), ("(450)*", -450), ("1,200¹", 1200), (".5", 0.5),
])
def test_parse(raw, value):
    assert parse(raw).value == value


def test_parse_rejects_text_and_reads_decimal_comma():
    assert parse("Cash and cash equivalents").value is None
    assert parse("1.234,5", decimal_comma=True).value == 1234.5


def test_format_like_keeps_style():
    assert format_like(-12713, parse("(1,213)")) == "(12,713)"
    assert format_like(4500.5, parse("4500.25")) == "4500.50"


def test_explain_edit_names_the_error():
    assert explain_edit(parse("68,478"), 64878)[0].startswith("adjacent digits swapped")
    assert "OCR" in explain_edit(parse("31,170"), 31120)[0]
    assert explain_edit(parse("1,213"), 12713)[0].startswith("digit dropped")
    assert explain_edit(parse("1,500"), -1500)[0].startswith("sign lost")
    assert explain_edit(parse("15,000"), 150)[0].startswith("scaled")


def test_hierarchy_found_on_clean_table():
    res = analyze(table(BS_ROWS))
    formulas = [r.describe(res.table) for r in res.relations]
    assert "Total current assets = Cash + Receivables + Inventories" in formulas
    assert "Total assets = Total current assets + Total non-current assets" in formulas
    assert res.status == "pass" and not res.fixes
    assert len(res.verified_cells()) == res.numeric_cells()


def test_component_error_pinpointed_and_fixed():
    rows = [r[:] for r in BS_ROWS]
    rows[2][1] = "3,540"  # 3,450 with swapped digits
    res = analyze(table(rows))
    assert res.status == "fail"
    f = res.fixes[0]
    assert (f.row, f.col, f.suggested) == (2, 1, "3,450")
    assert "swapped" in f.reason


def test_subtotal_error_explains_two_checks():
    rows = [r[:] for r in BS_ROWS]
    rows[4][2] = "6,190"  # Total current assets 6,790 misread
    f = analyze(table(rows)).fixes[0]
    assert (f.row, f.col, f.suggested, f.explains) == (4, 2, "6,790", 2)


def test_single_column_statement():
    rows = [[r[0], r[1]] for r in BS_ROWS]
    rows[7][1] = "8600"  # Intangibles 860 with an extra zero
    res = analyze(table(rows, ("", "2026")))
    f = res.fixes[0]
    assert (f.row, f.suggested) == (7, "860")


def test_costs_printed_positive_are_subtracted():
    rows = [["Revenue", "10,000"], ["Cost of sales", "6,200"], ["Gross profit", "3,800"],
            ["Administrative expenses", "900"], ["Distribution costs", "400"], ["Operating profit", "2,500"]]
    res = analyze(table(rows, ("", "2026")))
    assert res.status == "pass"
    assert "Gross profit = Revenue − Cost of sales" in [r.describe(res.table) for r in res.relations]


def test_lost_sign_in_negative_convention():
    rows = [["Revenue", "10,000"], ["Cost of sales", "6,200"], ["Gross profit", "3,800"],
            ["Administrative expenses", "(900)"], ["Distribution costs", "(400)"], ["Operating profit", "2,500"],
            ["Finance costs", "(300)"], ["Profit before tax", "2,200"]]
    res = analyze(table(rows, ("", "2026")))
    f = res.fixes[0]
    assert (f.row, f.suggested) == (1, "(6,200)") and "sign" in f.reason


def test_column_total_and_row_total_intersect():
    t = load("examples/regional_sales.md")[0]
    res = analyze(t)
    f = res.fixes[0]
    assert (t.label(f.row), t.col_name(f.col), f.suggested, f.explains) == ("Sindh", "Q2", "31,120", 2)


def test_row_shift_detected():
    rows = [r[:] for r in BS_ROWS]
    rows[6] = ["Property, plant and equipment", "", "12,400"]  # slid right, 11,900 lost
    res = analyze(table(rows))
    assert res.fixes and res.fixes[0].kind == "row-shift" and res.fixes[0].row == 6


def test_rounding_is_a_warning_not_an_error():
    rows = [r[:] for r in BS_ROWS]
    rows[9][1] = "20,881"  # off by one: rounding in a real report
    res = analyze(table(rows))
    assert res.status == "warn" and not res.failing and res.rounding_diffs
    assert analyze(table(rows), strict=True).status == "fail"


def test_no_false_alarms_on_clean_synthetic_tables():
    rng = random.Random(7)
    for g in GENERATORS:
        for _ in range(60):
            h, rows = GENERATORS[g](rng) if g == "segments" else GENERATORS[g](rng, ncols=rng.choice([1, 2, 3]))
            res = analyze(from_rows(h, rows))
            assert res.status == "pass", (g, [r.describe(res.table) for r in res.relations])


def test_injected_errors_mostly_fixed():
    rng = random.Random(3)
    fixed = n = 0
    for _ in range(150):
        h, rows = rng.choice([balance_sheet, income_statement])(rng, ncols=2)
        clean = from_rows(h, [r[:] for r in rows])
        hit = inject(rng, rows, rng.choice(["digit_swap", "digit_drop", "scale", "sign_lost"]), clean.num_cols)
        if not hit:
            continue
        r, c, _ = hit
        res = analyze(from_rows(h, rows))
        n += 1
        fixed += bool(res.fixes) and (res.fixes[0].row, res.fixes[0].col) == (r, c) and \
            res.fixes[0].value == clean.cells[r][c].value
    assert fixed / n > 0.9


def test_json_and_cli(tmp_path, capsys):
    data = [{"name": "bs", "header": ["", "2026", "2025"], "rows": BS_ROWS},
            {"name": "seg", "header": segment_table(random.Random(1))[0], "rows": segment_table(random.Random(1))[1]}]
    p = tmp_path / "tables.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    assert len(load(str(p))) == 2
    assert main(["check", str(p), "--json", str(tmp_path / "r.json"), "--md", str(tmp_path / "r.md")]) == 0
    assert json.loads((tmp_path / "r.json").read_text())[0]["status"] == "pass"
    assert main(["check", "examples/regional_sales.md"]) == 2
    out = tmp_path / "fixed.csv"
    assert main(["fix", "examples/regional_sales.md", "--out", str(out)]) == 0
    assert main(["check", str(out)]) == 0
