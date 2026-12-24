# hotdocs-criterion: sha256:531d8634bb14e24cf714856470cdff44e53f1e623554c3d3de897a0a5c032976
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template_path = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    text = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "args = sys.argv[1:]\n"
        "first = args[0] if args else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(first + '\\n')\n"
        "def profile_path():\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == \"'\" and v[-1] == \"'\":\n"
        "                    v = v[1:-1].replace(\"''\", \"'\")\n"
        "                elif len(v) >= 2 and v[0] == '\"' and v[-1] == '\"':\n"
        "                    import json\n"
        "                    v = json.loads(v)\n"
        "                return v\n"
        "    return None\n"
        "if first == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = profile_path()\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if first == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def make_workspace(tmp_path):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    db_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    with open(w / "sources" / "events.csv", "w", encoding="utf-8", newline="") as fh:
        fh.write("what,who\nopen,Ada\nclose,\n")
    return w, db_path


def make_template(tmp_path):
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute(
            "CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)"
        )
        con.execute("CHECKPOINT")
    finally:
        con.close()
    return template


def test_ac_build_002_table_batches_and_provenance(tmp_path, monkeypatch):
    w, db_path = make_workspace(tmp_path)
    make_template(tmp_path)
    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0

    assert log_path.exists()
    logged = log_path.read_text(encoding="utf-8").split()
    assert "apply" in logged

    assert db_path.exists()
    con = duckdb.connect(str(db_path), read_only=True)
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
    assert expected in [tuple(r) for r in prov]