# hotdocs-criterion: sha256:aca938677ea9f657e276ffb01ac72652bdcc3efa869fc70f594050ff6f590817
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _find_pg_binary(name):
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
    initdb = _find_pg_binary("initdb")
    pg_ctl = _find_pg_binary("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found (shutil.which or /usr/lib/postgresql/*/bin/)")
    datadir = tempfile.mkdtemp(dir="/tmp")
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
        logfile = os.path.join(datadir, "server.log")
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + datadir + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", datadir, "-w", "-l", logfile, "-o", options, "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        if r.returncode != 0:
            log = ""
            if os.path.exists(logfile):
                with open(logfile, encoding="utf-8", errors="replace") as fh:
                    log = fh.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", datadir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(datadir, ignore_errors=True)


@pytest.fixture
def real_dmt(monkeypatch):
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt not found at " + path)
    monkeypatch.setenv("FACTPULL_DMT", path)
    return path


def _connect(port, dbname):
    import psycopg
    return psycopg.connect(
        "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname, autocommit=True
    )


def _run_build(workspace):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = build_task.main(["build", "--workspace", workspace], repo_root=_tool_root())
    return code, out.getvalue(), err.getvalue()


def _write_sources(workspace, files):
    src = os.path.join(workspace, "sources")
    os.makedirs(src, exist_ok=True)
    for name in os.listdir(src):
        os.remove(os.path.join(src, name))
    for name, text in files.items():
        with open(os.path.join(src, name), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)


SHAPES = [
    (
        "new_column",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name,city\n1,a,Oslo\n2,b,Rome\n"},
        "t", "t.csv",
    ),
    (
        "generated_key",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name\n1,a\n1,b\n"},
        "t", "t.csv",
    ),
    (
        "renamed_column",
        {"t.csv": "id,v\n1,abc\n"},
        {"t.csv": "id,w\n1,abc\n"},
        "t", "t.csv",
    ),
    (
        "new_relationship",
        {"orders.csv": "order_id,cust\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        {"orders.csv": "order_id,customer_id\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        "orders", "orders.csv",
    ),
]


@pytest.mark.parametrize("shape", SHAPES, ids=[s[0] for s in SHAPES])
def test_cs_model_006_model_change_empties_and_reloads(shape, pg_server, real_dmt, tmp_path):
    name, first, second, table, table_file = shape
    port = pg_server
    dbname = "cs006_" + name

    admin = _connect(port, "postgres")
    try:
        admin.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        admin.execute('CREATE DATABASE "' + dbname + '"')
    finally:
        admin.close()

    workspace = str(tmp_path / ("ws_" + name))
    os.makedirs(workspace)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + '"' + url + '"' + "\n"
    )
    with open(os.path.join(workspace, "factpull.toml"), "w", encoding="utf-8") as fh:
        fh.write(toml)

    _write_sources(workspace, first)
    code1, out1, err1 = _run_build(workspace)
    assert code1 == 0, "first build failed:\nstdout:\n" + out1 + "\nstderr:\n" + err1

    conn = _connect(port, dbname)
    try:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")
    finally:
        conn.close()

    _write_sources(workspace, second)
    code2, out2, err2 = _run_build(workspace)
    assert code2 == 0, "second build failed:\nstdout:\n" + out2 + "\nstderr:\n" + err2

    lines = out2.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no 'Emptied ... to apply the new model: ...' line in stdout:\n" + out2

    text = second[table_file]
    src_lines = [l for l in text.split("\n") if l != ""]
    header = src_lines[0].split(",")
    expected = sorted(tuple(l.split(",")) for l in src_lines[1:])

    conn = _connect(port, dbname)
    try:
        cols = ", ".join('"' + c + '"' for c in header)
        rows = conn.execute("SELECT " + cols + ' FROM public."' + table + '"').fetchall()
        mine = conn.execute("SELECT x FROM public.mine").fetchall()
    finally:
        conn.close()

    actual = sorted(tuple(str(v) for v in row) for row in rows)
    assert actual == expected, "table " + table + " rows " + repr(actual) + " != " + repr(expected)
    assert [tuple(r) for r in mine] == [(7,)]