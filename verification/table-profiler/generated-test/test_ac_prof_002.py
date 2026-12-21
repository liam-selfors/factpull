# hotdocs-criterion: sha256:a1eaa2dcb9366c470c620646022e354981d9a0c672a8f4615b93e5f01050cb71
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
    result = table_profiler.infer_type(list(values))
    assert result == expected, (values[:4] if len(values) <= 4 else values, result)