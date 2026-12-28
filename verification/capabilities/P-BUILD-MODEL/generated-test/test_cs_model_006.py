# hotdocs-criterion: sha256:20c67692d1034ab5b944d1fa2e07260226a3ff8ac75602d009bfe4919079f1e1
import csv
import glob
import io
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
        {
            "orders.csv": "order_id,cust\n10,1\n",
            "customers.csv": "customer_id,name\n1,a\n",
        },
        {
            "orders.csv": "order_id,customer_id\n10,1\n",
            "customers.csv": "customer_id,name\n1,a\n",
        },
        "orders.csv",
    ),
]


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _find_pg_tool(name):
    found = shutil.which(name)
    if found:
        return found
    matches = sorted(glob.glob(os.path.join("/usr/lib/postgresql/*/bin", name)))
    matches = [m for m in matches if os.path.isfile(m) and os.access(m, os.X_OK)]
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
def pg_server(tmp_path_factory):
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found with shutil.which or under /usr/lib/postgresql/*/bin/")
    import psycopg  # real psycopg, never faked

    env = dict(os.environ)
    env["LC_ALL"] = "C"
    data_dir = tempfile.mkdtemp(dir="/tmp")
    log_file = str(tmp_path_factory.mktemp("pglog") / "server.log")
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        port = _free_port()
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log_file, "-o", opts, "start"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        started = True
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_file):
                with open(log_file, encoding="utf-8", errors="replace") as fh:
                    log = fh.read()
            pytest.fail("pg_ctl start failed: " + log)
        yield {"port": port, "psycopg": psycopg}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _connect(server, dbname):
    return server["psycopg"].connect(
        host="127.0.0.1", port=server["port"], user="factpull", dbname=dbname, autocommit=True
    )


def _write_sources(sources_dir, files):
    for name, text in files.items():
        with open(os.path.join(sources_dir, name), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)


def _run_build(ws, capsys, repo_root):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.mark.parametrize("slug,first,second,rewritten", SHAPES, ids=[s[0] for s in SHAPES])
def test_cs_model_006(slug, first, second, rewritten, pg_server, tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt not found at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    repo_root = _tool_root()

    dbname = "cs6_" + slug
    with _connect(pg_server, "postgres") as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')

    ws = tmp_path / "ws"
    ws.mkdir()
    sources_dir = ws / "sources"
    sources_dir.mkdir()
    url = "postgresql://factpull@127.0.0.1:" + str(pg_server["port"]) + "/" + dbname
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + json.dumps(url) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "unused.duckdb")) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    _write_sources(str(sources_dir), first)
    code1, out1, err1 = _run_build(str(ws), capsys, repo_root)
    assert code1 == 0, "first build failed:\n" + out1 + "\n" + err1

    with _connect(pg_server, dbname) as conn:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")

    _write_sources(str(sources_dir), second)
    code2, out2, err2 = _run_build(str(ws), capsys, repo_root)
    assert code2 == 0, "second build failed:\n" + out2 + "\n" + err2

    lines = out2.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no Emptied line in:\n" + out2

    reader = csv.reader(io.StringIO(second[rewritten]))
    rows = list(reader)
    header, data = rows[0], rows[1:]
    table = rewritten[: -len(".csv")]
    cols = ", ".join('"' + c + '"::text' for c in header)
    with _connect(pg_server, dbname) as conn:
        got = conn.execute("SELECT " + cols + ' FROM public."' + table + '"').fetchall()
        mine = conn.execute("SELECT x FROM public.mine").fetchall()

    assert len(got) == len(data)
    assert sorted(tuple(r) for r in got) == sorted(tuple(r) for r in data)
    assert mine == [(7,)]