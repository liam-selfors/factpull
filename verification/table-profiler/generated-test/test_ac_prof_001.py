# hotdocs-criterion: sha256:a801622fc685fd43094176b568c5f70faa4733141909f4e47b0b1a4de943d109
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
def test_normalize_name_each_input(text, position, expected):
    result = table_profiler.normalize_name(text, position)
    assert result == expected


def test_normalize_name_all_inputs_together():
    results = [table_profiler.normalize_name(text, position) for text, position, _ in CASES]
    assert results == [
        "order_id",
        "order_id",
        "cafe_name",
        "c_2024_total",
        "column_5",
        "customer_email",
    ]