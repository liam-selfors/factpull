# hotdocs-criterion: sha256:25b4b5288bdd3761163bb9bf80ce950d2126158c5b1546a17b4e4f3cfa31f1fc
import pytest

import table_profiler


CASES = [
    (["2147483647", "-2147483648"], "integer"),
    (["2147483648"], "bigint"),
    (["-2147483649"], "bigint"),
    (["9223372036854775807"], "bigint"),
    (["9223372036854775808"], "decimal(38,0)"),
    ([".5", "7."], "decimal(2,1)"),
    (["1" * 30 + "." + "1" * 9], "float64"),
    (["1" * 30 + "." + "1" * 8], "decimal(38,8)"),
    (["1", "yes"], "string(16)"),
    (["0", "1"], "integer"),
    (["x" * 16], "string(16)"),
    (["x" * 17], "string(64)"),
    (["x" * 4096], "string(4096)"),
    (["2025-03-01T09:30:15.250+05:30"], "timestamp_tz"),
    (["2025-03-01 24:00"], "string(16)"),
]


def _case_id(case):
    values, expected = case
    shown = repr(values)
    if len(shown) > 40:
        shown = shown[:37] + "..."
    return shown + "->" + expected


@pytest.mark.parametrize(
    "values,expected",
    CASES,
    ids=[_case_id(c) for c in CASES],
)
def test_infer_type_boundaries(values, expected):
    result = table_profiler.infer_type(list(values))
    assert result == expected, (
        "infer_type(" + repr(values)[:80] + ") returned " + repr(result)
        + ", expected " + repr(expected)
    )