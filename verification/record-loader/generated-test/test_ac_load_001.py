# hotdocs-criterion: sha256:72416da4dafa664cfa3ee45e124fb5ea826eb04fbe49143289000cace8a3e10d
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
    (
        ("2025-03-01 09:30Z", "timestamp_tz"),
        datetime(2025, 3, 1, 9, 30, tzinfo=timezone.utc),
    ),
    (("a@x.io", "string(16)"), "a@x.io"),
]


@pytest.mark.parametrize("args,expected", CASES, ids=[repr(c[0]) for c in CASES])
def test_convert_returns_expected_value(args, expected):
    text, logical_type = args
    result = record_loader.convert(text, logical_type)
    if expected is None:
        assert result is None
    elif isinstance(expected, bool):
        assert result is expected
    else:
        assert result == expected
        assert type(result) is type(expected)
    if isinstance(expected, Decimal):
        assert str(result) == "12.50"
    if isinstance(expected, datetime):
        assert result.tzinfo is not None
        assert result.utcoffset() == expected.utcoffset()


def test_convert_unconvertible_raises_load_error():
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert("twelve", "integer")
    message = str(excinfo.value)
    assert "twelve" in message
    assert "integer" in message