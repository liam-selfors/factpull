# hotdocs-criterion: sha256:3ef392a84cb29fef952facf5ec9e3c11c328eeed8ff174f7753a434324119d03
import hashlib
import json
import os
import stat
import sys

import export_task


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import sys\n"
        + "args = sys.argv[1:]\n"
        + "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(' '.join(args) + '\\n')\n"
        + "if '--out' in args:\n"
        + "    out = args[args.index('--out') + 1]\n"
        + "    if args and args[0] == 'dbt':\n"
        + "        os.makedirs(out, exist_ok=True)\n"
        + "        files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        + "        for rel in files.split(','):\n"
        + "            if not rel:\n"
        + "                continue\n"
        + "            path = os.path.join(out, rel)\n"
        + "            parent = os.path.dirname(path)\n"
        + "            if parent:\n"
        + "                os.makedirs(parent, exist_ok=True)\n"
        + "            with open(path, 'w', encoding='utf-8', newline='') as f:\n"
        + "                f.write('generated ' + rel + '\\n')\n"
        + "    else:\n"
        + "        parent = os.path.dirname(out)\n"
        + "        if parent:\n"
        + "            os.makedirs(parent, exist_ok=True)\n"
        + "        with open(out, 'w', encoding='utf-8') as f:\n"
        + "            f.write('diagram')\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def make_workspace(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "factpull.toml").write_text("", encoding="utf-8")
    project = root / "model"
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text("", encoding="utf-8")
    return root


def write_file(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def read_file(path):
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read()


def read_manifest(out_dir):
    with open(os.path.join(str(out_dir), ".factpull-dbt.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def assert_manifest_only_sources(out_dir):
    data = read_manifest(out_dir)
    assert isinstance(data, dict)
    files = data["files"]
    assert sorted(files.keys()) == ["sources/main.yml"]
    assert files["sources/main.yml"] == sha256_bytes(b"generated sources/main.yml\n")


def test_refuses_to_replace_file_not_written_by_factpull(tmp_path, monkeypatch, capsys):
    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml,models/main/stg_a.sql")
    w = make_workspace(tmp_path / "w")
    d = tmp_path / "d"
    write_file(d / "sources" / "main.yml", "# my sources\n")

    code = export_task.main(["export", "dbt", "--out", str(d), "--workspace", str(w)])
    captured = capsys.readouterr()

    assert code == 3
    assert captured.out == ""
    assert captured.err == (
        "factpull: not replacing files in " + str(d)
        + " that Factpull did not write or that changed since: sources/main.yml\n"
    )
    assert read_file(d / "sources" / "main.yml") == "# my sources\n"
    assert not (d / "models").exists()
    assert not (d / ".factpull-dbt.json").exists()


def test_upgrade_mode_replaces_and_deletes_nothing(tmp_path, monkeypatch, capsys):
    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")
    w2 = make_workspace(tmp_path / "w2")
    out = w2 / "exports" / "dbt"
    write_file(out / "sources" / "main.yml", "old\n")
    write_file(out / "models" / "main" / "stg_gone.sql", "old\n")

    code = export_task.main(["export", "dbt", "--workspace", str(w2)])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    assert captured.out == (
        "Wrote " + str(out) + "\n"
        + "Not removed models/main/stg_gone.sql: no manifest yet to tell whether Factpull wrote it\n"
    )
    assert read_file(out / "sources" / "main.yml") == "generated sources/main.yml\n"
    assert read_file(out / "models" / "main" / "stg_gone.sql") == "old\n"
    assert_manifest_only_sources(out)


def test_upgrade_then_manifest_keeps_persons_readme(tmp_path, monkeypatch, capsys):
    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")
    w4 = make_workspace(tmp_path / "w4")
    out = w4 / "exports" / "dbt"
    write_file(out / "sources" / "main.yml", "old\n")
    write_file(out / "README.md", "# notes\n")

    first = export_task.main(["export", "dbt", "--workspace", str(w4)])
    first_captured = capsys.readouterr()
    assert first == 0, first_captured.err

    second = export_task.main(["export", "dbt", "--workspace", str(w4)])
    second_captured = capsys.readouterr()
    assert second == 0, second_captured.err
    assert second_captured.out == "Wrote " + str(out) + "\n"
    assert read_file(out / "README.md") == "# notes\n"


def test_manifest_paths_outside_out_are_ignored(tmp_path, monkeypatch, capsys):
    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")
    w3 = make_workspace(tmp_path / "w3")
    base = tmp_path / "beside"
    base.mkdir()
    d3 = base / "d3"
    d3.mkdir()
    write_file(base / "outside.txt", "x\n")
    digest = sha256_bytes(b"x\n")
    manifest = {"files": {"../outside.txt": digest, "/abs.txt": digest}}
    write_file(d3 / ".factpull-dbt.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    code = export_task.main(["export", "dbt", "--out", str(d3), "--workspace", str(w3)])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    assert captured.out == "Wrote " + str(d3) + "\n"
    assert read_file(base / "outside.txt") == "x\n"
    assert_manifest_only_sources(d3)