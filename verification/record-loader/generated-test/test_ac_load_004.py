# hotdocs-criterion: sha256:2af64b055fd912270a048d7689a4ded2758de848fdd814c4af135fe2a16e8e53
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
    assert type(result) is type(expected)


def test_boolean_results_are_bool_singletons():
    assert record_loader.convert("No", "boolean") is False
    assert record_loader.convert("FALSE", "boolean") is False
    assert record_loader.convert("true", "boolean") is True


def test_timestamp_naive_has_no_tzinfo():
    result = record_loader.convert("2025-03-01T09:30:00", "timestamp")
    assert result.tzinfo is None


def test_timestamp_tz_keeps_offset():
    result = record_loader.convert("2025-03-01 09:30:00+02:00", "timestamp_tz")
    assert result.utcoffset() == timedelta(hours=2)
    assert (result.year, result.month, result.day, result.hour, result.minute) == (
        2025,
        3,
        1,
        9,
        30,
    )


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


def test_load_error_is_exception_subclass():
    assert issubclass(record_loader.LoadError, Exception)