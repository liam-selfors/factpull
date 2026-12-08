# hotdocs-criterion: sha256:e081d63b992a7154eeb8651c7ce2f7036c2a889bf35e44d0779f7fb0cacb8343
import dmt_runner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_run_002_parse_diagnostics_matches_lines_in_order_and_ignores_others():
    text = (
        "Compiling...\n"
        "models/factpull.yml:12: error E104: unknown ref 'ghosts'\n"
        "None:None: warning W001: no description\n"
        "1 error(s), 1 warning(s)\n"
    )

    result = dmt_runner.parse_diagnostics(text)

    assert isinstance(result, list)
    assert len(result) == 2

    first, second = result

    assert field(first, "path") == "models/factpull.yml"
    assert field(first, "line") == 12
    assert isinstance(field(first, "line"), int)
    assert not isinstance(field(first, "line"), bool)
    assert field(first, "severity") == "error"
    assert field(first, "code") == "E104"
    assert field(first, "message") == "unknown ref 'ghosts'"

    assert field(second, "path") is None
    assert field(second, "line") is None
    assert field(second, "severity") == "warning"
    assert field(second, "code") == "W001"
    assert field(second, "message") == "no description"

    expected = [
        dmt_runner.Diagnostic(
            path="models/factpull.yml",
            line=12,
            severity="error",
            code="E104",
            message="unknown ref 'ghosts'",
        ),
        dmt_runner.Diagnostic(
            path=None,
            line=None,
            severity="warning",
            code="W001",
            message="no description",
        ),
    ]
    assert result == expected