# hotdocs-criterion: sha256:0c91246addcdb33baeb3bba5b762668ca1964fb9389711dc85ca9eef9751caf1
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
def test_normalize_name_each_input(text, position, expected):
    result = table_profiler.normalize_name(text, position)
    assert result == expected


def test_normalize_name_all_inputs_in_order():
    results = [table_profiler.normalize_name(t, p) for t, p, _ in CASES]
    assert results == [e for _, _, e in CASES]