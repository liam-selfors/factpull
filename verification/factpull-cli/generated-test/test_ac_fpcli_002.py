# hotdocs-criterion: sha256:9c4167dda27dc7545c4cd761d884510bdf6bce416345cf466d42bf1e84ab5758
import os
from pathlib import Path

import factpull_cli


USAGE = "usage: factpull <verb> [args]"
BUILD_LINE = "  build    Read sources, build the model, deploy and load it"


def make_root(tmp_path):
    root = tmp_path / "toolroot"
    (root / "gen").mkdir(parents=True)
    return root


def test_version_flag_prints_version_and_returns_zero(tmp_path, capsys):
    make_root(tmp_path)
    rc = factpull_cli.main(["-V"])
    out = capsys.readouterr().out
    assert "factpull 0.1.0" in out.splitlines()
    assert rc == 0


def test_no_arguments_prints_usage_and_returns_zero(tmp_path, capsys):
    make_root(tmp_path)
    rc = factpull_cli.main([])
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines, "expected usage output on stdout"
    assert lines[0] == USAGE
    assert BUILD_LINE in lines[1:]
    assert rc == 0


def test_unknown_verb_reports_to_stderr_and_returns_three(tmp_path, capsys):
    root = make_root(tmp_path)
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    captured = capsys.readouterr()
    assert "factpull: unknown verb frobnicate" in captured.err
    assert USAGE in captured.err
    assert rc == 3


def test_missing_module_reports_cannot_load_and_returns_three(tmp_path, capsys):
    root = make_root(tmp_path)
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    err = capsys.readouterr().err
    prefix = "factpull: cannot load query-task: no module query_task in "
    candidates = {
        str(root / "gen" / "query-task"),
        os.path.join(str(root), "gen", "query-task"),
        str(root) + "/gen/query-task",
        str(Path(root).resolve() / "gen" / "query-task"),
        os.path.realpath(str(root)) + "/gen/query-task",
    }
    assert any(prefix + c in err for c in candidates), err
    assert rc == 3