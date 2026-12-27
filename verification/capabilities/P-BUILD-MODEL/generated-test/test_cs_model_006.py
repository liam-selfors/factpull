# hotdocs-criterion: sha256:5f127c2280a4572d91265d59adc7812eafafa9323d1d13aac171ecc4c5d0cddc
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


def get_build_task():
    import build_task
    return build_task


def repo_root_for(build_task):
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt is missing: no file " + repr(path))
    return path


def find_pg_tool(name):
    found = shutil.which(name)
    if found:
        return found
    matches = sorted(glob.glob("/usr/lib/postgresql/*/bin/" + name))
    if matches:
        return matches[-1]
    pytest.fail("PostgreSQL tool " + repr(name) + " not found with shutil.which or in /usr/lib/postgresql/*/bin/")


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
    try:
        import psycopg  # noqa: F401
    except ImportError as exc:
        pytest.fail("psycopg is not installed: " + str(exc))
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
        port = free_port()
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        started = True
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", os.path.join(data_dir, "server.log"),
             "-o", options, "start"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "pg_ctl start failed: " + r.stdout + r.stderr
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def connect(port, dbname, autocommit=False):
    import psycopg
    conninfo = "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=" + dbname
    return psycopg.connect(conninfo, autocommit=autocommit)


def write_files(sources_dir, files):
    for name, text in files.items():
        with open(os.path.join(sources_dir, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)


CUSTOMERS = "customer_id,name\n1,a\n"

SHAPES = [
    ("new_column_no_blanks",
     {"t.csv": "id,name\n1,a\n2,b\n"},
     {"t.csv": "id,name,city\n1,a,Oslo\n2,b,Rome\n"},
     "t", "t.csv"),
    ("generated_key_needed",
     {"t.csv": "id,name\n1,a\n2,b\n"},
     {"t.csv": "id,name\n1,a\n1,b\n"},
     "t", "t.csv"),
    ("renamed_column",
     {"t.csv": "id,v\n1,abc\n"},
     {"t.csv": "id,w\n1,abc\n"},
     "t", "t.csv"),
    ("new_relationship",
     {"orders.csv": "order_id,cust\n10,1\n", "customers.csv": CUSTOMERS},
     {"orders.csv": "order_id,customer_id\n10,1\n", "customers.csv": CUSTOMERS},
     "orders", "orders.csv"),
]

SHAPE_IDS = [s[0] for s in SHAPES]


@pytest.mark.parametrize("index", list(range(len(SHAPES))), ids=SHAPE_IDS)
def test_cs_model_006_model_change_empties_and_reloads(index, pg_server, tmp_path, monkeypatch, capsys):
    build_task = get_build_task()
    repo_root = repo_root_for(build_task)
    name, first, second, table, table_file = SHAPES[index]
    port = pg_server
    monkeypatch.setenv("FACTPULL_DMT", real_dmt())

    dbname = "cs6_" + str(index)
    admin = connect(port, "postgres", autocommit=True)
    try:
        admin.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        admin.execute('CREATE DATABASE "' + dbname + '"')
    finally:
        admin.close()

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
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
    write_files(str(sources), first)

    capsys.readouterr()
    code1 = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    out1 = capsys.readouterr()
    assert code1 == 0, "first build failed:\n" + out1.out + "\n" + out1.err

    conn = connect(port, dbname, autocommit=True)
    try:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")
    finally:
        conn.close()

    write_files(str(sources), second)

    code2 = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    out2 = capsys.readouterr()
    assert code2 == 0, "second build failed:\n" + out2.out + "\n" + out2.err
    lines = out2.out.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no Emptied line in stdout:\n" + out2.out

    rows = list(csv.reader(io.StringIO(second[table_file])))
    header, data = rows[0], rows[1:]
    expected = sorted(tuple(r) for r in data)

    conn = connect(port, dbname, autocommit=True)
    try:
        cols = ", ".join('"' + c + '"' for c in header)
        got = conn.execute("SELECT " + cols + ' FROM public."' + table + '"').fetchall()
        got = sorted(tuple(None if v is None else str(v) for v in r) for r in got)
        assert got == expected, (
            "table " + table + " holds " + repr(got) + ", expected " + repr(expected)
        )
        mine = conn.execute("SELECT x FROM public.mine").fetchall()
        assert [tuple(r) for r in mine] == [(7,)]
    finally:
        conn.close()