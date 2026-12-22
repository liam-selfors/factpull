# hotdocs-criterion: sha256:e08e1a36aef13c03a4adf5b78bc8cb5d1076ac4c8b9f9ef809b846d64fabeb01
import os
import stat
import sys

import export_task


def write_fake_dmt(tmp_path, mode):
    log_path = str(tmp_path / "dmt.log")
    script_path = tmp_path / ("fake_dmt_" + mode)
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "MODE = " + repr(mode) + "\n"
        "args = sys.argv[1:]\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(' '.join(args) + '\\n')\n"
        "if MODE == 'diag':\n"
        "    sys.stdout.write(" + repr("models/factpull.yml:3: error E104: bad thing\n") + ")\n"
        "    sys.stdout.flush()\n"
        "    sys.exit(1)\n"
        "if MODE == 'boom':\n"
        "    sys.stderr.write(" + repr("boom\n") + ")\n"
        "    sys.stderr.flush()\n"
        "    sys.exit(3)\n"
        "out = args[args.index('--out') + 1] if '--out' in args else None\n"
        "if out is not None and args and args[0] == 'erd':\n"
        "    d = os.path.dirname(out)\n"
        "    if d:\n"
        "        os.makedirs(d, exist_ok=True)\n"
        "    with open(out, 'w') as f:\n"
        "        f.write('diagram')\n"
        "elif out is not None and args and args[0] == 'dbt':\n"
        "    os.makedirs(out, exist_ok=True)\n"
        "    files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        "    for rel in [p for p in files.split(',') if p]:\n"
        "        target = os.path.join(out, rel)\n"
        "        os.makedirs(os.path.dirname(target), exist_ok=True)\n"
        "        with open(target, 'w') as f:\n"
        "            f.write('generated ' + rel + '\\n')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source)
    os.chmod(
        str(script_path),
        os.stat(str(script_path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
    )
    return str(script_path), log_path


def make_workspace(tmp_path, with_project):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("")
    if with_project:
        model = w / "model"
        model.mkdir()
        (model / "dmt_project.yml").write_text("")
    return str(w)


def test_missing_model_returns_3(tmp_path, monkeypatch, capsys):
    dmt, _ = write_fake_dmt(tmp_path, "ok")
    monkeypatch.setenv(export_task.DMT_ENV, dmt)
    w = make_workspace(tmp_path, with_project=False)
    capsys.readouterr()
    rc = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 3
    expected_dir = os.path.join(os.path.abspath(w), "model")
    assert captured.err == "factpull: no model at " + expected_dir + "; run factpull build first\n"


def test_erd_failure_prints_diagnostics(tmp_path, monkeypatch, capsys):
    dmt, log_path = write_fake_dmt(tmp_path, "diag")
    monkeypatch.setenv(export_task.DMT_ENV, dmt)
    w = make_workspace(tmp_path, with_project=True)
    capsys.readouterr()
    rc = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == (
        "factpull: dmt erd export failed (exit 1)\n"
        "  models/factpull.yml:3: error E104: bad thing\n"
    )
    assert os.path.exists(log_path)


def test_dbt_failure_prints_stderr_lines(tmp_path, monkeypatch, capsys):
    dmt, log_path = write_fake_dmt(tmp_path, "boom")
    monkeypatch.setenv(export_task.DMT_ENV, dmt)
    w = make_workspace(tmp_path, with_project=True)
    capsys.readouterr()
    rc = export_task.main(["export", "dbt", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == "factpull: dmt dbt export failed (exit 3)\n  boom\n"
    assert os.path.exists(log_path)


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(export_task.DMT_ENV, "/no/such/dmt")
    w = make_workspace(tmp_path, with_project=True)
    capsys.readouterr()
    rc = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 3
    assert captured.err.startswith("factpull: ")