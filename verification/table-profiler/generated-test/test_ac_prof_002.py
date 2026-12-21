# hotdocs-criterion: sha256:e3bfa1d61ebc1c2cdd167a7be309e2c5d6e394facbb812af9726d6086663921a
import pytest

import table_profiler


CASES = [
    ([None, None], "string(16)"),
    (["Yes", "no", None, "TRUE"], "boolean"),
    (["1", "-20", "+3"], "integer"),
    (["1", "3000000000"], "bigint"),
    (["99999999999999999999"], "decimal(38,0)"),
    (["12.5", "3", "-0.125"], "decimal(5,3)"),
    (["2025-03-01", "2024-02-29"], "date"),
    (["2025-02-30"], "string(16)"),
    (["2025-03-01T09:30:00Z", "2025-03-01 10:00+02:00"], "timestamp_tz"),
    (["2025-03-01T09:30"], "timestamp"),
    (["2025-03-01T09:30Z", "2025-03-01T09:30"], "string(64)"),
    (["x" * 65], "string(256)"),
    (["x" * 5000], "string"),
]


@pytest.mark.parametrize(
    "values, expected",
    CASES,
    ids=[
        "all-none",
        "boolean-mixed-case",
        "integer-signed",
        "bigint",
        "decimal-38-0-overflow",
        "decimal-5-3",
        "date-with-leap-day",
        "invalid-date-is-string",
        "timestamp-tz",
        "timestamp-naive",
        "mixed-offset-is-string",
        "string-256",
        "unbounded-string",
    ],
)
def test_infer_type_returns_first_matching_rule(values, expected):
    original = list(values)
    result = table_profiler.infer_type(values)
    assert result == expected, (
        "infer_type(" + repr(original) + ") returned " + repr(result)
        + ", expected " + repr(expected)
    )