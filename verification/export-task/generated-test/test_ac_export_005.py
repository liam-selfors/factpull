# hotdocs-criterion: sha256:797de469d8b6c35273a5db1ad54c8dae6d24ba0fe76c7b0e00e065b82b581475
import hashlib
import json
import os
import stat
import sys

import export_task


def make_workspace(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "factpull.toml").write_text("", encoding="utf-8")
    project = root / "model"
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text("", encoding="utf-8")
    return root


def make_fake_dmt(tmp_path):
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
        "    if args and args[0] == 'dbt':\n"
        "        os.makedirs(out, exist_ok=True)\n"
        "        files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        "        for rel in files.split(','):\n"
        "            if not rel:\n"
        "                continue\n"
        "            p = os.path.join(out, rel)\n"
        "            d = os.path.dirname(p)\n"
        "            if d:\n"
        "                os.makedirs(d, exist_ok=True)\n"
        "            with open(p, 'w', encoding='utf-8', newline='') as f:\n"
        "                f.write('generated ' + rel + '\\n')\n"
        "    else:\n"
        "        d = os.path.dirname(out)\n"
        "        if d:\n"
        "            os.makedirs(d, exist_ok=True)\n"
        "        with open(out, 'w', encoding='utf-8') as f:\n"
        "            f.write('diagram')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def test_conflict_refuses_and_changes_nothing(tmp_path, monkeypatch, capsys):
    fake, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml,models/main/stg_a.sql")
    w = make_workspace(tmp_path / "w")
    d = tmp_path / "d"
    (d / "sources").mkdir(parents=True)
    (d / "sources" / "main.yml").write_bytes(b"# my sources\n")

    rc = export_task.main(["export", "dbt", "--out", str(d), "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 3
    assert captured.out == ""
    assert captured.err == (
        "factpull: not replacing files in "
        + str(d)
        + " that Factpull did not write or that changed since: sources/main.yml\n"
    )
    assert (d / "sources" / "main.yml").read_bytes() == b"# my sources\n"
    assert not (d / "models").exists()
    assert not (d / ".factpull-dbt.json").exists()


def test_default_folder_without_manifest_removes_stale_files(tmp_path, monkeypatch, capsys):
    fake, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")
    w2 = make_workspace(tmp_path / "w2")
    out = w2 / "exports" / "dbt"
    (out / "sources").mkdir(parents=True)
    (out / "models" / "main").mkdir(parents=True)
    (out / "sources" / "main.yml").write_bytes(b"old\n")
    (out / "models" / "main" / "stg_gone.sql").write_bytes(b"old\n")

    rc = export_task.main(["export", "dbt", "--workspace", str(w2)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    assert captured.out == (
        "Wrote "
        + str(w2)
        + "/exports/dbt\nRemoved 1 file(s) no longer exported: models/main/stg_gone.sql\n"
    )
    assert (out / "sources" / "main.yml").read_bytes() == b"generated sources/main.yml\n"
    assert not (out / "models" / "main" / "stg_gone.sql").exists()


def test_manifest_paths_outside_out_are_ignored(tmp_path, monkeypatch, capsys):
    fake, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")
    w3 = make_workspace(tmp_path / "w3")
    parent = tmp_path / "s3"
    d3 = parent / "d3"
    d3.mkdir(parents=True)
    outside = parent / "outside.txt"
    outside.write_bytes(b"x\n")
    sha = hashlib.sha256(b"x\n").hexdigest()
    manifest = {"files": {"../outside.txt": sha, "/abs.txt": sha}}
    (d3 / ".factpull-dbt.json").write_text(json.dumps(manifest), encoding="utf-8")

    rc = export_task.main(["export", "dbt", "--out", str(d3), "--workspace", str(w3)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    assert captured.out == "Wrote " + str(d3) + "\n"
    assert outside.read_bytes() == b"x\n"
    written = json.loads((d3 / ".factpull-dbt.json").read_text(encoding="utf-8"))
    assert isinstance(written, dict)
    assert sorted(written["files"].keys()) == ["sources/main.yml"]