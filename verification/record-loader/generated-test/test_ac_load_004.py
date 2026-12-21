# hotdocs-criterion: sha256:20d1647a226a4ed8d8d09cf95cdfdc87048ac67789af77d336b111d8aba68444
import datetime as dt
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

import record_loader


SUCCESS_CASES = [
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


@pytest.mark.parametrize(
    "text, logical_type, expected",
    SUCCESS_CASES,
    ids=[repr(t) + "-" + ty for t, ty, _ in SUCCESS_CASES],
)
def test_convert_returns_expected_value(text, logical_type, expected):
    result = record_loader.convert(text, logical_type)

    if isinstance(expected, bool):
        assert result is expected
    elif isinstance(expected, int):
        assert type(result) is int
        assert result == expected
    elif isinstance(expected, float):
        assert type(result) is float
        assert result == expected
    elif isinstance(expected, Decimal):
        assert isinstance(result, Decimal)
        assert result == expected
    elif isinstance(expected, datetime):
        assert isinstance(result, datetime)
        assert result == expected
        if expected.tzinfo is None:
            assert result.tzinfo is None
        else:
            assert result.tzinfo is not None
            assert result.utcoffset() == expected.utcoffset()
    else:
        assert isinstance(result, str)
        assert result == expected


FAILURE_CASES = [
    ("maybe", "boolean"),
    ("2025-13-01", "date"),
    ("1.5", "integer"),
    ("abc", "decimal(5,2)"),
]


@pytest.mark.parametrize(
    "text, logical_type",
    FAILURE_CASES,
    ids=[repr(t) + "-" + ty for t, ty in FAILURE_CASES],
)
def test_convert_raises_load_error_naming_text_and_type(text, logical_type):
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert(text, logical_type)

    message = str(excinfo.value)
    assert text in message
    assert logical_type in message