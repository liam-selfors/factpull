# hotdocs-criterion: sha256:9806f9320b2fb74cdd694d40588fdd44960a5d4315afb7beecf3a31d63685a7f
import os

import factpull_cli


def _make_root(tmp_path):
    root = tmp_path / "tool-root"
    (root / "gen").mkdir(parents=True)
    return root


def test_version_flag_prints_version_and_returns_0(tmp_path, capsys):
    _make_root(tmp_path)
    rc = factpull_cli.main(["-V"])
    out = capsys.readouterr().out
    assert rc == 0
    lines = [line for line in out.splitlines() if line.strip()]
    assert lines, "nothing printed"
    assert lines[0].rstrip() == "factpull " + factpull_cli.version()


def test_no_arguments_prints_usage_and_returns_0(tmp_path, capsys):
    _make_root(tmp_path)
    rc = factpull_cli.main([])
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    assert lines, "nothing printed"
    assert lines[0] == "usage: factpull <verb> [args]"
    build_line = "  build" + " " * 10 + "Read sources, build the model, deploy and load it"
    disc_line = "  discrepancies  List open discrepancies with their evidence"
    later = [line.rstrip() for line in lines[1:]]
    assert build_line in later
    assert disc_line in later


def test_unknown_verb_reports_to_stderr_and_returns_3(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    assert "factpull: unknown verb frobnicate" in err
    assert "usage: factpull <verb> [args]" in err


def test_missing_module_reports_load_failure_and_returns_3(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    prefix = "factpull: cannot load query-task: no module query_task in "
    candidates = {
        str(root) + "/gen/query-task",
        os.path.join(str(root), "gen", "query-task"),
        os.path.realpath(str(root)) + "/gen/query-task",
        os.path.join(os.path.realpath(str(root)), "gen", "query-task"),
    }
    assert any(prefix + c in err for c in candidates), err