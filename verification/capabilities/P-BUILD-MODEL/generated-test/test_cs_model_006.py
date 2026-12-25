# hotdocs-criterion: sha256:bdf7e303ce801f43dc7f93723f77fc0b085fdc4c205c7461639f5f91812b047e
"""CS-MODEL-006: a model change on PostgreSQL empties Factpull's tables, reloads
the rewritten table from its new source and leaves the user's own table alone."""

import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import build_task


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _find_pg_tool(name):
    found = shutil.which(name)
    if found:
        return found
    matches = sorted(glob.glob("/usr/lib/postgresql/*/bin/" + name))
    if matches:
        return matches[-1]
    return None


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(scope="module")
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if initdb is None or pg_ctl is None:
        pytest.fail("initdb and pg_ctl were not found on PATH or in /usr/lib/postgresql/*/bin/")
    import psycopg  # a real psycopg; the test fails when it is missing

    data_dir = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    started = False
    port = _free_port()
    log_path = os.path.join(data_dir, "server.log")
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            pytest.fail("initdb failed: " + r.stdout + r.stderr)
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-o", options, "-l", log_path, "start"],
            env=env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        started = True
        yield {"port": port, "psycopg": psycopg}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _conninfo(port, dbname):
    return "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=" + dbname


def _create_database(server, dbname):
    psycopg = server["psycopg"]
    with psycopg.connect(_conninfo(server["port"], "postgres"), autocommit=True) as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')


def _query(server, dbname, sql):
    psycopg = server["psycopg"]
    with psycopg.connect(_conninfo(server["port"], dbname)) as conn:
        cur = conn.execute(sql)
        return [tuple(row) for row in cur.fetchall()]


def _execute(server, dbname, statements):
    psycopg = server["psycopg"]
    with psycopg.connect(_conninfo(server["port"], dbname)) as conn:
        for s in statements:
            conn.execute(s)
        conn.commit()


SHAPES = [
    (
        "new_column",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name,city\n1,a,Oslo\n2,b,Rome\n"},
        "t",
        ["id", "name", "city"],
        [("1", "a", "Oslo"), ("2", "b", "Rome")],
    ),
    (
        "generated_key",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name\n1,a\n1,b\n"},
        "t",
        ["id", "name"],
        [("1", "a"), ("1", "b")],
    ),
    (
        "renamed_column",
        {"t.csv": "id,v\n1,abc\n"},
        {"t.csv": "id,w\n1,abc\n"},
        "t",
        ["id", "w"],
        [("1", "abc")],
    ),
    (
        "new_relationship",
        {"orders.csv": "order_id,cust\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        {"orders.csv": "order_id,customer_id\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        "orders",
        ["order_id", "customer_id"],
        [("10", "1")],
    ),
]


def _write_sources(sources_dir, files):
    for name in list(os.listdir(sources_dir)):
        os.remove(os.path.join(sources_dir, name))
    for name, text in files.items():
        Path(sources_dir, name).write_bytes(text.encode("utf-8"))


@pytest.mark.parametrize(
    "shape,first,second,table,columns,expected",
    SHAPES,
    ids=[s[0] for s in SHAPES],
)
def test_cs_model_006(pg_server, tmp_path, monkeypatch, capsys,
                      shape, first, second, table, columns, expected):
    monkeypatch.setenv("FACTPULL_DMT", _real_dmt())
    port = pg_server["port"]
    dbname = "fp_" + shape
    _create_database(pg_server, dbname)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    sources_dir = workspace / "sources"
    sources_dir.mkdir()
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")
    _write_sources(str(sources_dir), first)

    repo_root = _repo_root()
    argv = ["build", "--workspace", str(workspace)]

    code1 = build_task.main(list(argv), repo_root=repo_root)
    out1 = capsys.readouterr()
    assert code1 == 0, "first build failed:\n" + out1.out + "\n" + out1.err

    _execute(pg_server, dbname, [
        "CREATE TABLE public.mine (x integer)",
        "INSERT INTO public.mine (x) VALUES (7)",
    ])

    _write_sources(str(sources_dir), second)

    code2 = build_task.main(list(argv), repo_root=repo_root)
    out2 = capsys.readouterr()
    assert code2 == 0, "second build failed:\n" + out2.out + "\n" + out2.err

    lines = out2.out.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no 'Emptied ... to apply the new model: ' line in stdout:\n" + out2.out

    select = (
        "SELECT "
        + ", ".join('"' + c + '"::text' for c in columns)
        + ' FROM public."' + table + '"'
    )
    rows = _query(pg_server, dbname, select)
    assert sorted(rows) == sorted(expected)

    assert _query(pg_server, dbname, "SELECT x FROM public.mine") == [(7,)]