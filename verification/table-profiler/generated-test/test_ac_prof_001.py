# hotdocs-criterion: sha256:762d2cd6ac2e55b95229e7fe05b1c167d204a8f88ff8b7a8a450dbcc4a6c03c0
import pytest

import table_profiler


CASES = [
    ("Order ID", 1, "order_id"),
    ("OrderID", 2, "order_id"),
    ("  Caf\u00e9 Name ", 3, "cafe_name"),
    ("2024 Total ($)", 4, "c_2024_total"),
    ("***", 5, "column_5"),
    ("customer-email", 6, "customer_email"),
]


@pytest.mark.parametrize("text,position,expected", CASES)
def test_normalize_name_examples(text, position, expected):
    assert table_profiler.normalize_name(text, position) == expected


def test_normalize_name_all_examples_together():
    results = [table_profiler.normalize_name(t, p) for t, p, _ in CASES]
    assert results == [e for _, _, e in CASES]