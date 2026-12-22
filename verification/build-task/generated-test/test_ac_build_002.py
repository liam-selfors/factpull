# hotdocs-criterion: sha256:5f619861ed31efef1c5dc0d8ed96938a4f496f5da2a4c069922a80daa79b56db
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
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "log = " + repr(log_path) + "\n"
        "template = " + repr(template_path) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(template):\n"
        "    path = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    path = s[len('path:'):].strip()\n"
        "                    if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                        path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(template, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    duckdb_path = str(tmp_path / "out.duckdb")
    project_dir = str(tmp_path / "model")
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "project_dir = " + repr(project_dir) + "\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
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
    captured = capsys.readouterr()
    assert code == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    assert os.path.exists(duckdb_path)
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

    assert [tuple(r) for r in rows] == [(1, "open", "Ada"), (2, "close", None)]

    assert len(prov) == 3, prov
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