# hotdocs-criterion: sha256:af676176d26e477b55f06da31d26e71529bb175de18114f167470e765e2b1f90
"""AC-PROF-001: normalize_name transforms text as the interface's "Names" section states."""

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


@pytest.mark.parametrize("text, position, expected", CASES)
def test_normalize_name_single(text, position, expected):
    result = table_profiler.normalize_name(text, position)
    assert isinstance(result, str)
    assert result == expected


def test_normalize_name_all_inputs_in_order():
    results = [table_profiler.normalize_name(text, position) for text, position, _ in CASES]
    assert results == [
        "order_id",
        "order_id",
        "cafe_name",
        "c_2024_total",
        "column_5",
        "customer_email",
    ]