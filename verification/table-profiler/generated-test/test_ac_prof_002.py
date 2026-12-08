# hotdocs-criterion: sha256:37c5d0e424d5e65a5b0c3d28603913032bc623d6b2c99bf4a25d799020379976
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
    "values,expected",
    CASES,
    ids=[str(i) for i in range(len(CASES))],
)
def test_infer_type_returns_expected_type(values, expected):
    original = list(values)
    result = table_profiler.infer_type(values)
    assert result == expected, (
        "infer_type(" + repr(original) + ") returned " + repr(result)
        + ", expected " + repr(expected)
    )