# hotdocs-criterion: sha256:88600e9a6372dfe65e40ef529ce550e29b1f3b5f194373cbd2449e9f158d64df
import json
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
    script = tmp_path / "fake_dmt"
    source = (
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
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                    target = target[1:-1]\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    (workspace / "sources" / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    duckdb_path = str(tmp_path / "out" / "factpull.duckdb")
    os.makedirs(os.path.dirname(duckdb_path), exist_ok=True)
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    try:
        con.execute(
            "CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)"
        )
    finally:
        con.close()

    dmt_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    code = build_task.main(["build", "--workspace", str(workspace)])
    assert code == 0

    with open(log_path, encoding="utf-8") as fh:
        calls = [line.strip() for line in fh if line.strip()]
    assert "apply" in calls

    con = duckdb.connect(duckdb_path, read_only=True)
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

    assert rows == [(1, "open", "Ada"), (2, "close", None)]

    assert len(prov) == 3
    matching = [
        r for r in prov
        if r[0] == "events"
        and r[1] == "1"
        and r[2] == "who"
        and r[3] == "sources/events.csv"
        and r[4] == "line 2, column who"
        and r[5] == "Ada"
        and abs(float(r[6]) - 1.0) < 1e-9
    ]
    assert len(matching) == 1, prov