# hotdocs-criterion: sha256:19b8af022cee300eb91acf45c4da5e624dc965008874e792a63689deef7c1315
import os
from pathlib import Path

import pytest

import factpull_cli


USAGE = "usage: factpull <verb> [args]"


@pytest.fixture
def root(tmp_path):
    tool_root = tmp_path / "toolroot"
    (tool_root / "gen").mkdir(parents=True)
    return tool_root


def test_version_flag_prints_version_and_returns_zero(root, capsys):
    rc = factpull_cli.main(["-V"])
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.out.strip() == "factpull 0.1.0a1"


def test_no_arguments_prints_usage_and_verbs_and_returns_zero(root, capsys):
    rc = factpull_cli.main([])
    captured = capsys.readouterr()
    assert rc == 0
    lines = captured.out.splitlines()
    assert lines, "expected usage output on stdout"
    assert lines[0] == USAGE
    assert "  build    Read sources, build the model, deploy and load it" in lines[1:]


def test_unknown_verb_reports_error_and_usage_on_stderr_and_returns_three(root, capsys):
    rc = factpull_cli.main(["frobnicate"], tool_root=str(root))
    captured = capsys.readouterr()
    assert rc == 3
    assert "factpull: unknown verb frobnicate" in captured.err
    assert USAGE in captured.err
    assert captured.err.index("factpull: unknown verb frobnicate") < captured.err.index(USAGE)


def test_missing_module_reports_load_failure_on_stderr_and_returns_three(root, capsys):
    rc = factpull_cli.main(["query", "select 1"], tool_root=str(root))
    captured = capsys.readouterr()
    assert rc == 3
    prefix = "factpull: cannot load query-task: no module query_task in "
    assert prefix in captured.err
    candidates = {
        prefix + str(root) + "/gen/query-task",
        prefix + os.path.join(str(root), "gen", "query-task"),
        prefix + str(Path(root).resolve() / "gen" / "query-task"),
    }
    assert any(candidate in captured.err for candidate in candidates), captured.err