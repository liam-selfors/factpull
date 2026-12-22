# hotdocs-criterion: sha256:f91025b5b9e54d49f49a1cfbd9133d30998dd1b9d199c92885986a48914b91c3
"""AC-FPCLI-002: version, help, unknown-verb and load-failure handling of main."""

import os
from pathlib import Path

import factpull_cli


USAGE = "usage: factpull <verb> [args]"


def _make_root(tmp_path):
    root = tmp_path / "tool-root"
    (root / "gen").mkdir(parents=True)
    return root


def test_version_prints_and_returns_zero(tmp_path, capsys):
    _make_root(tmp_path)
    rc = factpull_cli.main(["-V"])
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "factpull 0.1.0a3"
    assert rc == 0


def test_no_arguments_prints_usage_and_returns_zero(tmp_path, capsys):
    _make_root(tmp_path)
    rc = factpull_cli.main([])
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines, "expected usage output on stdout"
    assert lines[0] == USAGE
    assert "  build    Read sources, build the model, deploy and load it" in lines[1:]
    assert rc == 0


def test_unknown_verb_goes_to_stderr_and_returns_three(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    err = capsys.readouterr().err
    assert "factpull: unknown verb frobnicate" in err
    assert USAGE in err
    assert rc == 3


def test_missing_module_reports_load_failure_and_returns_three(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    err = capsys.readouterr().err
    prefix = "factpull: cannot load query-task: no module query_task in "
    candidates = {
        prefix + str(root / "gen" / "query-task"),
        prefix + os.path.join(str(root), "gen", "query-task"),
        prefix + str(Path(os.path.realpath(str(root))) / "gen" / "query-task"),
    }
    assert any(c in err for c in candidates), err
    assert rc == 3