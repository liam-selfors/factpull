# hotdocs-criterion: sha256:44a1ccaf03b519496dd0c0d48fdf8c54a333dfc1a4d00270b4dbbbd893aab89a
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
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(log_path) + "\n"
        + "TEMPLATE = " + repr(template_path) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    target = None\n"
        + "    with open('profiles.yml', encoding='utf-8') as f:\n"
        + "        for line in f:\n"
        + "            s = line.strip()\n"
        + "            if s.startswith('path:'):\n"
        + "                target = s[len('path:'):].strip()\n"
        + "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        + "                    target = target[1:-1]\n"
        + "                break\n"
        + "    if target:\n"
        + "        shutil.copyfile(TEMPLATE, target)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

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

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    code = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=str(repo_root)
    )
    assert code == 0

    with open(log_path, encoding="utf-8") as f:
        logged = [line.strip() for line in f if line.strip()]
    assert "apply" in logged
    assert "test" in logged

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

    assert sorted(rows, key=lambda r: r[0]) == [(1, "open", "Ada"), (2, "close", None)]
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
    matches = [
        r for r in prov
        if tuple(r[:6]) == expected[:6] and float(r[6]) == 1.0
    ]
    assert len(matches) == 1