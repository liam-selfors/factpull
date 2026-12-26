# hotdocs-criterion: sha256:0acdc6a301ae6862dc983046edfa26383731748928c092aa60a70f165d89a762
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _find_pg_tools():
    initdb = shutil.which("initdb")
    pg_ctl = shutil.which("pg_ctl")
    if initdb and pg_ctl:
        return initdb, pg_ctl
    initdbs = sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"))
    pg_ctls = sorted(glob.glob("/usr/lib/postgresql/*/bin/pg_ctl"))
    if initdbs and pg_ctls:
        return initdbs[-1], pg_ctls[-1]
    pytest.fail("initdb and pg_ctl not found (PATH or /usr/lib/postgresql/*/bin/)")


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(scope="module")
def pg_server():
    import psycopg  # real driver, never faked

    initdb, pg_ctl = _find_pg_tools()
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    data_dir = tempfile.mkdtemp(dir="/tmp")
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        port = _free_port()
        log = os.path.join(data_dir, "server.log")
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log, "-o", opts, "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        if r.returncode != 0:
            text = ""
            if os.path.exists(log):
                with open(log, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + text)
        yield {"port": port, "psycopg": psycopg}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


SHAPES = [
    (
        "new_column",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name,city\n1,a,Oslo\n2,b,Rome\n"},
        "t.csv",
        "t",
    ),
    (
        "generated_key",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name\n1,a\n1,b\n"},
        "t.csv",
        "t",
    ),
    (
        "renamed_column",
        {"t.csv": "id,v\n1,abc\n"},
        {"t.csv": "id,w\n1,abc\n"},
        "t.csv",
        "t",
    ),
    (
        "new_relationship",
        {"orders.csv": "order_id,cust\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        {"orders.csv": "order_id,customer_id\n10,1\n"},
        "orders.csv",
        "orders",
    ),
]


def _write_sources(ws, files):
    src = os.path.join(ws, "sources")
    os.makedirs(src, exist_ok=True)
    for name, content in files.items():
        with open(os.path.join(src, name), "wb") as f:
            f.write(content.encode("utf-8"))


def _build(ws, capsys):
    code = build_task.main(["build", "--workspace", ws], repo_root=_tool_root())
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.mark.parametrize("shape", SHAPES, ids=[s[0] for s in SHAPES])
def test_cs_model_006(shape, pg_server, tmp_path, monkeypatch, capsys):
    name, first, second, rewritten_file, table = shape
    psycopg = pg_server["psycopg"]
    port = pg_server["port"]
    monkeypatch.setenv("FACTPULL_DMT", _real_dmt())

    dbname = "shape_" + name
    admin = "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres"
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')
    dsn = "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=" + dbname

    ws = str(tmp_path / "ws")
    os.makedirs(ws)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname
    toml = (
        "[sources]\n"
        + "paths = [" + repr("sources") + "]\n"
        + "\n[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "target = " + repr("postgres") + "\n"
        + "duckdb_path = " + repr(str(tmp_path / "factpull.duckdb")) + "\n"
        + "postgres_url = " + repr(url) + "\n"
    )
    with open(os.path.join(ws, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write(toml)

    _write_sources(ws, first)
    code1, out1, err1 = _build(ws, capsys)
    assert code1 == 0, "first build failed:\n" + out1 + "\n" + err1

    with psycopg.connect(dsn) as conn:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")
        conn.commit()

    _write_sources(ws, second)
    code2, out2, err2 = _build(ws, capsys)
    assert code2 == 0, "second build failed:\n" + out2 + "\n" + err2

    lines = out2.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no Emptied line in stdout:\n" + out2

    text = second[rewritten_file]
    src_lines = [ln for ln in text.split("\n") if ln != ""]
    header = src_lines[0].split(",")
    expected = sorted(tuple(ln.split(",")) for ln in src_lines[1:])

    cols = ", ".join('"' + c + '"::text' for c in header)
    with psycopg.connect(dsn) as conn:
        rows = conn.execute("SELECT " + cols + ' FROM public."' + table + '"').fetchall()
        mine = conn.execute("SELECT x FROM public.mine").fetchall()
    got = sorted(tuple(r) for r in rows)
    assert got == expected
    assert [tuple(r) for r in mine] == [(7,)]