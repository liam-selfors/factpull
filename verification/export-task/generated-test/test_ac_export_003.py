# hotdocs-criterion: sha256:de9df00d82ea1bc30939889cc9dbdb1e76d8564e79df5fb0a63922d323c3fc7d
import os
import stat
import sys

import export_task


def make_workspace(tmp_path, with_project=True):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    if with_project:
        project = w / "model"
        project.mkdir()
        (project / "dmt_project.yml").write_text("", encoding="utf-8")
    return str(w)


def make_fake_dmt(tmp_path, stdout_text="", stderr_text="", exit_code=0):
    log_path = str(tmp_path / "dmt.log")
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "args = sys.argv[1:]\n"
        + "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(' '.join(args) + '\\n')\n"
        + "sys.stdout.write(" + repr(stdout_text) + ")\n"
        + "sys.stdout.flush()\n"
        + "sys.stderr.write(" + repr(stderr_text) + ")\n"
        + "sys.stderr.flush()\n"
        + "sys.exit(" + repr(exit_code) + ")\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def read_log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as f:
        return [line for line in f.read().splitlines() if line]


def test_no_model_directory_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, with_project=False)
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()

    assert rc == 3
    expected_project = os.path.join(w, "model")
    assert captured.err == (
        "factpull: no model at " + expected_project + "; run factpull build first\n"
    )
    assert read_log(log_path) == []


def test_erd_failing_dmt_prints_diagnostics(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path)
    dmt, log_path = make_fake_dmt(
        tmp_path,
        stdout_text="models/factpull.yml:3: error E104: bad thing\n",
        exit_code=1,
    )
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()

    assert rc == 1
    assert captured.err == (
        "factpull: dmt erd export failed (exit 1)\n"
        "  models/factpull.yml:3: error E104: bad thing\n"
    )
    log = read_log(log_path)
    assert len(log) == 1
    assert log[0].startswith("erd export")


def test_dbt_failing_dmt_prints_stderr_lines(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path)
    dmt, log_path = make_fake_dmt(
        tmp_path,
        stderr_text="boom\n",
        exit_code=3,
    )
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = export_task.main(["export", "dbt", "--workspace", w])
    captured = capsys.readouterr()

    assert rc == 1
    assert captured.err == "factpull: dmt dbt export failed (exit 3)\n  boom\n"
    log = read_log(log_path)
    assert len(log) == 1
    assert log[0].startswith("dbt export")


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()

    assert rc == 3
    assert captured.err.startswith("factpull: ")