# hotdocs-criterion: sha256:c718e4cb2c74278415dbae252b8e8635896648cebc94d531244acb1605ec8694
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

import record_loader


CASES = [
    ((None, "integer"), None),
    (("Yes", "boolean"), True),
    (("-12", "bigint"), -12),
    (("12.50", "decimal(5,2)"), Decimal("12.50")),
    (("2025-03-01", "date"), date(2025, 3, 1)),
    (("2025-03-01 09:30Z", "timestamp_tz"), datetime(2025, 3, 1, 9, 30, tzinfo=timezone.utc)),
    (("a@x.io", "string(16)"), "a@x.io"),
]


@pytest.mark.parametrize("args,expected", CASES, ids=[repr(c[0]) for c in CASES])
def test_convert_returns_expected_value(args, expected):
    text, logical_type = args
    result = record_loader.convert(text, logical_type)
    assert result == expected
    if expected is None:
        assert result is None
    elif isinstance(expected, bool):
        assert result is True
    elif isinstance(expected, int):
        assert type(result) is int
    elif isinstance(expected, Decimal):
        assert isinstance(result, Decimal)
        assert str(result) == "12.50"
    elif isinstance(expected, datetime):
        assert isinstance(result, datetime)
        assert result.tzinfo is not None
        assert result.utcoffset() == expected.utcoffset()
    elif isinstance(expected, date):
        assert type(result) is date
    elif isinstance(expected, str):
        assert isinstance(result, str)


def test_convert_unconvertible_raises_load_error_naming_text_and_type():
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert("twelve", "integer")
    message = str(excinfo.value)
    assert "twelve" in message
    assert "integer" in message


def test_load_error_is_exception_subclass():
    assert issubclass(record_loader.LoadError, Exception)