# hotdocs-criterion: sha256:0a689a6a6faaf186a086ef8d848c6ae565c9cfd827b1e23d23956858785b077c
import os
from pathlib import Path

import factpull_cli


USAGE = "usage: factpull <verb> [args]"


def _make_root(tmp_path):
    root = tmp_path / "toolroot"
    (root / "gen").mkdir(parents=True)
    return root


def test_version_flag_prints_version_and_returns_zero(tmp_path, capsys):
    _make_root(tmp_path)
    rc = factpull_cli.main(["-V"])
    out = capsys.readouterr().out
    assert "factpull 0.1.0a2" in out.splitlines()
    assert rc == 0


def test_no_arguments_prints_usage_and_verb_lines(tmp_path, capsys):
    _make_root(tmp_path)
    rc = factpull_cli.main([])
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines, "expected usage output on stdout"
    assert lines[0] == USAGE
    assert "  build    Read sources, build the model, deploy and load it" in lines[1:]
    assert rc == 0


def test_unknown_verb_reports_error_and_usage_on_stderr(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    captured = capsys.readouterr()
    assert "factpull: unknown verb frobnicate" in captured.err
    assert USAGE in captured.err
    assert rc == 3


def test_missing_module_reports_cannot_load_and_returns_three(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    err = capsys.readouterr().err
    prefix = "factpull: cannot load query-task: no module query_task in "
    candidates = {
        os.path.join(str(root), "gen", "query-task"),
        str(Path(root) / "gen" / "query-task"),
        os.path.join(str(Path(root).resolve()), "gen", "query-task"),
        os.path.join(os.path.realpath(str(root)), "gen", "query-task"),
    }
    assert any(prefix + c in err for c in candidates), err
    assert rc == 3