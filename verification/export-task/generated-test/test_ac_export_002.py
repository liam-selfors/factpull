# hotdocs-criterion: sha256:e2aef281d6c52e34077de1b481313fa2c904b604fb2b7dcfa46c1d508ba0cee5
import os
import stat
import sys
from pathlib import Path

import export_task


def _repo_root():
    gen = next(p for p in Path(export_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _make_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(' '.join(args) + '\\n')\n"
        "if '--out' in args:\n"
        "    out = args[args.index('--out') + 1]\n"
        "    if args and args[0] == 'erd':\n"
        "        parent = os.path.dirname(out)\n"
        "        if parent:\n"
        "            os.makedirs(parent, exist_ok=True)\n"
        "        with open(out, 'w', encoding='utf-8') as fh:\n"
        "            fh.write('diagram')\n"
        "    elif args and args[0] == 'dbt':\n"
        "        os.makedirs(out, exist_ok=True)\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _log_lines(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def test_ac_export_002(tmp_path, monkeypatch, capsys):
    repo_root = _repo_root()

    w_path = tmp_path / "w"
    w_path.mkdir()
    (w_path / "factpull.toml").write_text("", encoding="utf-8")
    (w_path / "model").mkdir()
    (w_path / "model" / "dmt_project.yml").write_text("", encoding="utf-8")
    w = str(w_path)

    log_path = tmp_path / "dmt.log"
    fake = _make_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    c_path = tmp_path / "c"
    c_path.mkdir()
    monkeypatch.chdir(c_path)

    # Scenario 1: default erd export
    capsys.readouterr()
    rc = export_task.main(["export", "erd", "--workspace", w], repo_root=repo_root)
    out = capsys.readouterr().out
    expected_path = os.path.join(w, "exports", "erd.mmd")
    assert rc == 0
    assert out == "Wrote " + expected_path + "\n"
    assert Path(expected_path).read_text(encoding="utf-8") == "diagram"
    lines = _log_lines(log_path)
    assert len(lines) == 1
    assert lines[0] == "erd export --format mermaid --out " + expected_path

    # Scenario 2: --format dbml and relative --out from current directory c
    c = os.getcwd()
    capsys.readouterr()
    rc = export_task.main(
        ["export", "erd", "--format", "dbml", "--out", "out/d.dbml", "--workspace", w],
        repo_root=repo_root,
    )
    capsys.readouterr()
    assert rc == 0
    lines = _log_lines(log_path)
    assert lines[-1] == "erd export --format dbml --out " + os.path.join(c, "out", "d.dbml")

    # Scenario 3: dbt export with --contracts
    capsys.readouterr()
    rc = export_task.main(["export", "dbt", "--contracts", "--workspace", w], repo_root=repo_root)
    out = capsys.readouterr().out
    dbt_path = os.path.join(w, "exports", "dbt")
    assert rc == 0
    assert out == "Wrote " + dbt_path + "\n"
    lines = _log_lines(log_path)
    assert lines[-1] == "dbt export --out " + dbt_path + " --overwrite --contracts"