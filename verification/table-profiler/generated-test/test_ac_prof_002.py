# hotdocs-criterion: sha256:6365d7755326b8fd9f7225c4786edecba5ade7424e0d44ece602e04346d8340c
"""AC-PROF-002: infer_type returns the logical type of the first matching rule.

Covers: R-PROF-002
"""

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


def _case_id(case):
    values, expected = case
    text = repr(values)
    if len(text) > 60:
        text = text[:57] + "..."
    return text + " -> " + expected


@pytest.mark.parametrize(
    "values,expected",
    CASES,
    ids=[_case_id(c) for c in CASES],
)
def test_infer_type_returns_expected_type(values, expected):
    original = list(values)
    result = table_profiler.infer_type(list(values))
    assert result == expected, (
        "infer_type(" + repr(original) + ") returned " + repr(result)
        + ", expected " + repr(expected)
    )


def test_infer_type_all_cases_together():
    results = {}
    for values, expected in CASES:
        results[_case_id((values, expected))] = (
            table_profiler.infer_type(list(values)),
            expected,
        )
    mismatches = {k: v for k, v in results.items() if v[0] != v[1]}
    assert not mismatches, "mismatched cases: " + repr(mismatches)