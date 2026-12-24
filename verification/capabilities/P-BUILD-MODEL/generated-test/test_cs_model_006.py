# hotdocs-criterion: sha256:5194df9a06ba655527111cf8b17aef9da929a174adb16580239c5ad374cfc6ec
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile

import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt is missing: " + path)
    return path


def find_pg_tool(name):
    found = shutil.which(name)
    if found:
        return found
    matches = sorted(glob.glob("/usr/lib/postgresql/*/bin/" + name))
    if matches:
        return matches[-1]
    return None


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(scope="module")
def pg_server():
    initdb = find_pg_tool("initdb")
    pg_ctl = find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found with shutil.which or in /usr/lib/postgresql/*/bin/")
    base = tempfile.mkdtemp(dir="/tmp")
    data = os.path.join(base, "data")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        started = True
        r = subprocess.run(
            [pg_ctl, "-D", data, "-w", "-l", os.path.join(base, "server.log"),
             "-o", "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F", "start"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "pg_ctl start failed: " + r.stdout + r.stderr
        yield port
    finally:
        if started:
            subprocess.run([pg_ctl, "-D", data, "-m", "immediate", "stop"],
                           env=env, capture_output=True, text=True)
        shutil.rmtree(base, ignore_errors=True)


def pg_connect(port, dbname, autocommit=False):
    import psycopg
    return psycopg.connect(
        "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname, autocommit=autocommit
    )


def create_database(port, dbname):
    conn = pg_connect(port, "postgres", autocommit=True)
    try:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')
    finally:
        conn.close()


def make_workspace(tmp_path, port, dbname):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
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
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    return ws


def write_sources(ws, files):
    for name, content in files.items():
        (ws / "sources" / name).write_bytes(content.encode("utf-8"))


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


def run_build(capsys, ws, repo_root):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.mark.parametrize("shape", SHAPES, ids=[s[0] for s in SHAPES])
def test_cs_model_006(shape, pg_server, tmp_path, monkeypatch, capsys):
    name, first, second, table, source_name = shape
    port = pg_server
    monkeypatch.setenv("FACTPULL_DMT", real_dmt())

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    repo_root = str(repo_root)

    dbname = "cs_model_006_" + name
    create_database(port, dbname)
    ws = make_workspace(tmp_path, port, dbname)

    write_sources(ws, first)
    code1, out1, err1 = run_build(capsys, ws, repo_root)
    assert code1 == 0, "first build failed\nstdout:\n" + out1 + "\nstderr:\n" + err1

    conn = pg_connect(port, dbname)
    try:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")
        conn.commit()
    finally:
        conn.close()

    write_sources(ws, second)
    code2, out2, err2 = run_build(capsys, ws, repo_root)
    assert code2 == 0, "second build failed\nstdout:\n" + out2 + "\nstderr:\n" + err2

    lines = out2.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no Emptied line in stdout:\n" + out2

    text = second[source_name]
    src_lines = text.split("\n")
    header = src_lines[0].split(",")
    data = [l.split(",") for l in src_lines[1:] if l != ""]

    conn = pg_connect(port, dbname)
    try:
        cols = ", ".join('"' + c + '"::text' for c in header)
        rows = conn.execute("SELECT " + cols + ' FROM public."' + table + '"').fetchall()
        actual = sorted([list(r) for r in rows])
        assert actual == sorted(data), (
            "table " + table + " holds " + repr(actual) + ", expected " + repr(sorted(data))
        )
        mine = conn.execute("SELECT x FROM public.mine").fetchall()
        assert [tuple(r) for r in mine] == [(7,)]
    finally:
        conn.close()