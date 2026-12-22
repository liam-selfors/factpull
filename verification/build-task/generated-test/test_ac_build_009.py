# hotdocs-criterion: sha256:449c8adcbab7402954a04400ef614621bbbd1f7e8387c053027fe8b2862f4a1b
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
        "args = sys.argv[1:]\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(' '.join(args) + '\\n')\n"
        "first = args[0] if args else ''\n"
        "if first == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if first == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_db(path):
    con = duckdb.connect(str(path))
    try:
        con.execute("CREATE TABLE t (id BIGINT)")
    finally:
        con.close()


def test_ac_build_009_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + repr(str(duckdb_path)).replace("'", '"') + "\n",
        encoding="utf-8",
    )

    template_path = tmp_path / "template.duckdb"
    _make_db(template_path)
    _make_db(duckdb_path)

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))

    assert rc == 0
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]