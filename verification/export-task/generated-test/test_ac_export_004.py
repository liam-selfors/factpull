# hotdocs-criterion: sha256:ec5f7d9b40d7c1cfc98238aab99fd80269d15bf74314681c68876630a8017d2a
import hashlib
import json
import os
import stat
import sys

import export_task


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(' '.join(args) + '\\n')\n"
        "if '--out' in args:\n"
        "    out = args[args.index('--out') + 1]\n"
        "    if args[:1] == ['dbt']:\n"
        "        os.makedirs(out, exist_ok=True)\n"
        "        files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        "        for p in files.split(','):\n"
        "            if not p:\n"
        "                continue\n"
        "            target = os.path.join(out, *p.split('/'))\n"
        "            os.makedirs(os.path.dirname(target), exist_ok=True)\n"
        "            with open(target, 'w', encoding='utf-8', newline='') as g:\n"
        "                g.write('generated ' + p + '\\n')\n"
        "    elif args[:1] == ['erd']:\n"
        "        parent = os.path.dirname(out)\n"
        "        if parent:\n"
        "            os.makedirs(parent, exist_ok=True)\n"
        "        with open(out, 'w', encoding='utf-8') as g:\n"
        "            g.write('diagram')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _read_manifest(d):
    with open(os.path.join(str(d), ".factpull-dbt.json"), encoding="utf-8") as f:
        return json.load(f)


def test_ac_export_004_dbt_export_changes_only_own_files(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / "model").mkdir()
    (w / "model" / "dmt_project.yml").write_text("", encoding="utf-8")

    script, log_path = _write_fake_dmt(tmp_path)

    d = tmp_path / "d"
    d.mkdir()
    (d / "notes.md").write_text("mine\n", encoding="utf-8")

    run_dir = tmp_path / "cwd"
    run_dir.mkdir()
    monkeypatch.chdir(run_dir)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    argv = ["export", "dbt", "--out", str(d), "--workspace", str(w)]

    # First export
    three = ["sources/main.yml", "models/main/stg_a.sql", "models/main/stg_b.sql"]
    monkeypatch.setenv("FAKE_DBT_FILES", ",".join(three))
    capsys.readouterr()
    rc = export_task.main(list(argv))
    out = capsys.readouterr().out
    assert rc == 0
    assert out == "Wrote " + str(d) + "\n"
    assert (d / "notes.md").read_text(encoding="utf-8") == "mine\n"
    for p in three:
        f = d.joinpath(*p.split("/"))
        assert f.is_file(), p
        assert f.read_text(encoding="utf-8") == "generated " + p + "\n"
    assert _read_manifest(d) == {"files": {p: _sha("generated " + p + "\n") for p in three}}
    assert log_path.is_file()

    # Second export: two files dropped, one moved
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml,models/other/stg_a.sql")
    rc = export_task.main(list(argv))
    out = capsys.readouterr().out
    assert rc == 0
    assert out == (
        "Wrote " + str(d) + "\n"
        "Removed 2 file(s) no longer exported: models/main/stg_a.sql, models/main/stg_b.sql\n"
    )
    assert not (d / "models" / "main").exists()
    assert (d / "models" / "other" / "stg_a.sql").is_file()
    assert (d / "notes.md").is_file()
    assert (d / "notes.md").read_text(encoding="utf-8") == "mine\n"
    manifest = _read_manifest(d)
    assert sorted(manifest["files"].keys()) == ["models/other/stg_a.sql", "sources/main.yml"]

    # Third export: a person edited a file Factpull wrote
    (d / "models" / "other" / "stg_a.sql").write_text("edited\n", encoding="utf-8")
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")
    rc = export_task.main(list(argv))
    out = capsys.readouterr().out
    assert rc == 0
    assert out == (
        "Wrote " + str(d) + "\n"
        "Kept models/other/stg_a.sql: changed since Factpull wrote it\n"
    )
    assert (d / "models" / "other" / "stg_a.sql").read_text(encoding="utf-8") == "edited\n"
    manifest = _read_manifest(d)
    assert sorted(manifest["files"].keys()) == ["sources/main.yml"]
    assert (d / "notes.md").read_text(encoding="utf-8") == "mine\n"