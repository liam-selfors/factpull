# hotdocs-criterion: sha256:608375c30850ceda8a875c77100471326b5aa41db5127f392cc12ab996bbff64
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


def test_parse_test_summary_matches_dataclass_equality():
    text = (
        "PASS not_null__t__id\n"
        "FAIL foreign_key__o__fk (3 violating rows)\n"
        "ERROR unique__t__e: boom\n"
        "Tests: 1 passed, 1 failed, 1 errored\n"
    )
    expected = dmt_runner.TestSummary(
        passed=1,
        failed=1,
        errored=1,
        failed_tests=["foreign_key__o__fk"],
        errored_tests=["unique__t__e"],
    )
    assert dmt_runner.parse_test_summary(text) == expected


def test_parse_test_summary_returns_none_without_summary_line():
    assert dmt_runner.parse_test_summary("0 error(s), 0 warning(s)\n") is None