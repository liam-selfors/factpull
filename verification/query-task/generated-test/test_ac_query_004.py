# hotdocs-criterion: sha256:edada9ce7dbe3b4c5613258a1b4bbe94954b6a65040ea12cce804683fa61a095
import os

import pytest

import query_task


USAGE = "factpull: usage: factpull query SQL [--workspace DIR] [--no-header]\n"


def _has_workspace_above(start):
    current = os.path.abspath(start)
    while True:
        if os.path.isfile(os.path.join(current, "factpull.toml")):
            return True
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


@pytest.mark.parametrize(
    "argv",
    [
        ["query"],
        ["query", "--no-header"],
        ["query", "select 1", "--workspace"],
        ["query", "select 1", "--bogus"],
        ["query", "select 1", "select 2"],
    ],
)
def test_malformed_arguments_print_usage_and_return_3(argv, tmp_path, monkeypatch, capsys):
    workdir = tmp_path / "nowhere"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    if _has_workspace_above(str(workdir)):
        pytest.skip("a factpull.toml exists above the temporary directory")

    capsys.readouterr()
    result = query_task.main(list(argv))
    captured = capsys.readouterr()

    assert result == 3
    assert captured.out == ""
    assert captured.err == USAGE