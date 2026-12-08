# hotdocs-criterion: sha256:444c549b553575d8c0e65c70cce26f897dccee603e59a3c61f2d4265c3cb3dd9
import dmt_runner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TEXT = (
    "Compiling...\n"
    "models/factpull.yml:12: error E104: unknown ref 'ghosts'\n"
    "None:None: warning W001: no description\n"
    "1 error(s), 1 warning(s)\n"
)

EXPECTED = [
    {
        "path": "models/factpull.yml",
        "line": 12,
        "severity": "error",
        "code": "E104",
        "message": "unknown ref 'ghosts'",
    },
    {
        "path": None,
        "line": None,
        "severity": "warning",
        "code": "W001",
        "message": "no description",
    },
]

FIELDS = ("path", "line", "severity", "code", "message")


def test_ac_run_002_parse_diagnostics_returns_matching_lines_in_order():
    result = dmt_runner.parse_diagnostics(TEXT)

    assert isinstance(result, list)
    assert len(result) == len(EXPECTED), result

    for actual, expected in zip(result, EXPECTED):
        for name in FIELDS:
            assert field(actual, name) == expected[name], (name, actual)

    first_line = field(result[0], "line")
    assert isinstance(first_line, int) and not isinstance(first_line, bool)
    assert field(result[1], "path") is None
    assert field(result[1], "line") is None


def test_ac_run_002_equals_diagnostic_dataclass_instances():
    result = dmt_runner.parse_diagnostics(TEXT)
    expected = [dmt_runner.Diagnostic(**d) for d in EXPECTED]
    assert result == expected