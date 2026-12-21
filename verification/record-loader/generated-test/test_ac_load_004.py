# hotdocs-criterion: sha256:aa2431ade24ef537feb685945e295798c9cd29dd796b14bd5e9189303121fcfe
"""AC-LOAD-004: convert returns the documented value per logical type and
raises LoadError naming the text and the type when the text cannot be
converted (covers R-LOAD-001)."""

import datetime as dt
from decimal import Decimal

import pytest

import record_loader


CONVERSIONS = [
    ("No", "boolean", False),
    ("FALSE", "boolean", False),
    ("true", "boolean", True),
    ("7", "smallint", 7),
    ("7", "integer", 7),
    ("2.5", "float64", 2.5),
    ("2.5", "float32", 2.5),
    ("12", "decimal(38,0)", Decimal("12")),
    ("2025-03-01T09:30:00", "timestamp", dt.datetime(2025, 3, 1, 9, 30)),
    (
        "2025-03-01 09:30:00+02:00",
        "timestamp_tz",
        dt.datetime(2025, 3, 1, 9, 30, tzinfo=dt.timezone(dt.timedelta(hours=2))),
    ),
    ('{"a": 1}', "json", '{"a": 1}'),
    ("x", "string", "x"),
]


@pytest.mark.parametrize(
    "text,logical_type,expected",
    CONVERSIONS,
    ids=[t + "|" + ty for t, ty, _ in CONVERSIONS],
)
def test_convert_returns_documented_value(text, logical_type, expected):
    result = record_loader.convert(text, logical_type)

    if isinstance(expected, bool):
        assert isinstance(result, bool)
        assert result is expected
        return

    if isinstance(expected, int):
        assert isinstance(result, int) and not isinstance(result, bool)
        assert result == expected
        return

    if isinstance(expected, float):
        assert type(result) is float
        assert result == expected
        return

    if isinstance(expected, Decimal):
        assert isinstance(result, Decimal)
        assert result == expected
        return

    if isinstance(expected, dt.datetime):
        assert isinstance(result, dt.datetime)
        assert result.replace(tzinfo=None) == expected.replace(tzinfo=None)
        assert result.utcoffset() == expected.utcoffset()
        assert result == expected
        return

    assert isinstance(result, str)
    assert result == expected


FAILURES = [
    ("maybe", "boolean"),
    ("2025-13-01", "date"),
    ("1.5", "integer"),
    ("abc", "decimal(5,2)"),
]


@pytest.mark.parametrize(
    "text,logical_type",
    FAILURES,
    ids=[t + "|" + ty for t, ty in FAILURES],
)
def test_convert_raises_load_error_naming_text_and_type(text, logical_type):
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert(text, logical_type)

    message = str(excinfo.value)
    assert text in message
    assert logical_type in message