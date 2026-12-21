# hotdocs-criterion: sha256:a260c5932eba8a64d4345de6fbb31ebd755de8cce9118bdde395cbe4fabb9e18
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
    if len(shown) > 60:
        shown = shown[:57] + "..."
    return shown + "->" + expected


@pytest.mark.parametrize(
    "values,expected",
    CASES,
    ids=[_case_id(c) for c in CASES],
)
def test_ac_prof_007_infer_type_boundaries(values, expected):
    result = table_profiler.infer_type(list(values))
    assert result == expected