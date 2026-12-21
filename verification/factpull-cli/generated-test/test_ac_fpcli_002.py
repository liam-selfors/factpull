# hotdocs-criterion: sha256:856b25290cda89b38dcfd116d61f21531922a1d8b542d47b8d87bb85d7016379
"""Acceptance test for AC-FPCLI-002 (covers R-FPCLI-002).

main handles the version, help, unknown-verb and load-failure cases exactly
as the interface's "Usage, version and errors" section states.
"""

import os

import pytest

import factpull_cli


@pytest.fixture
def root(tmp_path):
    tool_root = tmp_path / "tool-root"
    (tool_root / "gen").mkdir(parents=True)
    return tool_root


def test_version_flag_prints_version_and_returns_zero(root, capsys):
    rc = factpull_cli.main(["-V"], tool_root=str(root))
    out = capsys.readouterr().out
    assert rc == 0
    assert "factpull 0.1.0a2" in out
    assert out.strip().splitlines()[0] == "factpull 0.1.0a2"


def test_no_arguments_prints_usage_and_returns_zero(root, capsys):
    rc = factpull_cli.main([], tool_root=str(root))
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert rc == 0
    assert lines, "expected usage output on stdout"
    assert lines[0] == "usage: factpull <verb> [args]"
    expected = "  build    Read sources, build the model, deploy and load it"
    assert expected in lines[1:]


def test_unknown_verb_reports_error_and_returns_three(root, capsys):
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    assert "factpull: unknown verb frobnicate" in err
    assert "usage: factpull <verb> [args]" in err


def test_missing_module_reports_load_failure_and_returns_three(root, capsys):
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    prefix = "factpull: cannot load query-task: no module query_task in "
    assert prefix in err

    candidates = {
        str(root / "gen" / "query-task"),
        os.path.join(str(root), "gen", "query-task"),
        str(root.resolve() / "gen" / "query-task"),
        os.path.realpath(str(root)) + os.sep + os.path.join("gen", "query-task"),
    }
    assert any(prefix + c in err for c in candidates), (
        "stderr did not name the expected path: " + repr(err)
    )