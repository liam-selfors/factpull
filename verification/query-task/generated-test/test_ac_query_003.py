# hotdocs-criterion: sha256:726ea7d325feb7b25aec0fbb1e610b0173bc2e0fee3a72b88269047cb3470221
from datetime import date, datetime
from decimal import Decimal

import pytest

import query_task


CASES = [
    (None, ""),
    (True, "true"),
    (3.0, "3"),
    (2.5, "2.5"),
    (Decimal("12.50"), "12.50"),
    (date(2025, 3, 1), "2025-03-01"),
    (datetime(2025, 3, 1, 9, 30), "2025-03-01T09:30:00"),
    ("a\tb\nc", "a b c"),
    (7, "7"),
]


@pytest.mark.parametrize(
    "value, expected",
    CASES,
    ids=[repr(v) for v, _ in CASES],
)
def test_format_value_renders_each_value(value, expected):
    result = query_task.format_value(value)
    assert isinstance(result, str)
    assert result == expected


def test_format_value_all_values_in_order():
    values = [v for v, _ in CASES]
    expected = ["", "true", "3", "2.5", "12.50", "2025-03-01",
                "2025-03-01T09:30:00", "a b c", "7"]
    assert [query_task.format_value(v) for v in values] == expected