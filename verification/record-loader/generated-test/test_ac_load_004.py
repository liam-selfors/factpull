# hotdocs-criterion: sha256:a821e06e5271056172ba75bee7a7e72bd09dceb985f21a09be5b57693112d096
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

import record_loader


CASES = [
    ("No", "boolean", False),
    ("FALSE", "boolean", False),
    ("true", "boolean", True),
    ("7", "smallint", 7),
    ("7", "integer", 7),
    ("2.5", "float64", 2.5),
    ("2.5", "float32", 2.5),
    ("12", "decimal(38,0)", Decimal("12")),
    ("2025-03-01T09:30:00", "timestamp", datetime(2025, 3, 1, 9, 30)),
    (
        "2025-03-01 09:30:00+02:00",
        "timestamp_tz",
        datetime(2025, 3, 1, 9, 30, tzinfo=timezone(timedelta(hours=2))),
    ),
    ('{"a": 1}', "json", '{"a": 1}'),
    ("x", "string", "x"),
]


@pytest.mark.parametrize("text,logical_type,expected", CASES)
def test_convert_returns_expected_value(text, logical_type, expected):
    result = record_loader.convert(text, logical_type)
    assert result == expected
    if isinstance(expected, bool):
        assert result is expected
    elif isinstance(expected, int):
        assert type(result) is int
    elif isinstance(expected, float):
        assert type(result) is float
    elif isinstance(expected, Decimal):
        assert isinstance(result, Decimal)
    elif isinstance(expected, datetime):
        assert isinstance(result, datetime)
        if expected.tzinfo is None:
            assert result.tzinfo is None
        else:
            assert result.tzinfo is not None
            assert result.utcoffset() == expected.utcoffset()
            assert result.replace(tzinfo=None) == expected.replace(tzinfo=None)
    elif isinstance(expected, str):
        assert isinstance(result, str)


BAD_CASES = [
    ("maybe", "boolean"),
    ("2025-13-01", "date"),
    ("1.5", "integer"),
    ("abc", "decimal(5,2)"),
]


@pytest.mark.parametrize("text,logical_type", BAD_CASES)
def test_convert_raises_load_error_naming_text_and_type(text, logical_type):
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert(text, logical_type)
    message = str(excinfo.value)
    assert text in message
    assert logical_type in message