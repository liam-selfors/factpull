# hotdocs-criterion: sha256:377458af52878540f3edd0ea4825359c5a5980931faa6e1d02ae57af80cf7acf
import dmt_runner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_parse_test_summary_returns_counts_and_failed_errored_names():
    text = (
        "PASS not_null__t__id\n"
        "FAIL foreign_key__o__fk (3 violating rows)\n"
        "ERROR unique__t__e: boom\n"
        "Tests: 1 passed, 1 failed, 1 errored\n"
    )
    result = dmt_runner.parse_test_summary(text)
    assert result is not None
    assert field(result, "passed") == 1
    assert field(result, "failed") == 1
    assert field(result, "errored") == 1
    assert list(field(result, "failed_tests")) == ["foreign_key__o__fk"]
    assert list(field(result, "errored_tests")) == ["unique__t__e"]


def test_parse_test_summary_equals_expected_dataclass():
    text = (
        "PASS not_null__t__id\n"
        "FAIL foreign_key__o__fk (3 violating rows)\n"
        "ERROR unique__t__e: boom\n"
        "Tests: 1 passed, 1 failed, 1 errored\n"
    )
    result = dmt_runner.parse_test_summary(text)
    expected = dmt_runner.TestSummary(
        passed=1,
        failed=1,
        errored=1,
        failed_tests=["foreign_key__o__fk"],
        errored_tests=["unique__t__e"],
    )
    assert result == expected


def test_parse_test_summary_returns_none_without_summary_line():
    assert dmt_runner.parse_test_summary("0 error(s), 0 warning(s)\n") is None