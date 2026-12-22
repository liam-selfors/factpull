# hotdocs-criterion: sha256:b3658404d91300d8eda6b8735d2a4c5d69a7196fbdbb43d23ca22f7243506dc5
import hashlib
import json
import os
import stat
import sys

import pytest

import export_task


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _read(path):
    return path.read_bytes().decode("utf-8")


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt_calls.log"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(' '.join(args) + '\\n')\n"
        "out = args[args.index('--out') + 1] if '--out' in args else None\n"
        "if args and args[0] == 'dbt':\n"
        "    if out is not None:\n"
        "        os.makedirs(out, exist_ok=True)\n"
        "        files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        "        for rel in files.split(','):\n"
        "            if not rel:\n"
        "                continue\n"
        "            p = os.path.join(out, rel)\n"
        "            d = os.path.dirname(p)\n"
        "            if d:\n"
        "                os.makedirs(d, exist_ok=True)\n"
        "            with open(p, 'wb') as f:\n"
        "                f.write(('generated ' + rel + '\\n').encode('utf-8'))\n"
        "else:\n"
        "    if out is not None:\n"
        "        with open(out, 'w', encoding='utf-8') as f:\n"
        "            f.write('diagram')\n"
        "sys.exit(0)\n"
    )
    script.write_bytes(source.encode("utf-8"))
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _make_workspace(path):
    path.mkdir(parents=True, exist_ok=True)
    (path / "factpull.toml").write_bytes(b"")
    project = path / "model"
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_bytes(b"")
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.chdir(tmp_path)
    return {"tmp": tmp_path, "log": log_path}


def _manifest_files(out_dir):
    data = json.loads(_read(out_dir / ".factpull-dbt.json"))
    return data["files"]


def test_conflict_with_foreign_file_changes_nothing(env, monkeypatch, capsys):
    tmp = env["tmp"]
    w = _make_workspace(tmp / "w")
    d = tmp / "d"
    _write(d / "sources" / "main.yml", "# my sources\n")
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml,models/main/stg_a.sql")

    capsys.readouterr()
    rc = export_task.main(["export", "dbt", "--out", str(d), "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert rc == 3
    assert out == ""
    assert err == (
        "factpull: not replacing files in " + str(d)
        + " that Factpull did not write or that changed since: sources/main.yml\n"
    )
    assert _read(d / "sources" / "main.yml") == "# my sources\n"
    assert not (d / "models").exists()
    assert not (d / ".factpull-dbt.json").exists()


def test_default_folder_without_manifest_deletes_nothing(env, monkeypatch, capsys):
    tmp = env["tmp"]
    w2 = _make_workspace(tmp / "w2")
    out_dir = w2 / "exports" / "dbt"
    _write(out_dir / "sources" / "main.yml", "old\n")
    _write(out_dir / "models" / "main" / "stg_gone.sql", "old\n")
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")

    capsys.readouterr()
    rc = export_task.main(["export", "dbt", "--workspace", str(w2)])
    out, err = capsys.readouterr()

    assert rc == 0, err
    assert out == (
        "Wrote " + str(w2) + "/exports/dbt\n"
        "Not removed models/main/stg_gone.sql: written before Factpull kept a manifest\n"
    )
    assert _read(out_dir / "sources" / "main.yml") == "generated sources/main.yml\n"
    assert _read(out_dir / "models" / "main" / "stg_gone.sql") == "old\n"
    files = _manifest_files(out_dir)
    assert sorted(files.keys()) == ["sources/main.yml"]
    assert files["sources/main.yml"] == _sha(b"generated sources/main.yml\n")


def test_default_folder_keeps_persons_readme_across_exports(env, monkeypatch, capsys):
    tmp = env["tmp"]
    w4 = _make_workspace(tmp / "w4")
    out_dir = w4 / "exports" / "dbt"
    _write(out_dir / "sources" / "main.yml", "old\n")
    _write(out_dir / "README.md", "# notes\n")
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")

    capsys.readouterr()
    rc1 = export_task.main(["export", "dbt", "--workspace", str(w4)])
    out1, err1 = capsys.readouterr()
    assert rc1 == 0, err1

    rc2 = export_task.main(["export", "dbt", "--workspace", str(w4)])
    out2, err2 = capsys.readouterr()
    assert rc2 == 0, err2
    assert out2 == "Wrote " + str(w4) + "/exports/dbt\n"
    assert _read(out_dir / "README.md") == "# notes\n"


def test_manifest_paths_outside_out_are_ignored(env, monkeypatch, capsys):
    tmp = env["tmp"]
    w3 = _make_workspace(tmp / "w3")
    parent = tmp / "place"
    d3 = parent / "d3"
    d3.mkdir(parents=True)
    _write(parent / "outside.txt", "x\n")
    sha_x = _sha(b"x\n")
    manifest = {"files": {"../outside.txt": sha_x, "/abs.txt": sha_x}}
    _write(d3 / ".factpull-dbt.json", json.dumps(manifest, indent=2) + "\n")
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")

    capsys.readouterr()
    rc = export_task.main(["export", "dbt", "--out", str(d3), "--workspace", str(w3)])
    out, err = capsys.readouterr()

    assert rc == 0, err
    assert out == "Wrote " + str(d3) + "\n"
    assert (parent / "outside.txt").is_file()
    assert _read(parent / "outside.txt") == "x\n"
    files = _manifest_files(d3)
    assert sorted(files.keys()) == ["sources/main.yml"]