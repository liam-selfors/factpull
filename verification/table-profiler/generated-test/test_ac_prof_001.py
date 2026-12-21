# hotdocs-criterion: sha256:fae0494f50ef0401ff8e95d4456c678095af6d8ce118853b2219d98a6b373a93
import pytest

import table_profiler


CASES = [
    ("Order ID", 1, "order_id"),
    ("OrderID", 2, "order_id"),
    ("  Café Name ", 3, "cafe_name"),
    ("2024 Total ($)", 4, "c_2024_total"),
    ("***", 5, "column_5"),
    ("customer-email", 6, "customer_email"),
]


@pytest.mark.parametrize("text, position, expected", CASES)
def test_normalize_name_examples(text, position, expected):
    assert table_profiler.normalize_name(text, position) == expected


def test_normalize_name_all_examples_together():
    results = [table_profiler.normalize_name(text, position) for text, position, _ in CASES]
    assert results == [
        "order_id",
        "order_id",
        "cafe_name",
        "c_2024_total",
        "column_5",
        "customer_email",
    ]