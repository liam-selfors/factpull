# hotdocs-criterion: sha256:9719cae8bbf4dd6ed1b8265dccdbe46f450a79d6cdab7b3d3817109005fae6c1
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script_path = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "args = sys.argv[1:]",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(' '.join(args) + '\\n')",
        "first = args[0] if args else ''",
        "if first == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):",
        "                    v = v[1:-1]",
        "                target = v",
        "                break",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if first == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script_path.write_text("\n".join(lines), encoding="utf-8")
    os.chmod(
        script_path,
        os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
    )
    return script_path


def test_ac_build_009_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    import duckdb

    workspace = tmp_path / "w"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("", encoding="utf-8")
    sources = workspace / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE t (id BIGINT)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(workspace)])

    assert rc == 0
    assert log_path.exists()
    logged = log_path.read_text(encoding="utf-8").splitlines()
    assert logged == ["compile", "plan", "apply --allow-destructive", "test"]