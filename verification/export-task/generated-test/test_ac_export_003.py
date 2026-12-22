# hotdocs-criterion: sha256:5144a7c35a42f18e42731385a4366188490d9668120e860eaf406d24fe6e9489
import os
import stat
import sys

import export_task


def _make_workspace(tmp_path, with_project):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    if with_project:
        model = w / "model"
        model.mkdir()
        (model / "dmt_project.yml").write_text("", encoding="utf-8")
    return w


def _make_repo_root(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    return str(repo)


def _make_fake_dmt(tmp_path, stdout_text, stderr_text, exit_code):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "log = " + repr(str(log)) + "\n"
        + "with open(log, 'a', encoding='utf-8') as f:\n"
        + "    f.write(' '.join(sys.argv[1:]) + '\\n')\n"
        + "sys.stdout.write(" + repr(stdout_text) + ")\n"
        + "sys.stdout.flush()\n"
        + "sys.stderr.write(" + repr(stderr_text) + ")\n"
        + "sys.stderr.flush()\n"
        + "sys.exit(" + repr(exit_code) + ")\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def test_no_model_returns_3(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, with_project=False)
    repo_root = _make_repo_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    script, log = _make_fake_dmt(tmp_path, "", "", 0)
    monkeypatch.setenv("FACTPULL_DMT", script)

    rc = export_task.main(["export", "erd", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    project_dir = os.path.join(os.path.abspath(str(w)), "model")
    assert rc == 3
    assert captured.err == "factpull: no model at " + project_dir + "; run factpull build first\n"
    assert not log.exists()


def test_erd_dmt_failure_with_diagnostic(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, with_project=True)
    repo_root = _make_repo_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    script, log = _make_fake_dmt(
        tmp_path, "models/factpull.yml:3: error E104: bad thing\n", "", 1
    )
    monkeypatch.setenv("FACTPULL_DMT", script)

    rc = export_task.main(["export", "erd", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 1
    assert captured.err == (
        "factpull: dmt erd export failed (exit 1)\n"
        "  models/factpull.yml:3: error E104: bad thing\n"
    )
    assert log.exists()
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("erd export")


def test_dbt_dmt_failure_with_stderr(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, with_project=True)
    repo_root = _make_repo_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    script, log = _make_fake_dmt(tmp_path, "", "boom\n", 3)
    monkeypatch.setenv("FACTPULL_DMT", script)

    rc = export_task.main(["export", "dbt", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 1
    assert captured.err == "factpull: dmt dbt export failed (exit 3)\n  boom\n"
    assert log.exists()
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("dbt export")


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, with_project=True)
    repo_root = _make_repo_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = export_task.main(["export", "erd", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 3
    assert captured.err.startswith("factpull: ")