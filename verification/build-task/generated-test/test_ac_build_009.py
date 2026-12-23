# hotdocs-criterion: sha256:706dab4015d0d552e94a0a24f2d7ad24ff905e88b9862611470ea7c1dc9f6a4f
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(' '.join(sys.argv[1:]) + '\\n')\n"
        "if sys.argv[1:2] == ['apply'] and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip()\n"
        "                    if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\\'', '\"'):\n"
        "                        target = target[1:-1]\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if sys.argv[1:2] == ['test']:\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_009_runs_dmt_commands_with_arguments_in_order(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + repr(str(tmp_path / "factpull.duckdb")) + "\n",
        encoding="utf-8",
    )
    sources = workspace / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE t (id BIGINT)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert log_path.exists(), "fake dmt was never run"
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]