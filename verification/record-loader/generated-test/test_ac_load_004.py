# hotdocs-criterion: sha256:2b9a04547a519780d11438c2d2ac23dd33556c2f3d56a8fc31d3612cc713a739
"""AC-LOAD-004: convert returns the documented value per logical type, and
raises LoadError naming the text and the type when it cannot convert."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

import record_loader


CONVERSIONS = [
    ("No", "boolean", False, bool),
    ("FALSE", "boolean", False, bool),
    ("true", "boolean", True, bool),
    ("7", "smallint", 7, int),
    ("7", "integer", 7, int),
    ("2.5", "float64", 2.5, float),
    ("2.5", "float32", 2.5, float),
    ("12", "decimal(38,0)", Decimal("12"), Decimal),
    ("2025-03-01T09:30:00", "timestamp", datetime(2025, 3, 1, 9, 30), datetime),
    (
        "2025-03-01 09:30:00+02:00",
        "timestamp_tz",
        datetime(2025, 3, 1, 9, 30, tzinfo=timezone(timedelta(hours=2))),
        datetime,
    ),
    ('{"a": 1}', "json", '{"a": 1}', str),
    ("x", "string", "x", str),
]


@pytest.mark.parametrize(
    "text,logical_type,expected,expected_type",
    CONVERSIONS,
    ids=[repr((c[0], c[1])) for c in CONVERSIONS],
)
def test_convert_returns_documented_value(text, logical_type, expected, expected_type):
    result = record_loader.convert(text, logical_type)
    assert isinstance(result, expected_type), (
        "convert(" + repr(text) + ", " + repr(logical_type) + ") returned "
        + repr(result) + " of type " + type(result).__name__
    )
    if expected_type is int:
        # A bool is an int subclass; an integer type must not yield a bool.
        assert not isinstance(result, bool)
    if expected_type is bool:
        assert result is expected
    else:
        assert result == expected
    if expected_type is datetime:
        assert result.tzinfo == expected.tzinfo
        if expected.tzinfo is not None:
            assert result.utcoffset() == expected.utcoffset()
        else:
            assert result.utcoffset() is None


FAILURES = [
    ("maybe", "boolean"),
    ("2025-13-01", "date"),
    ("1.5", "integer"),
    ("abc", "decimal(5,2)"),
]


@pytest.mark.parametrize("text,logical_type", FAILURES, ids=[repr(f) for f in FAILURES])
def test_convert_raises_load_error_naming_text_and_type(text, logical_type):
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert(text, logical_type)
    message = str(excinfo.value)
    assert text in message, "message " + repr(message) + " lacks text " + repr(text)
    assert logical_type in message, (
        "message " + repr(message) + " lacks type " + repr(logical_type)
    )


def test_load_error_is_exception():
    assert issubclass(record_loader.LoadError, Exception)