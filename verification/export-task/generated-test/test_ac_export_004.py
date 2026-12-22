# hotdocs-criterion: sha256:45ba34b768b0e6c3288d7010b86ea5b38b47ce5e3dd8ca10de810a13124fa7ec
import hashlib
import json
import os
import stat
import sys

import export_task


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import sys",
        "args = sys.argv[1:]",
        "with open(" + repr(log) + ", 'a') as f:",
        "    f.write(' '.join(args) + " + repr("\n") + ")",
        "out = args[args.index('--out') + 1]",
        "if args and args[0] == 'erd':",
        "    with open(out, 'w') as f:",
        "        f.write('diagram')",
        "elif args and args[0] == 'dbt':",
        "    os.makedirs(out, exist_ok=True)",
        "    spec = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')",
        "    for p in spec.split(','):",
        "        if not p:",
        "            continue",
        "        full = os.path.join(out, *p.split('/'))",
        "        os.makedirs(os.path.dirname(full), exist_ok=True)",
        "        with open(full, 'w', newline='') as f:",
        "            f.write('generated ' + p + " + repr("\n") + ")",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def read_manifest(d):
    with open(os.path.join(d, ".factpull-dbt.json"), encoding="utf-8") as f:
        return json.load(f)


def test_ac_export_004_dbt_changes_only_own_files(tmp_path, monkeypatch, capsys):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(tmp_path)

    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("")
    (w / "model").mkdir()
    (w / "model" / "dmt_project.yml").write_text("")
    w = os.path.abspath(str(w))

    dmt, log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    d = tmp_path / "out"
    d.mkdir()
    (d / "notes.md").write_text("mine\n")
    d = os.path.abspath(str(d))

    argv = ["export", "dbt", "--out", d, "--workspace", w]

    # Step 1
    paths1 = ["sources/main.yml", "models/main/stg_a.sql", "models/main/stg_b.sql"]
    monkeypatch.setenv("FAKE_DBT_FILES", ",".join(paths1))
    capsys.readouterr()
    rc = export_task.main(list(argv), repo_root=str(repo_root))
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == "Wrote " + d + "\n"
    with open(os.path.join(d, "notes.md"), encoding="utf-8") as f:
        assert f.read() == "mine\n"
    for p in paths1:
        with open(os.path.join(d, *p.split("/")), encoding="utf-8") as f:
            assert f.read() == "generated " + p + "\n"
    assert read_manifest(d) == {"files": {p: sha("generated " + p + "\n") for p in paths1}}

    # Step 2
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml,models/other/stg_a.sql")
    rc = export_task.main(list(argv), repo_root=str(repo_root))
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == (
        "Wrote " + d + "\n"
        + "Removed 2 file(s) no longer exported: models/main/stg_a.sql, models/main/stg_b.sql\n"
    )
    assert not os.path.exists(os.path.join(d, "models", "main"))
    assert os.path.isfile(os.path.join(d, "models", "other", "stg_a.sql"))
    assert os.path.isfile(os.path.join(d, "notes.md"))
    manifest = read_manifest(d)
    assert sorted(manifest["files"].keys()) == sorted(["sources/main.yml", "models/other/stg_a.sql"])

    # Step 3
    edited = os.path.join(d, "models", "other", "stg_a.sql")
    with open(edited, "w", encoding="utf-8", newline="") as f:
        f.write("edited\n")
    monkeypatch.setenv("FAKE_DBT_FILES", "sources/main.yml")
    rc = export_task.main(list(argv), repo_root=str(repo_root))
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == (
        "Wrote " + d + "\n"
        + "Kept models/other/stg_a.sql: changed since Factpull wrote it\n"
    )
    with open(edited, encoding="utf-8") as f:
        assert f.read() == "edited\n"
    manifest = read_manifest(d)
    assert sorted(manifest["files"].keys()) == ["sources/main.yml"]

    with open(log, encoding="utf-8") as f:
        assert len([line for line in f.read().splitlines() if line.startswith("dbt export")]) == 3