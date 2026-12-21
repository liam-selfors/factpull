# hotdocs-criterion: sha256:372607acd952f07263240cd5103c530c0e4e35944ac5dd290a90ca2f4fb1c091
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

import record_loader


def test_convert_none_returns_none():
    assert record_loader.convert(None, "integer") is None


def test_convert_boolean_yes_returns_true():
    result = record_loader.convert("Yes", "boolean")
    assert result is True


def test_convert_bigint_returns_int():
    result = record_loader.convert("-12", "bigint")
    assert type(result) is int
    assert result == -12


def test_convert_decimal_with_parameters_returns_decimal():
    result = record_loader.convert("12.50", "decimal(5,2)")
    assert isinstance(result, Decimal)
    assert result == Decimal("12.50")
    assert str(result) == "12.50"


def test_convert_date_returns_date():
    result = record_loader.convert("2025-03-01", "date")
    assert type(result) is date
    assert result == date(2025, 3, 1)


def test_convert_timestamp_tz_with_z_and_space_returns_aware_datetime():
    result = record_loader.convert("2025-03-01 09:30Z", "timestamp_tz")
    assert isinstance(result, datetime)
    assert result.tzinfo is not None
    assert result.utcoffset() == timedelta(0)
    assert result == datetime(2025, 3, 1, 9, 30, tzinfo=timezone.utc)
    assert (result.year, result.month, result.day, result.hour, result.minute) == (
        2025,
        3,
        1,
        9,
        30,
    )


def test_convert_string_with_length_returns_text_unchanged():
    result = record_loader.convert("a@x.io", "string(16)")
    assert type(result) is str
    assert result == "a@x.io"


@pytest.mark.parametrize(
    "text, logical_type, expected",
    [
        (None, "integer", None),
        ("Yes", "boolean", True),
        ("-12", "bigint", -12),
        ("12.50", "decimal(5,2)", Decimal("12.50")),
        ("2025-03-01", "date", date(2025, 3, 1)),
        (
            "2025-03-01 09:30Z",
            "timestamp_tz",
            datetime(2025, 3, 1, 9, 30, tzinfo=timezone.utc),
        ),
        ("a@x.io", "string(16)", "a@x.io"),
    ],
)
def test_convert_table(text, logical_type, expected):
    assert record_loader.convert(text, logical_type) == expected


def test_convert_unconvertible_integer_raises_load_error_naming_text_and_type():
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.convert("twelve", "integer")
    message = str(excinfo.value)
    assert "twelve" in message
    assert "integer" in message


def test_load_error_is_exception_subclass():
    assert issubclass(record_loader.LoadError, Exception)