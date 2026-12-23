# hotdocs-criterion: sha256:e986b480880032360ac82a48bd02d71e848bd100b8264192d3db88ac2a6ae4b4
import json
import os
import stat
import sys

import duckdb

import build_task


def make_fake_dmt(tmp_path, log_path, template_path):
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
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
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def test_ac_build_002_table_batches_rows_and_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    (sources_dir / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    duckdb_path = tmp_path / "out.duckdb"
    project_dir = tmp_path / "model"
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
        "project_dir = " + json.dumps(str(project_dir)) + "\n"
        "target = \"duckdb\"\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute(
            "CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)"
        )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake_dmt = make_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    rc = build_task.main(["build", "--workspace", str(workspace)])
    assert rc == 0

    assert log_path.exists()
    assert "apply" in log_path.read_text(encoding="utf-8").split()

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

    assert sorted(rows) == [(1, "open", "Ada"), (2, "close", None)]
    assert len(rows) == 2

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
    matching = [tuple(r) for r in prov if tuple(r) == expected]
    assert len(matching) == 1, prov