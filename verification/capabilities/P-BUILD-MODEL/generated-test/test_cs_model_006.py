# hotdocs-criterion: sha256:a0493995fac9603d2f131ea8ec0ff189558a3b5de965c5004bedf4712fa3fa45
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg
import pytest

import build_task


SHAPES = [
    (
        "new_column_no_blanks",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name,city\n1,a,Oslo\n2,b,Rome\n"},
        "t",
        "t.csv",
    ),
    (
        "generated_key_needed",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name\n1,a\n1,b\n"},
        "t",
        "t.csv",
    ),
    (
        "renamed_column",
        {"t.csv": "id,v\n1,abc\n"},
        {"t.csv": "id,w\n1,abc\n"},
        "t",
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
        "orders",
        "orders.csv",
    ),
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _repo_root():
    gen = next(
        (p for p in Path(build_task.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    return str(gen.parent) if gen is not None else "."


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
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found (PATH or /usr/lib/postgresql/*/bin/)")
    datadir = tempfile.mkdtemp(dir="/tmp")
    logdir = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = _free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", datadir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        r = subprocess.run(
            [
                pg_ctl, "-D", datadir, "-w",
                "-o", "-h 127.0.0.1 -p " + str(port) + " -k " + datadir + " -F",
                "-l", os.path.join(logdir, "pg.log"),
                "start",
            ],
            env=env, capture_output=True, text=True,
        )
        started = True
        if r.returncode != 0:
            log = ""
            try:
                log = Path(logdir, "pg.log").read_text(errors="replace")
            except OSError:
                pass
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        yield {"port": port}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", datadir, "-m", "immediate", "-w", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(datadir, ignore_errors=True)
        shutil.rmtree(logdir, ignore_errors=True)


def _connect(port, dbname):
    return psycopg.connect(
        host="127.0.0.1", port=port, user="factpull", dbname=dbname, autocommit=True
    )


def _write_sources(src_dir, sources):
    for name, text in sources.items():
        (src_dir / name).write_bytes(text.encode("utf-8"))


def _run_build(capsys, ws, repo_root):
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.mark.parametrize(
    "shape,first,second,table,table_source", SHAPES, ids=[s[0] for s in SHAPES]
)
def test_cs_model_006(pg_server, tmp_path, monkeypatch, capsys, shape, first, second, table, table_source):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    port = pg_server["port"]
    dbname = "fp_" + shape
    with _connect(port, "postgres") as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')

    ws = tmp_path / "ws"
    src = ws / "sources"
    src.mkdir(parents=True)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n[model]\n"
        "provider = \"none\"\n"
        "\n[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + json.dumps(url) + "\n"
        "duckdb_path = " + json.dumps(str(ws / "factpull.duckdb")) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    monkeypatch.chdir(ws)
    repo_root = _repo_root()

    _write_sources(src, first)
    code1, out1, err1 = _run_build(capsys, ws, repo_root)
    assert code1 == 0, "first build failed:\nstdout:\n" + out1 + "\nstderr:\n" + err1

    with _connect(port, dbname) as conn:
        conn.execute("create table public.mine (x integer)")
        conn.execute("insert into public.mine values (7)")

    _write_sources(src, second)
    code2, out2, err2 = _run_build(capsys, ws, repo_root)
    assert code2 == 0, "second build failed:\nstdout:\n" + out2 + "\nstderr:\n" + err2

    emptied = [
        line for line in out2.splitlines()
        if line.startswith("Emptied ") and " to apply the new model: " in line
    ]
    assert emptied, "no Emptied line in stdout:\n" + out2

    lines = second[table_source].strip("\n").split("\n")
    header = lines[0].split(",")
    expected = sorted(tuple(l.split(",")) for l in lines[1:])
    cols = ", ".join('"' + c + '"::text' for c in header)
    with _connect(port, dbname) as conn:
        rows = conn.execute('select ' + cols + ' from public."' + table + '"').fetchall()
        mine = conn.execute("select x from public.mine").fetchall()
    got = sorted(tuple(r) for r in rows)
    assert got == expected
    assert mine == [(7,)]