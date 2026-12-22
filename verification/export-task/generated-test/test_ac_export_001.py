# hotdocs-criterion: sha256:bc938d56185ed29066cf0ce4d35984c4ce0c38c9faf574bfd787cd075c211538
import os
import stat

import pytest

import export_task


USAGE = (
    "factpull: usage: factpull export erd [--format mermaid|dbml|plantuml|dot|svg] "
    "[--out FILE] [--workspace DIR] | factpull export dbt [--out DIR] [--contracts] "
    "[--workspace DIR]\n"
)

ARGV_CASES = [
    ["export"],
    ["export", "pdf"],
    ["export", "erd", "--format", "png"],
    ["export", "erd", "--format"],
    ["export", "erd", "--out", "a", "--out", "b"],
    ["export", "dbt", "--format", "dbml"],
    ["export", "erd", "extra"],
]


def _write_fake_dependencies(repo_root, log_path):
    """Fake fp-config and dmt-runner that log every call, so the test can
    confirm main reads nothing before rejecting its arguments."""
    fp_dir = repo_root / "gen" / "fp-config"
    fp_dir.mkdir(parents=True)
    fp_src = (
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "def _log(line):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(line + '\\n')\n"
        "\n"
        "class ConfigError(ValueError):\n"
        "    pass\n"
        "\n"
        "def find_workspace(start):\n"
        "    _log('find_workspace ' + str(start))\n"
        "    raise ConfigError('factpull.toml: no workspace found')\n"
        "\n"
        "def load_config(workspace, environ=None):\n"
        "    _log('load_config ' + str(workspace))\n"
        "    raise ConfigError('factpull.toml: no workspace found')\n"
        "\n"
        "def default_config_text():\n"
        "    _log('default_config_text')\n"
        "    return ''\n"
    )
    (fp_dir / "fp_config.py").write_text(fp_src, encoding="utf-8")

    dr_dir = repo_root / "gen" / "dmt-runner"
    dr_dir.mkdir(parents=True)
    dr_src = (
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "def _log(line):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(line + '\\n')\n"
        "\n"
        "class DmtNotFound(Exception):\n"
        "    pass\n"
        "\n"
        "def run_dmt(project_dir, args, *, dmt_command='dmt', env=None, timeout=600):\n"
        "    _log('run_dmt ' + ' '.join(args))\n"
        "    raise DmtNotFound('cannot start ' + str(dmt_command))\n"
        "\n"
        "def parse_diagnostics(text):\n"
        "    _log('parse_diagnostics')\n"
        "    return []\n"
        "\n"
        "def parse_test_summary(text):\n"
        "    _log('parse_test_summary')\n"
        "    return None\n"
        "\n"
        "def build(project_dir, *, dmt_command='dmt', env=None):\n"
        "    _log('build')\n"
        "    return []\n"
    )
    (dr_dir / "dmt_runner.py").write_text(dr_src, encoding="utf-8")


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!/bin/sh\n"
        "echo \"$*\" >> " + repr(str(log_path)) + "\n"
        "exit 0\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


@pytest.mark.parametrize("argv", ARGV_CASES, ids=[" ".join(a) for a in ARGV_CASES])
def test_bad_arguments_print_usage_and_return_3(argv, tmp_path, monkeypatch, capsys):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    dep_log = tmp_path / "deps.log"
    dmt_log = tmp_path / "dmt.log"
    _write_fake_dependencies(repo_root, dep_log)
    fake_dmt = _write_fake_dmt(tmp_path, dmt_log)

    # A valid workspace with a model, so only argument checking can fail.
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("", encoding="utf-8")
    (workspace / "model").mkdir()
    (workspace / "model" / "dmt_project.yml").write_text("", encoding="utf-8")

    monkeypatch.chdir(workspace)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    capsys.readouterr()
    result = export_task.main(list(argv), repo_root=str(repo_root))
    captured = capsys.readouterr()

    assert result == 3
    assert captured.out == ""
    assert captured.err == USAGE

    # Nothing else was read or run before the arguments were rejected.
    assert not dep_log.exists() or dep_log.read_text(encoding="utf-8") == ""
    assert not dmt_log.exists() or dmt_log.read_text(encoding="utf-8") == ""
    assert not (workspace / "exports").exists()