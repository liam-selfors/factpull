# hotdocs-criterion: sha256:c692b3b3115e5b70a36c4fcefc6433ced9b3ae2b5347b1670da348e5f8ce70a9
import os
import stat
import sys

import pytest

import export_task


USAGE = (
    "factpull: usage: factpull export erd [--format mermaid|dbml|plantuml|dot|svg]"
    " [--out FILE] [--workspace DIR] | factpull export dbt [--out DIR]"
    " [--contracts] [--workspace DIR]\n"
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
        "out = None\n"
        "if '--out' in args:\n"
        "    i = args.index('--out')\n"
        "    if i + 1 < len(args):\n"
        "        out = args[i + 1]\n"
        "if out is not None and args and args[0] == 'erd':\n"
        "    parent = os.path.dirname(out)\n"
        "    if parent:\n"
        "        os.makedirs(parent, exist_ok=True)\n"
        "    with open(out, 'w', encoding='utf-8') as f:\n"
        "        f.write('diagram')\n"
        "if out is not None and args and args[0] == 'dbt':\n"
        "    os.makedirs(out, exist_ok=True)\n"
        "    files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        "    for rel in [p for p in files.split(',') if p]:\n"
        "        target = os.path.join(out, rel)\n"
        "        os.makedirs(os.path.dirname(target) or out, exist_ok=True)\n"
        "        with open(target, 'w', encoding='utf-8') as f:\n"
        "            f.write('generated ' + rel + '\\n')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    project = ws / "model"
    project.mkdir()
    (project / "dmt_project.yml").write_text("", encoding="utf-8")
    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.delenv("FAKE_DBT_FILES", raising=False)
    monkeypatch.chdir(ws)
    return {"ws": ws, "log": log_path}


@pytest.mark.parametrize("argv", BAD_ARGVS, ids=[" ".join(a) for a in BAD_ARGVS])
def test_rejected_arguments_print_usage_and_return_3(argv, workspace, capsys):
    ws = workspace["ws"]
    before = sorted(str(p.relative_to(ws)) for p in ws.rglob("*"))

    result = export_task.main(list(argv), repo_root=os.getcwd())

    captured = capsys.readouterr()
    assert result == 3
    assert captured.out == ""
    assert captured.err == USAGE

    # Arguments are checked before anything else: dmt never ran, nothing written.
    assert not workspace["log"].exists()
    after = sorted(str(p.relative_to(ws)) for p in ws.rglob("*"))
    assert after == before