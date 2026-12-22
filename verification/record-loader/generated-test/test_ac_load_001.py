# hotdocs-criterion: sha256:ddd08b34584402d82b342dd35e68790f6b142f99452322ac0475dee858aae565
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
        return
    assert result == expected
    assert type(result) is type(expected)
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