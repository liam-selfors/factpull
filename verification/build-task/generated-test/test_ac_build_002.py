# hotdocs-criterion: sha256:1532cfd963be2326d81f5fab07c999936a164513887d8ea4ef9d79cb167bc76a
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script_path = tmp_path / "fake_dmt"
    src = (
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
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(src, encoding="utf-8")
    os.chmod(
        script_path,
        os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
    )
    return script_path


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute(
            "CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)"
        )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    assert log_path.exists()
    assert "apply" in log_path.read_text(encoding="utf-8").split()

    con = duckdb.connect(str(duckdb_path), read_only=True)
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

    assert events == [(1, "open", "Ada"), (2, "close", None)]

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
    matches = [r for r in prov if tuple(r) == expected]
    assert len(matches) == 1, prov