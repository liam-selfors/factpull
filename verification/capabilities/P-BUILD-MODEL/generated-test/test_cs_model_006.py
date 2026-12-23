# hotdocs-criterion: sha256:a48a0b84272b91743d09a0e8d3bc6f8f6d011fc66971c5cf84fe89630cf2ae1d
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


def _tool_root():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _find_pg_tool(name):
    found = shutil.which(name)
    if found:
        return found
    matches = sorted(glob.glob("/usr/lib/postgresql/*/bin/" + name))
    if matches:
        return matches[-1]
    return None


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt is missing at " + path)
    return path


@pytest.fixture(scope="module")
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found")
    import psycopg  # real psycopg, never faked

    base = tempfile.mkdtemp(dir="/tmp")
    data = os.path.join(base, "data")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = _free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, r.stdout + r.stderr
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data, "-l", os.path.join(base, "server.log"),
             "-o", "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F", "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        if r.returncode != 0:
            log = ""
            try:
                with open(os.path.join(base, "server.log"), encoding="utf-8", errors="replace") as f:
                    log = f.read()
            except OSError:
                pass
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        yield {"port": port, "psycopg": psycopg}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(base, ignore_errors=True)


def _conninfo(port, dbname):
    return "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=" + dbname


def _write_sources(ws, files):
    src = ws / "sources"
    src.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        with open(src / name, "w", encoding="utf-8", newline="") as f:
            f.write(text)


def _toml_str(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _run_build(ws, capsys):
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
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
    with psycopg.connect(_conninfo(port, "postgres"), autocommit=True) as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')

    ws = tmp_path / "ws"
    ws.mkdir()
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname
    toml = (
        "[model]\n"
        'provider = "none"\n'
        "\n"
        "[output]\n"
        'target = "postgres"\n'
        "postgres_url = " + _toml_str(url) + "\n"
        "duckdb_path = " + _toml_str(str(ws / "factpull.duckdb")) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    _write_sources(ws, first)
    monkeypatch.chdir(ws)

    rc1, out1, err1 = _run_build(ws, capsys)
    assert rc1 == 0, "first build failed\nstdout:\n" + out1 + "\nstderr:\n" + err1

    with psycopg.connect(_conninfo(port, dbname), autocommit=True) as conn:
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
    expected = sorted(tuple(l.split(",")) for l in lines[1:])
    table = rewritten.rsplit(".", 1)[0]

    cols = ", ".join('"' + c + '"::text' for c in header)
    with psycopg.connect(_conninfo(port, dbname), autocommit=True) as conn:
        rows = conn.execute("SELECT " + cols + ' FROM public."' + table + '"').fetchall()
        mine = conn.execute("SELECT x FROM public.mine").fetchall()

    actual = sorted(tuple(r) for r in rows)
    assert actual == expected
    assert [tuple(r) for r in mine] == [(7,)]