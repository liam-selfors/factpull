# hotdocs-criterion: sha256:ed43678cb236ef2ce635ea6a82651a00db9e6e3808c46014a213a90fd1902a8b
import os
import stat
import sys

import export_task


def _write_fake_dmt(directory, log_path):
    script_path = os.path.join(directory, "fake_dmt")
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "args = sys.argv[1:]\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(' '.join(args) + '\\n')\n"
        "out = args[args.index('--out') + 1] if '--out' in args else None\n"
        "if args and args[0] == 'erd' and out is not None:\n"
        "    with open(out, 'w', encoding='utf-8') as f:\n"
        "        f.write('diagram')\n"
        "elif args and args[0] == 'dbt' and out is not None:\n"
        "    os.makedirs(out, exist_ok=True)\n"
        "    files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        "    for rel in files.split(','):\n"
        "        if not rel:\n"
        "            continue\n"
        "        p = os.path.join(out, rel)\n"
        "        parent = os.path.dirname(p)\n"
        "        if parent:\n"
        "            os.makedirs(parent, exist_ok=True)\n"
        "        with open(p, 'w', encoding='utf-8') as f:\n"
        "            f.write('generated ' + rel + '\\n')\n"
        "sys.exit(0)\n"
    )
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(source)
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def _log_lines(log_path):
    with open(log_path, "r", encoding="utf-8") as f:
        return [line for line in f.read().split("\n") if line != ""]


def test_ac_export_002_main_runs_steps_and_reports_written_path(tmp_path, monkeypatch, capsys):
    base = os.path.realpath(str(tmp_path))

    w = os.path.join(base, "w")
    os.makedirs(w)
    with open(os.path.join(w, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write("")
    model = os.path.join(w, "model")
    os.makedirs(model)
    with open(os.path.join(model, "dmt_project.yml"), "w", encoding="utf-8") as f:
        f.write("")

    tools = os.path.join(base, "tools")
    os.makedirs(tools)
    log_path = os.path.join(base, "dmt.log")
    fake_dmt = _write_fake_dmt(tools, log_path)

    monkeypatch.setenv("FACTPULL_DMT", fake_dmt)
    monkeypatch.delenv("FAKE_DBT_FILES", raising=False)

    elsewhere = os.path.join(base, "elsewhere")
    os.makedirs(elsewhere)
    monkeypatch.chdir(elsewhere)

    # Scenario 1: erd with defaults
    capsys.readouterr()
    rc = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()
    erd_path = os.path.join(w, "exports", "erd.mmd")
    assert rc == 0, captured.err
    assert captured.out == "Wrote " + erd_path + "\n"
    with open(erd_path, "r", encoding="utf-8") as f:
        assert f.read() == "diagram"
    lines = _log_lines(log_path)
    assert lines == ["erd export --format mermaid --out " + erd_path]

    # Scenario 2: erd with --format dbml and relative --out from current directory c
    c = os.path.join(base, "c")
    os.makedirs(c)
    monkeypatch.chdir(c)
    c_actual = os.getcwd()
    rc = export_task.main(
        ["export", "erd", "--format", "dbml", "--out", "out/d.dbml", "--workspace", w]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    lines = _log_lines(log_path)
    expected_out = os.path.join(c_actual, "out", "d.dbml")
    assert lines[-1] == "erd export --format dbml --out " + expected_out

    # Scenario 3: dbt with --contracts
    monkeypatch.chdir(elsewhere)
    rc = export_task.main(["export", "dbt", "--contracts", "--workspace", w])
    captured = capsys.readouterr()
    dbt_out = os.path.join(w, "exports", "dbt")
    assert rc == 0, captured.err
    assert captured.out == "Wrote " + dbt_out + "\n"
    lines = _log_lines(log_path)
    last = lines[-1]
    prefix = "dbt export --out "
    suffix = " --contracts"
    assert last.startswith(prefix), last
    assert last.endswith(suffix), last
    temp_dir = last[len(prefix):len(last) - len(suffix)]
    assert temp_dir != ""
    assert not os.path.exists(temp_dir)
    with open(os.path.join(dbt_out, "sources", "main.yml"), "r", encoding="utf-8") as f:
        assert f.read() == "generated sources/main.yml\n"