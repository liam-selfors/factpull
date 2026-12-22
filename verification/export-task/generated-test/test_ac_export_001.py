# hotdocs-criterion: sha256:b32d26b94bf7f297223dec3450f3368a6c74a5a06648b526072728824d25e437
import os
import stat
import sys

import pytest

import export_task


USAGE = (
    "factpull: usage: factpull export erd "
    "[--format mermaid|dbml|plantuml|dot|svg] [--out FILE] [--workspace DIR] "
    "| factpull export dbt [--out DIR] [--contracts] [--workspace DIR]\n"
)

BAD_ARGVS = [
    ["export"],
    ["export", "pdf"],
    ["export", "erd", "--format", "png"],
    ["export", "erd", "--format"],
    ["export", "erd", "--out", "a", "--out", "b"],
    ["export", "dbt", "--format", "dbml"],
    ["export", "erd", "extra"],
]


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(' '.join(sys.argv[1:]) + '\\n')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


@pytest.mark.parametrize("argv", BAD_ARGVS, ids=lambda a: " ".join(a))
def test_bad_arguments_print_usage_and_return_3(argv, tmp_path, monkeypatch, capsys):
    # A valid workspace and project exist, so only the argument check can refuse.
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("", encoding="utf-8")
    project = workspace / "model"
    project.mkdir()
    (project / "dmt_project.yml").write_text("", encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    fake_dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(workspace)

    before = sorted(os.listdir(workspace))

    result = export_task.main(list(argv), repo_root=str(repo_root))
    captured = capsys.readouterr()

    assert result == 3
    assert captured.out == ""
    assert captured.err == USAGE

    # Nothing was run or written.
    assert not log_path.exists()
    assert sorted(os.listdir(workspace)) == before
    assert not (workspace / "exports").exists()