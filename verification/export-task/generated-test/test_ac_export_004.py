# hotdocs-criterion: sha256:71d74f0472eaa3e9ac6877388677f79afd2c76efcb79bc1d3a5afc27a2c01e09
import hashlib
import json
import os
import stat
import sys

import export_task


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    script = tmp_path / "fake_dmt"
    code = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "with open(" + repr(log) + ", 'a') as f:\n"
        "    f.write(' '.join(args) + '\\n')\n"
        "if '--out' in args:\n"
        "    out = args[args.index('--out') + 1]\n"
        "    if args and args[0] == 'dbt':\n"
        "        os.makedirs(out, exist_ok=True)\n"
        "        files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        "        for p in files.split(','):\n"
        "            if not p:\n"
        "                continue\n"
        "            path = os.path.join(out, p)\n"
        "            parent = os.path.dirname(path)\n"
        "            if parent:\n"
        "                os.makedirs(parent, exist_ok=True)\n"
        "            with open(path, 'wb') as g:\n"
        "                g.write(('generated ' + p + '\\n').encode('utf-8'))\n"
        "    else:\n"
        "        parent = os.path.dirname(out)\n"
        "        if parent:\n"
        "            os.makedirs(parent, exist_ok=True)\n"
        "        with open(out, 'w') as g:\n"
        "            g.write('diagram')\n"
        "sys.exit(0)\n"
    )
    script.write_text(code)
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def make_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("")
    project = w / "model"
    project.mkdir()
    (project / "dmt_project.yml").write_text("")
    return str(w)


def read_manifest(d):
    with open(os.path.join(d, ".factpull-dbt.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def test_ac_export_004(tmp_path, monkeypatch, capsys):
    dmt, log = make_fake_dmt(tmp_path)
    w = make_workspace(tmp_path)
    d = os.path.abspath(str(tmp_path / "d"))
    os.makedirs(d)
    with open(os.path.join(d, "notes.md"), "wb") as f:
        f.write(b"mine\n")

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv(
        "FAKE_DBT_FILES",
        "sources/main.yml,models/main/stg_a.sql,models/main/stg_b.sql",
    )
    argv = ["export", "dbt", "--out", d, "--workspace", w]

    # First export
    rc = export_task.main(list(argv))
    out = capsys.readouterr().out
    assert rc == 0
    assert out == "Wrote " + d + "\n"
    three = ["sources/main.yml", "models/main/stg_a.sql", "models/main/stg_b.sql"]
    with open(os.path.join(d, "notes.md"), "rb") as f:
        assert f.read() == b"mine\n"
    for p in three:
        with open(os.path.join(d, p), "rb") as f:
            assert f.read() == ("generated " + p + "\n").encode("utf-8")
    assert read_manifest(d) == {"files": {p: sha("generated " + p + "\n") for p in three}}
    assert os.path.isfile(log)

    # Second export: two files no longer exported
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml,models/other/stg_a.sql")
    rc = export_task.main(list(argv))
    out = capsys.readouterr().out
    assert rc == 0
    assert out == (
        "Wrote " + d + "\n"
        "Removed 2 file(s) no longer exported: models/main/stg_a.sql, models/main/stg_b.sql\n"
    )
    assert not os.path.exists(os.path.join(d, "models", "main"))
    assert os.path.isfile(os.path.join(d, "models", "other", "stg_a.sql"))
    assert os.path.isfile(os.path.join(d, "notes.md"))
    manifest = read_manifest(d)
    assert sorted(manifest["files"].keys()) == ["models/other/stg_a.sql", "sources/main.yml"]

    # Third export: a person edited a file Factpull wrote
    with open(os.path.join(d, "models", "other", "stg_a.sql"), "wb") as f:
        f.write(b"edited\n")
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")
    rc = export_task.main(list(argv))
    out = capsys.readouterr().out
    assert rc == 0
    assert out == (
        "Wrote " + d + "\n"
        "Kept models/other/stg_a.sql: changed since Factpull wrote it\n"
    )
    with open(os.path.join(d, "models", "other", "stg_a.sql"), "rb") as f:
        assert f.read() == b"edited\n"
    manifest = read_manifest(d)
    assert sorted(manifest["files"].keys()) == ["sources/main.yml"]