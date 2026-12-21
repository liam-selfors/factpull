# hotdocs-criterion: sha256:7f418272d61ef17e8ae0bdb554e3219a6472b790f0d7ee5f1c50198a4fb03d4d
"""AC-LOAD-004: convert returns the value the Conversion section gives for
each logical type, and raises LoadError naming the text and the type when
the text cannot be converted."""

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

    if isinstance(expected, bool):
        assert result is expected
        return

    assert type(result) is type(expected), (
        "convert(" + repr(text) + ", " + repr(logical_type) + ") returned "
        + repr(result) + " of type " + type(result).__name__
        + ", expected type " + type(expected).__name__
    )
    assert result == expected

    if isinstance(expected, datetime):
        if expected.tzinfo is None:
            assert result.tzinfo is None
        else:
            assert result.tzinfo is not None
            assert result.utcoffset() == expected.utcoffset()
            assert result.replace(tzinfo=None) == expected.replace(tzinfo=None)


ERROR_CASES = [
    ("maybe", "boolean"),
    ("2025-13-01", "date"),
    ("1.5", "integer"),
    ("abc", "decimal(5,2)"),
]


@pytest.mark.parametrize("text,logical_type", ERROR_CASES)
def test_convert_raises_load_error_naming_text_and_type(text, logical_type):
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert(text, logical_type)

    message = str(excinfo.value)
    assert text in message, (
        "LoadError message " + repr(message) + " does not contain the text " + repr(text)
    )
    assert logical_type in message, (
        "LoadError message " + repr(message) + " does not contain the type "
        + repr(logical_type)
    )