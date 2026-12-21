# hotdocs-criterion: sha256:65576017616e042c64b27ca7c4f32bc02168a0108c27f23a2b99243fc6898c6b
"""AC-FPCLI-002: version, help, unknown-verb and load-failure handling of main()."""

import os

import factpull_cli


def _make_root(tmp_path):
    root = tmp_path / "toolroot"
    (root / "gen").mkdir(parents=True)
    return root


def test_version_flag(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["-V"], tool_root=str(root))
    out = capsys.readouterr().out
    assert rc == 0
    assert out.strip() == "factpull 0.1.0a2"
    assert out.splitlines()[0] == "factpull 0.1.0a2"


def test_no_arguments_prints_usage(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main([], tool_root=str(root))
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    assert lines, "expected usage output on stdout"
    assert lines[0] == "usage: factpull <verb> [args]"
    assert (
        "  build    Read sources, build the model, deploy and load it" in lines[1:]
    )


def test_unknown_verb(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    assert "factpull: unknown verb frobnicate" in err
    assert "usage: factpull <verb> [args]" in err


def test_missing_component_module(tmp_path, capsys):
    root = _make_root(tmp_path)
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    prefix = "factpull: cannot load query-task: no module query_task in "
    assert prefix in err
    expected_path = os.path.join(str(root), "gen", "query-task")
    posix_path = str(root) + "/gen/query-task"
    assert (prefix + expected_path) in err or (prefix + posix_path) in err