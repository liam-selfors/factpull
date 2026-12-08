# hotdocs-criterion: sha256:f6dab335da7abcf361245d5208501e73fc228325a130063bfb3684e76cdc0d56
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


@pytest.mark.parametrize("args,expected", CASES)
def test_convert_returns_expected_value(args, expected):
    text, logical_type = args
    result = record_loader.convert(text, logical_type)
    if expected is None:
        assert result is None
    elif isinstance(expected, bool):
        assert result is expected
    else:
        assert type(result) is type(expected)
        assert result == expected
    if isinstance(expected, Decimal):
        assert str(result) == str(expected)
    if isinstance(expected, datetime):
        assert result.utcoffset() == expected.utcoffset()


def test_convert_raises_load_error_naming_text_and_type():
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert("twelve", "integer")
    message = str(excinfo.value)
    assert "twelve" in message
    assert "integer" in message