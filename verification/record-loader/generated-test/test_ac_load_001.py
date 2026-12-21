# hotdocs-criterion: sha256:2b2e646243e3c2cb8342c1f7c4ae4320b07641fa55b5d8af30330209ec791128
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

import record_loader


CASES = [
    (None, "integer", None),
    ("Yes", "boolean", True),
    ("-12", "bigint", -12),
    ("12.50", "decimal(5,2)", Decimal("12.50")),
    ("2025-03-01", "date", date(2025, 3, 1)),
    (
        "2025-03-01 09:30Z",
        "timestamp_tz",
        datetime(2025, 3, 1, 9, 30, tzinfo=timezone.utc),
    ),
    ("a@x.io", "string(16)", "a@x.io"),
]


@pytest.mark.parametrize("text,logical_type,expected", CASES)
def test_convert_returns_expected_value(text, logical_type, expected):
    result = record_loader.convert(text, logical_type)

    if expected is None:
        assert result is None
        return

    assert result == expected
    assert type(result) is type(expected)

    if expected is True:
        assert result is True
    if isinstance(expected, Decimal):
        assert str(result) == "12.50"
    if isinstance(expected, datetime):
        assert result.tzinfo is not None
        assert result.utcoffset() == expected.utcoffset()


def test_convert_unconvertible_raises_load_error_naming_text_and_type():
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert("twelve", "integer")

    message = str(excinfo.value)
    assert "twelve" in message
    assert "integer" in message