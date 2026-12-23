# hotdocs-criterion: sha256:8ccca865c3d32879738885c3653e6ae49c817a40ec7ffc9ddba9635da4290d97
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "                break\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute(
            "CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)"
        )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    code = build_task.main(["build", "--workspace", str(workspace)])
    assert code == 0

    assert duckdb_path.exists()
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT events_key, what, who FROM main.events ORDER BY events_key"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert [tuple(r) for r in rows] == [(1, "open", "Ada"), (2, "close", None)]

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