# hotdocs-criterion: sha256:712e56358b7738b7ed6dacec5083117cc992b1dd73c0e1afb62daf78cdbbe200
import pytest

import table_profiler


CASES = [
    (("Order ID", 1), "order_id"),
    (("OrderID", 2), "order_id"),
    (("  Caf\u00e9 Name ", 3), "cafe_name"),
    (("2024 Total ($)", 4), "c_2024_total"),
    (("***", 5), "column_5"),
    (("customer-email", 6), "customer_email"),
]


@pytest.mark.parametrize("args,expected", CASES)
def test_normalize_name_examples(args, expected):
    text, position = args
    result = table_profiler.normalize_name(text, position)
    assert result == expected


def test_normalize_name_all_examples_in_order():
    results = [table_profiler.normalize_name(t, p) for (t, p), _ in CASES]
    assert results == [
        "order_id",
        "order_id",
        "cafe_name",
        "c_2024_total",
        "column_5",
        "customer_email",
    ]