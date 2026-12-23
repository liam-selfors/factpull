# hotdocs-criterion: sha256:50b2548f2a537447307ccc232888336dc87e55d5bbbdb4ec7c878c6728c6a1be
import glob
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import build_task


SHAPES = [
    (
        "new_column",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name,city\n1,a,Oslo\n2,b,Rome\n"},
        "t.csv",
    ),
    (
        "generated_key",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name\n1,a\n1,b\n"},
        "t.csv",
    ),
    (
        "renamed_column",
        {"t.csv": "id,v\n1,abc\n"},
        {"t.csv": "id,w\n1,abc\n"},
        "t.csv",
    ),
    (
        "new_relationship",
        {"orders.csv": "order_id,cust\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        {"orders.csv": "order_id,customer_id\n10,1\n"},
        "orders.csv",
    ),
]


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt is missing: " + path)
    return path


def _find_tool(name):
    found = shutil.which(name)
    if found:
        return found
    matches = sorted(glob.glob("/usr/lib/postgresql/*/bin/" + name))
    if matches:
        return matches[-1]
    pytest.fail("PostgreSQL tool not found: " + name)


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(scope="module")
def pg_server():
    import psycopg  # real psycopg, never faked

    initdb = _find_tool("initdb")
    pg_ctl = _find_tool("pg_ctl")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    data_dir = tempfile.mkdtemp(dir="/tmp")
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            pytest.fail("initdb failed: " + r.stdout + r.stderr)
        port = _free_port()
        log_path = os.path.join(data_dir, "server.log")
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log_path, "-o", options, "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        yield {"port": port, "psycopg": psycopg}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _connect(server, dbname):
    return server["psycopg"].connect(
        host="127.0.0.1", port=server["port"], user="factpull", dbname=dbname, autocommit=True
    )


def _write_sources(ws, files):
    src = ws / "sources"
    src.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (src / name).write_bytes(text.encode("utf-8"))


def _run_build(ws, capsys):
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=_repo_root())
    captured = capsys.readouterr()
    rc = 0 if rc is None else rc
    return rc, captured.out, captured.err


def _qident(name):
    return '"' + name.replace('"', '""') + '"'


@pytest.mark.parametrize("shape", SHAPES, ids=[s[0] for s in SHAPES])
def test_cs_model_006_model_change_empties_and_reloads(shape, pg_server, tmp_path, monkeypatch, capsys):
    name, first, second, rewritten = shape
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    dbname = "shape_" + name
    with _connect(pg_server, "postgres") as conn:
        conn.execute("DROP DATABASE IF EXISTS " + _qident(dbname))
        conn.execute("CREATE DATABASE " + _qident(dbname))

    ws = tmp_path / "ws"
    ws.mkdir()
    url = "postgresql://factpull@127.0.0.1:" + str(pg_server["port"]) + "/" + dbname
    toml = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "target = " + repr("postgres") + "\n"
        "postgres_url = " + repr(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    _write_sources(ws, first)

    rc1, out1, err1 = _run_build(ws, capsys)
    assert rc1 == 0, "first build failed\nstdout:\n" + out1 + "\nstderr:\n" + err1

    with _connect(pg_server, dbname) as conn:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")

    _write_sources(ws, second)

    rc2, out2, err2 = _run_build(ws, capsys)
    assert rc2 == 0, "second build failed\nstdout:\n" + out2 + "\nstderr:\n" + err2
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line
        for line in out2.splitlines()
    ), "no 7r Emptied line in stdout:\n" + out2

    text = second[rewritten]
    lines = [l for l in text.split("\n") if l != ""]
    header = lines[0].split(",")
    data = [tuple(l.split(",")) for l in lines[1:]]
    table = rewritten.rsplit(".", 1)[0]

    with _connect(pg_server, dbname) as conn:
        cols = ", ".join(_qident(c) for c in header)
        rows = conn.execute("SELECT " + cols + " FROM public." + _qident(table)).fetchall()
        got = sorted(tuple(None if v is None else str(v) for v in row) for row in rows)
        assert len(rows) == len(data), "row count: " + repr(rows)
        assert got == sorted(data)

        mine = conn.execute("SELECT x FROM public.mine").fetchall()
        assert [tuple(r) for r in mine] == [(7,)]