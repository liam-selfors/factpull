# hotdocs-criterion: sha256:42bcdae7014a7823af062b605d9a230f5dde63a154b7558e88dde4dc33c0895c
from pathlib import Path

import factpull_cli


def _make_root(tmp_path):
    root = tmp_path / "toolroot"
    (root / "gen").mkdir(parents=True)
    return root


def test_version_flag_prints_version_and_returns_0(tmp_path, capsys):
    _make_root(tmp_path)
    rc = factpull_cli.main(["-V"])
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    assert lines, "expected version output on stdout"
    assert lines[0] == "factpull " + factpull_cli.version()


def test_no_arguments_prints_usage_and_returns_0(tmp_path, capsys):
    _make_root(tmp_path)
    rc = factpull_cli.main([])
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    assert lines, "expected usage output on stdout"
    assert lines[0] == "usage: factpull <verb> [args]"
    assert "  build    Read sources, build the model, deploy and load it" in lines[1:]


def test_unknown_verb_prints_error_and_usage_to_stderr_and_returns_3(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    assert "factpull: unknown verb frobnicate" in err
    assert "usage: factpull <verb> [args]" in err


def test_missing_module_reports_cannot_load_and_returns_3(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    expected_path = str(Path(str(root)) / "gen" / "query-task")
    expected = (
        "factpull: cannot load query-task: no module query_task in "
        + expected_path
    )
    assert expected in err, err