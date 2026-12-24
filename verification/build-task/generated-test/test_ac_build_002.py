# hotdocs-criterion: sha256:f4854fb5ec86ea0483118b979130fe70118fe5da0a0adb78cbfa2a1d29a22e16
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template_path = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template_path) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\\'', '\"'):\n"
        "                    q = v[0]\n"
        "                    v = v[1:-1]\n"
        "                    if q == '\\'':\n"
        "                        v = v.replace('\\'\\'', '\\'')\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), os.stat(str(script)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def test_ac_build_002_table_batches_loaded_with_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    with open(str(sources / "events.csv"), "w", encoding="utf-8", newline="") as fh:
        fh.write("what,who\nopen,Ada\nclose,\n")

    db_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + '"' + db_path.replace("\\", "\\\\").replace('"', '\\"') + '"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    try:
        con.execute("CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)")
    finally:
        con.close()

    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", str(workspace)])
    assert code == 0

    con = duckdb.connect(db_path, read_only=True)
    try:
        events = con.execute(
            "SELECT events_key, what, who FROM main.events ORDER BY events_key"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert sorted(events, key=lambda r: r[0]) == [(1, "open", "Ada"), (2, "close", None)]
    assert len(events) == 2

    assert len(prov) == 3
    expected = (
        "events",
        "1",
        "who",
        "sources/events.csv",
        "line 2, column who",
        "Ada",
        1.0,
    )
    matches = [tuple(r) for r in prov if tuple(r) == expected]
    assert len(matches) == 1, prov