# hotdocs-criterion: sha256:28f013f9407c21dec7586861578ab61420964337a1a23d70905ceb02034c3181
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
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
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), os.stat(str(script)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def test_ac_build_002_table_batches_loaded_with_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "w"
    (workspace / "sources").mkdir(parents=True)
    (workspace / "sources" / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path).replace("'", "\"") + "\n"
    )
    # repr of a plain path without quotes/backslashes is safe as a TOML basic string
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    try:
        con.execute("CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)")
    finally:
        con.close()

    dmt, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", str(workspace)])
    assert code == 0

    assert os.path.exists(log_path)
    with open(log_path, encoding="utf-8") as f:
        assert "apply" in f.read().split()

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
    expected = ("events", "1", "who", "sources/events.csv", "line 2, column who", "Ada", 1.0)
    matching = [r for r in prov if tuple(r) == expected]
    assert len(matching) == 1, prov