# hotdocs-criterion: sha256:546e8d4b3de9dcccc6b3d8acb338bf398e8bf1e96df25161788463dd163170df
import os
import stat
import sys

import export_task


def write_fake_dmt(directory, log_path):
    script = directory / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import sys\n"
        + "LOG = " + repr(str(log_path)) + "\n"
        + "args = sys.argv[1:]\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(' '.join(args) + '\\n')\n"
        + "out = args[args.index('--out') + 1] if '--out' in args else None\n"
        + "if args[:1] == ['erd'] and out is not None:\n"
        + "    with open(out, 'w', encoding='utf-8') as f:\n"
        + "        f.write('diagram')\n"
        + "elif args[:1] == ['dbt'] and out is not None:\n"
        + "    os.makedirs(out, exist_ok=True)\n"
        + "    files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        + "    for rel in files.split(','):\n"
        + "        if not rel:\n"
        + "            continue\n"
        + "        full = os.path.join(out, rel)\n"
        + "        parent = os.path.dirname(full)\n"
        + "        if parent:\n"
        + "            os.makedirs(parent, exist_ok=True)\n"
        + "        with open(full, 'w', encoding='utf-8') as f:\n"
        + "            f.write('generated ' + rel + '\\n')\n"
        + "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def read_log_lines(log_path):
    with open(log_path, encoding="utf-8") as f:
        return [line for line in f.read().split("\n") if line != ""]


def test_ac_export_002(tmp_path, monkeypatch, capsys):
    tmp = tmp_path.resolve()

    w_path = tmp / "w"
    w_path.mkdir()
    (w_path / "factpull.toml").write_text("", encoding="utf-8")
    model = w_path / "model"
    model.mkdir()
    (model / "dmt_project.yml").write_text("", encoding="utf-8")
    w = str(w_path)

    log_path = tmp / "dmt.log"
    script = write_fake_dmt(tmp, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("FAKE_DBT_FILES", raising=False)

    c_path = tmp / "c"
    c_path.mkdir()
    monkeypatch.chdir(c_path)
    c = os.getcwd()

    # First: default erd export
    capsys.readouterr()
    rc = export_task.main(["export", "erd", "--workspace", w])
    out = capsys.readouterr().out
    erd_path = os.path.join(w, "exports", "erd.mmd")
    assert rc == 0
    assert out == "Wrote " + erd_path + "\n"
    with open(erd_path, encoding="utf-8") as f:
        assert f.read() == "diagram"
    assert read_log_lines(log_path) == [
        "erd export --format mermaid --out " + erd_path
    ]

    # Second: dbml with relative --out, from current directory c
    rc = export_task.main(
        ["export", "erd", "--format", "dbml", "--out", "out/d.dbml", "--workspace", w]
    )
    capsys.readouterr()
    assert rc == 0
    expected_out = os.path.join(c, "out", "d.dbml")
    assert read_log_lines(log_path)[-1] == (
        "erd export --format dbml --out " + expected_out
    )

    # Third: dbt export with contracts
    rc = export_task.main(["export", "dbt", "--contracts", "--workspace", w])
    out = capsys.readouterr().out
    dbt_dir = os.path.join(w, "exports", "dbt")
    assert rc == 0
    assert out == "Wrote " + dbt_dir + "\n"
    last = read_log_lines(log_path)[-1]
    prefix = "dbt export --out "
    suffix = " --contracts"
    assert last.startswith(prefix)
    assert last.endswith(suffix)
    temp_dir = last[len(prefix):len(last) - len(suffix)]
    assert temp_dir != ""
    assert os.path.abspath(temp_dir) != os.path.abspath(dbt_dir)
    assert not os.path.exists(temp_dir)
    with open(os.path.join(dbt_dir, "sources", "main.yml"), encoding="utf-8") as f:
        assert f.read() == "generated sources/main.yml\n"