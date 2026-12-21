# hotdocs-criterion: sha256:f879c4e73799861fe04a8cf231ee7a80bf8595549c1512beb7805c5051d2d123
"""AC-EXPORT-001: main rejects unacceptable argument lists with the usage line and exit 3."""

import os
import stat
import sys

import pytest

import export_task


USAGE = (
    "factpull: usage: factpull export erd [--format mermaid|dbml|plantuml|dot|svg]"
    " [--out FILE] [--workspace DIR] | factpull export dbt [--out DIR] [--contracts]"
    " [--workspace DIR]\n"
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
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(' '.join(args) + '\\n')\n"
        "if '--out' in args:\n"
        "    out = args[args.index('--out') + 1]\n"
        "    if args and args[0] == 'dbt':\n"
        "        os.makedirs(out, exist_ok=True)\n"
        "    else:\n"
        "        parent = os.path.dirname(out)\n"
        "        if parent:\n"
        "            os.makedirs(parent, exist_ok=True)\n"
        "        with open(out, 'w', encoding='utf-8') as f:\n"
        "            f.write('diagram')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_workspace(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("", encoding="utf-8")
    project = workspace / "model"
    project.mkdir()
    (project / "dmt_project.yml").write_text("", encoding="utf-8")
    return workspace


@pytest.mark.parametrize("argv", BAD_ARGVS, ids=[" ".join(a) for a in BAD_ARGVS])
def test_bad_arguments_print_usage_and_return_3(argv, tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path)
    workspace = _make_workspace(tmp_path)
    monkeypatch.setenv(export_task.DMT_ENV, str(script))
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.chdir(workspace)

    capsys.readouterr()
    result = export_task.main(list(argv), repo_root=str(tmp_path))
    captured = capsys.readouterr()

    assert result == 3
    assert captured.out == ""
    assert captured.err == USAGE
    # Arguments are checked before anything else is read or run.
    assert not log_path.exists()
    assert not (workspace / "exports").exists()
    assert not os.path.exists(os.path.join(str(workspace), "a"))
    assert not os.path.exists(os.path.join(str(workspace), "b"))