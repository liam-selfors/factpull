# hotdocs-criterion: sha256:06e6df3555a974218e03e62653173f157cbfc09d8ebc922018bd26d698c2e4a6
"""AC-FPCLI-002: version, help, unknown-verb and load-failure handling of main."""

import os

import factpull_cli


USAGE = "usage: factpull <verb> [args]"


def make_root(tmp_path):
    root = tmp_path / "tool-root"
    (root / "gen").mkdir(parents=True)
    return root


def test_version_flag_prints_version_and_returns_zero(tmp_path, capsys):
    make_root(tmp_path)
    rc = factpull_cli.main(["-V"])
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    assert "factpull 0.1.0a4" in lines


def test_no_arguments_prints_usage_and_returns_zero(tmp_path, capsys):
    make_root(tmp_path)
    rc = factpull_cli.main([])
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    assert lines, "expected usage output on stdout"
    assert lines[0] == USAGE
    expected = "  build    Read sources, build the model, deploy and load it"
    assert expected in lines[1:]


def test_unknown_verb_reports_error_and_returns_three(tmp_path, capsys):
    root = make_root(tmp_path)
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    assert "factpull: unknown verb frobnicate" in err
    assert USAGE in err
    assert err.index("factpull: unknown verb frobnicate") < err.index(USAGE)


def test_missing_module_reports_load_failure_and_returns_three(tmp_path, capsys):
    root = make_root(tmp_path)
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    prefix = "factpull: cannot load query-task: no module query_task in "
    assert prefix in err
    candidates = {
        str(root) + "/gen/query-task",
        os.path.join(str(root), "gen", "query-task"),
    }
    assert any(prefix + c in err for c in candidates), err