# hotdocs-criterion: sha256:91122af7fbe64ee843e953206b8c0cc9bb105c74f6b4cb8274619d9ba768af90
"""AC-EXPORT-003: main prints the documented error lines and returns the
documented exit codes for a missing project, a failing dmt command and a
dmt command that cannot be found."""

import os
import stat
import sys

import export_task


def make_workspace(tmp_path, with_project=True):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    if with_project:
        model = w / "model"
        model.mkdir()
        (model / "dmt_project.yml").write_text("", encoding="utf-8")
    return str(w)


def make_fake_dmt(tmp_path, body_lines):
    log_path = str(tmp_path / "dmt.log")
    script_path = str(tmp_path / "fake_dmt")
    lines = [
        "#!" + sys.executable,
        "import sys",
        "args = sys.argv[1:]",
        "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:",
        "    f.write(' '.join(args) + '\\n')",
    ]
    lines.extend(body_lines)
    source = "\n".join(lines) + "\n"
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(source)
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def read_log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as f:
        return [line for line in f.read().splitlines() if line]


def test_no_model_directory_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, with_project=False)
    script, log_path = make_fake_dmt(tmp_path, ["sys.exit(0)"])
    monkeypatch.setenv("FACTPULL_DMT", script)

    code = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()

    assert code == 3
    expected = (
        "factpull: no model at "
        + os.path.join(w, "model")
        + "; run factpull build first\n"
    )
    assert captured.err == expected
    assert read_log(log_path) == []


def test_erd_failure_with_diagnostic_returns_1(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path)
    script, log_path = make_fake_dmt(
        tmp_path,
        [
            "sys.stdout.write(" + repr("models/factpull.yml:3: error E104: bad thing\n") + ")",
            "sys.stdout.flush()",
            "sys.exit(1)",
        ],
    )
    monkeypatch.setenv("FACTPULL_DMT", script)

    code = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()

    assert code == 1
    assert captured.err == (
        "factpull: dmt erd export failed (exit 1)\n"
        "  models/factpull.yml:3: error E104: bad thing\n"
    )
    log = read_log(log_path)
    assert len(log) == 1
    assert log[0].startswith("erd export")


def test_dbt_failure_with_stderr_returns_1(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path)
    script, log_path = make_fake_dmt(
        tmp_path,
        [
            "sys.stderr.write(" + repr("boom\n") + ")",
            "sys.stderr.flush()",
            "sys.exit(3)",
        ],
    )
    monkeypatch.setenv("FACTPULL_DMT", script)

    code = export_task.main(["export", "dbt", "--workspace", w])
    captured = capsys.readouterr()

    assert code == 1
    assert captured.err == "factpull: dmt dbt export failed (exit 3)\n  boom\n"
    log = read_log(log_path)
    assert len(log) == 1
    assert log[0].startswith("dbt export")


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    code = export_task.main(["export", "erd", "--workspace", w])
    captured = capsys.readouterr()

    assert code == 3
    assert captured.err.startswith("factpull: ")