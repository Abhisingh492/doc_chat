import pytest

from app.agent.spreadsheet_tool import SheetPlanError, describe_sheets, execute_plan, parse_plan
from app.ingestion.parsers.xlsx_parser import parse_xlsx
from tests.factories import make_xlsx


@pytest.fixture(scope="module")
def sheets():
    return parse_xlsx(make_xlsx(), max_cells=10_000).sheets


def run(plan, sheets):
    return execute_plan(parse_plan(plan), sheets)


def test_total(sheets):
    r = run({"sheet": "Orders", "aggregations": [{"column": "Revenue", "func": "sum"}]}, sheets)
    assert r.columns == ["sum_Revenue"] and r.rows == [[pytest.approx(9800.5)]]
    assert r.matched_rows == 5


def test_filter_and_group(sheets):
    r = run(
        {
            "sheet": "orders",  # case-insensitive
            "filters": [{"column": "product", "op": "eq", "value": "solar panel"}],
            "group_by": ["Region"],
            "aggregations": [{"column": "Units", "func": "sum"}, {"column": "*", "func": "count"}],
            "sort": {"by": "sum_Units", "order": "desc"},
        },
        sheets,
    )
    assert r.columns == ["Region", "sum_Units", "count_rows"]
    assert r.rows == [["North", 10, 1], ["South", 4, 1]]


def test_comparison_with_in(sheets):
    r = run(
        {
            "filters": [{"column": "Region", "op": "in", "value": ["North", "South"]}],
            "group_by": ["Region"],
            "aggregations": [{"column": "Revenue", "func": "sum"}],
            "sort": {"by": "sum_Revenue", "order": "desc"},
        },
        sheets,
    )
    assert r.rows == [["North", 3400], ["South", 2200]]


def test_numeric_filters_avg_min_max(sheets):
    r = run(
        {"filters": [{"column": "Revenue", "op": "gte", "value": "1,000"}],
         "aggregations": [{"column": "Revenue", "func": "avg"}, {"column": "Units", "func": "max"},
                          {"column": "Product", "func": "count_distinct"}]},
        sheets,
    )
    assert r.matched_rows == 4
    assert r.rows[0][0] == pytest.approx((2500 + 1000 + 4200.5 + 1200) / 4)
    assert r.rows[0][1] == 10 and r.rows[0][2] == 2


def test_row_listing_sorted_limited(sheets):
    r = run({"select": ["Region", "Revenue"], "sort": {"by": "Revenue", "order": "desc"}, "limit": 2}, sheets)
    assert r.rows == [["East", 4200.5], ["North", 2500]]
    assert "Showing the first 2" in r.notes[0]
    assert "| East | 4,200.5 |" in r.to_markdown()


def test_contains_and_ne(sheets):
    r = run({"filters": [{"column": "Product", "op": "contains", "value": "batt"},
                         {"column": "Region", "op": "ne", "value": "East"}],
             "aggregations": [{"column": "Units", "func": "sum"}]}, sheets)
    assert r.rows == [[2]]


@pytest.mark.parametrize(
    "plan,msg",
    [
        ({"aggregations": [{"column": "Profit", "func": "sum"}]}, "Unknown column"),
        ({"sheet": "Nope"}, "Unknown sheet"),
        ({"aggregations": [{"column": "Region", "func": "sum"}]}, "not numeric"),
        ({"filters": [{"column": "Region", "op": "gt", "value": "North"}]}, "numeric or date"),
        ({"aggregations": [{"column": "*", "func": "sum"}]}, "Only 'count'"),
        ({"filters": [{"column": "Units", "op": "gt", "value": "lots"}]}, "not a number"),
    ],
)
def test_invalid_plans_are_rejected(sheets, plan, msg):
    with pytest.raises(SheetPlanError, match=msg):
        run(plan, sheets)


def test_plan_validation_rejects_unknown_ops_and_code():
    with pytest.raises(SheetPlanError):
        parse_plan({"aggregations": [{"column": "Revenue", "func": "eval"}]})
    with pytest.raises(SheetPlanError):
        parse_plan({"filters": [{"column": "x", "op": "__import__('os')", "value": 1}]})
    with pytest.raises(SheetPlanError):
        parse_plan({"group_by": ["a", "b", "c"]})


def test_describe_sheets_lists_columns_and_values(sheets):
    text = describe_sheets(sheets)
    assert "Sheet 'Orders' (5 rows)" in text
    assert "- Revenue (number) min 900, max 4,200.5" in text
    assert "values: North, South, East" in text
