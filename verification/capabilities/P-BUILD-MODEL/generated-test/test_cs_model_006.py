# hotdocs-criterion: sha256:ed8269829f864655fc259e9a17157821300b743919b731ba1d64f96f9537ae60
"""CS-MODEL-006: a shape change on PostgreSQL empties Factpull's tables and plans again.

Real dmt, real PostgreSQL server started and stopped by the test.
"""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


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
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.exists(path):
        pytest.fail("real dmt not found at " + path)
    return path


@pytest.fixture(scope="module")
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found (shutil.which or /usr/lib/postgresql/*/bin/)")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    data_dir = tempfile.mkdtemp(dir="/tmp")
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed:\n" + r.stdout + r.stderr
        port = _free_port()
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data_dir, "-o", opts, "-l", os.path.join(data_dir, "server.log"), "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        assert r.returncode == 0, "pg_ctl start failed:\n" + r.stdout + r.stderr
        yield {"port": port}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _connect(port, dbname):
    import psycopg

    return psycopg.connect(
        "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=" + dbname,
        autocommit=True,
    )


def _create_database(port, dbname):
    with _connect(port, "postgres") as conn:
        conn.execute('CREATE DATABASE "' + dbname + '"')


def _write_sources(ws, files):
    src = ws / "sources"
    src.mkdir(exist_ok=True)
    for name, text in files.items():
        (src / name).write_bytes(text.encode("utf-8"))


def _build(ws, capsys):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out, err = capsys.readouterr()
    return int(code or 0), out, err


CUSTOMERS = "customer_id,name\n1,a\n"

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
        {"orders.csv": "order_id,cust\n10,1\n", "customers.csv": CUSTOMERS},
        {"orders.csv": "order_id,customer_id\n10,1\n"},
        "orders",
        ["order_id", "customer_id"],
        [("10", "1")],
    ),
]


@pytest.mark.parametrize(
    "shape,first,second,table,columns,expected",
    SHAPES,
    ids=[s[0] for s in SHAPES],
)
def test_cs_model_006_shape_change_empties_and_replans(
    shape, first, second, table, columns, expected, pg_server, tmp_path, monkeypatch, capsys
):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = pg_server["port"]
    dbname = "fp_" + shape
    _create_database(port, dbname)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname

    ws = tmp_path / "ws"
    ws.mkdir()
    toml = (
        "[model]\n"
        + "provider = " + json.dumps("none") + "\n"
        + "\n[output]\n"
        + "target = " + json.dumps("postgres") + "\n"
        + "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    _write_sources(ws, first)
    monkeypatch.chdir(ws)

    code1, out1, err1 = _build(ws, capsys)
    assert code1 == 0, "first build failed:\nstdout:\n" + out1 + "\nstderr:\n" + err1

    with _connect(port, dbname) as conn:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")

    _write_sources(ws, second)

    code2, out2, err2 = _build(ws, capsys)
    assert code2 == 0, "second build failed:\nstdout:\n" + out2 + "\nstderr:\n" + err2

    lines = out2.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no 7r Emptied line in stdout:\n" + out2

    select = (
        "SELECT "
        + ", ".join('"' + c + '"::text' for c in columns)
        + ' FROM public."' + table + '"'
    )
    with _connect(port, dbname) as conn:
        rows = [tuple(r) for r in conn.execute(select).fetchall()]
        mine = [tuple(r) for r in conn.execute("SELECT x FROM public.mine").fetchall()]

    assert sorted(rows) == sorted(expected)
    assert mine == [(7,)]