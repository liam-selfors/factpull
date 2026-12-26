# hotdocs-criterion: sha256:02696a4081bee1fb9c72b9cd8e40ece508bc9233752456987a7620c7f1096c98
import csv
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt is missing: " + path)
    return path


def _find_pg_tool(name):
    found = shutil.which(name)
    if found:
        return found
    matches = sorted(glob.glob("/usr/lib/postgresql/*/bin/" + name))
    if matches:
        return matches[-1]
    pytest.fail("PostgreSQL tool " + name + " not found with shutil.which or in /usr/lib/postgresql/*/bin/")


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
    import psycopg  # the real driver; never faked

    data_dir = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        assert r.returncode == 0, "initdb failed:\n" + r.stdout + "\n" + r.stderr
        port = _free_port()
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        log_path = os.path.join(data_dir, "server.log")
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-l", log_path, "-w", "-o", options, "start"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        started = True
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="replace") as fh:
                    log = fh.read()
            pytest.fail("pg_ctl start failed:\n" + r.stdout + "\n" + r.stderr + "\n" + log)
        yield {"port": port, "psycopg": psycopg}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True, timeout=120,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


SHAPES = [
    (
        "new_column_no_blanks",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name,city\n1,a,Oslo\n2,b,Rome\n"},
        "t.csv",
    ),
    (
        "generated_key_needed",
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
        {"orders.csv": "order_id,customer_id\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        "orders.csv",
    ),
]


def _write_sources(sources_dir, files):
    for name, text in files.items():
        with open(os.path.join(sources_dir, name), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)


def _run_build(ws, capsys):
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", ws], repo_root=_tool_root())
    out = capsys.readouterr()
    return rc, out.out, out.err


@pytest.mark.parametrize("shape", SHAPES, ids=[s[0] for s in SHAPES])
def test_cs_model_006(shape, pg_server, tmp_path, monkeypatch, capsys):
    name, first, second, rewritten = shape
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    psycopg = pg_server["psycopg"]
    port = pg_server["port"]

    dbname = "cs006_" + name
    base_url = "postgresql://factpull@127.0.0.1:" + str(port) + "/"
    with psycopg.connect(base_url + "postgres", autocommit=True) as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')
    url = base_url + dbname

    ws = str(tmp_path / "ws")
    sources_dir = os.path.join(ws, "sources")
    os.makedirs(sources_dir)
    toml = (
        "[sources]\n"
        + "paths = [" + repr("sources") + "]\n"
        + "\n[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "target = " + repr("postgres") + "\n"
        + "postgres_url = " + repr(url) + "\n"
        + "duckdb_path = " + repr(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    with open(os.path.join(ws, "factpull.toml"), "w", encoding="utf-8") as fh:
        fh.write(toml)

    _write_sources(sources_dir, first)
    rc1, out1, err1 = _run_build(ws, capsys)
    assert rc1 == 0, "first build failed:\nstdout:\n" + out1 + "\nstderr:\n" + err1

    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")

    _write_sources(sources_dir, second)
    rc2, out2, err2 = _run_build(ws, capsys)
    assert rc2 == 0, "second build failed:\nstdout:\n" + out2 + "\nstderr:\n" + err2

    emptied = [
        line for line in out2.splitlines()
        if line.startswith("Emptied ") and " to apply the new model: " in line
    ]
    assert emptied, "no 'Emptied ... to apply the new model: ...' line in stdout:\n" + out2

    rows = list(csv.reader(io.StringIO(second[rewritten])))
    header, data = rows[0], rows[1:]
    table = rewritten[: -len(".csv")]
    cols = ", ".join('"' + c + '"::text' for c in header)
    with psycopg.connect(url, autocommit=True) as conn:
        count = conn.execute('SELECT count(*) FROM public."' + table + '"').fetchone()[0]
        got = conn.execute("SELECT " + cols + ' FROM public."' + table + '"').fetchall()
        mine = conn.execute("SELECT x FROM public.mine").fetchall()

    assert count == len(data), (count, data)
    assert sorted(tuple(r) for r in got) == sorted(tuple(r) for r in data)
    assert [tuple(r) for r in mine] == [(7,)]