# hotdocs-criterion: sha256:21a6466f5cf9a20157b1e109d80ace4f90aa8c3322cb37280284b11445dd5248
import os
from pathlib import Path

import factpull_cli


USAGE = "usage: factpull <verb> [args]"


def make_root(tmp_path):
    root = tmp_path / "toolroot"
    (root / "gen").mkdir(parents=True)
    return root


def test_version_flag(tmp_path, capsys):
    make_root(tmp_path)
    rc = factpull_cli.main(["-V"])
    out = capsys.readouterr().out
    assert rc == 0
    assert out.strip() == "factpull " + factpull_cli.version()


def test_help_no_arguments(tmp_path, capsys):
    make_root(tmp_path)
    rc = factpull_cli.main([])
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    assert lines, "no output"
    assert lines[0] == USAGE
    later = lines[1:]
    build_line = "  build" + " " * 10 + "Read sources, build the model, deploy and load it"
    disc_line = "  discrepancies  List open discrepancies with their evidence"
    assert build_line in later
    assert disc_line in later


def test_unknown_verb(tmp_path, capsys):
    root = make_root(tmp_path)
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    assert "factpull: unknown verb frobnicate" in err
    assert USAGE in err


def test_load_failure_missing_module(tmp_path, capsys):
    root = make_root(tmp_path)
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    err = capsys.readouterr().err
    assert rc == 3
    prefix = "factpull: cannot load query-task: no module query_task in "
    assert prefix in err
    candidates = {
        os.path.join(str(root), "gen", "query-task"),
        str(root / "gen" / "query-task"),
        os.path.join(str(Path(root).resolve()), "gen", "query-task"),
        str(Path(root).resolve() / "gen" / "query-task"),
    }
    assert any(prefix + c in err for c in candidates), err