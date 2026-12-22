# hotdocs-criterion: sha256:59386021934b221619067f70f75ef0d3224fb3db0b825ebeefac055ac9cebb7a
import contextlib
import glob
import io
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import build_task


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
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt not found at " + path)
    return path


@pytest.fixture(scope="module")
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found with shutil.which or /usr/lib/postgresql/*/bin/")
    import psycopg  # real psycopg, never faked

    data_dir = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        port = _free_port()
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        log = os.path.join(data_dir, "server.log")
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log, "-o", opts, "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        assert r.returncode == 0, "pg_ctl start failed: " + r.stdout + r.stderr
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


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _build(ws):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    return code, out.getvalue(), err.getvalue()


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


@pytest.mark.parametrize(
    "shape,first,second,table,columns,expected",
    SHAPES,
    ids=[s[0] for s in SHAPES],
)
def test_cs_model_006_model_change_empties_and_reloads(
    pg_server, tmp_path, monkeypatch, shape, first, second, table, columns, expected
):
    monkeypatch.setenv("FACTPULL_DMT", _real_dmt())
    psycopg = pg_server["psycopg"]
    port = pg_server["port"]
    dbname = "cs006_" + shape

    with psycopg.connect(_conninfo(port, "postgres"), autocommit=True) as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')

    ws = tmp_path / "ws"
    ws.mkdir()
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + '"' + url + '"' + "\n"
    )
    _write(ws / "factpull.toml", toml)
    for name, text in first.items():
        _write(ws / "sources" / name, text)

    code1, out1, err1 = _build(ws)
    assert code1 == 0, "first build failed\nstdout:\n" + out1 + "\nstderr:\n" + err1

    with psycopg.connect(_conninfo(port, dbname), autocommit=True) as conn:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")

    for name, text in second.items():
        _write(ws / "sources" / name, text)

    code2, out2, err2 = _build(ws)
    assert code2 == 0, "second build failed\nstdout:\n" + out2 + "\nstderr:\n" + err2

    lines = out2.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no Emptied line in stdout:\n" + out2

    select = ", ".join('"' + c + '"::text' for c in columns)
    with psycopg.connect(_conninfo(port, dbname), autocommit=True) as conn:
        rows = conn.execute("SELECT " + select + ' FROM public."' + table + '"').fetchall()
        mine = conn.execute("SELECT x FROM public.mine").fetchall()

    assert sorted(tuple(r) for r in rows) == sorted(expected)
    assert [tuple(r) for r in mine] == [(7,)]