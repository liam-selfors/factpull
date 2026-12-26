# hotdocs-criterion: sha256:2f7297a586dfff4a0b4da1f391cd34aa72c5674584bd342b9e0eabc047f655ff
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
        "new column, no blanks",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name,city\n1,a,Oslo\n2,b,Rome\n"},
        "t.csv",
        "t",
    ),
    (
        "generated key needed",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name\n1,a\n1,b\n"},
        "t.csv",
        "t",
    ),
    (
        "renamed column",
        {"t.csv": "id,v\n1,abc\n"},
        {"t.csv": "id,w\n1,abc\n"},
        "t.csv",
        "t",
    ),
    (
        "new relationship",
        {
            "orders.csv": "order_id,cust\n10,1\n",
            "customers.csv": "customer_id,name\n1,a\n",
        },
        {"orders.csv": "order_id,customer_id\n10,1\n"},
        "orders.csv",
        "orders",
    ),
]


def _repo_root():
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


@pytest.fixture(scope="module")
def pg_server():
    import psycopg  # noqa: F401  (must be real; failing import fails the test)

    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found with shutil.which or /usr/lib/postgresql/*/bin/")

    base = tempfile.mkdtemp(dir="/tmp")
    data = os.path.join(base, "data")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        port = _free_port()
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data, "-o", opts, "-l", os.path.join(base, "server.log"), "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        assert r.returncode == 0, "pg_ctl start failed: " + r.stdout + r.stderr
        yield {"port": port}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(base, ignore_errors=True)


def _url(port, db):
    return "postgresql://factpull@127.0.0.1:" + str(port) + "/" + db


def _write_sources(sources_dir, files):
    for name, text in files.items():
        with open(os.path.join(sources_dir, name), "wb") as f:
            f.write(text.encode("utf-8"))


def _expected_rows(text):
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[0]
    return header, sorted(tuple(r) for r in rows[1:])


@pytest.mark.parametrize("shape", SHAPES, ids=[s[0] for s in SHAPES])
def test_cs_model_006(shape, pg_server, tmp_path, monkeypatch, capsys):
    import psycopg

    label, first, second, rewritten_file, table = shape

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    port = pg_server["port"]
    db = "fp_cs006_" + str(SHAPES.index(shape))
    with psycopg.connect(_url(port, "postgres"), autocommit=True) as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + db + '"')
        conn.execute('CREATE DATABASE "' + db + '"')
    url = _url(port, db)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "duckdb_path = " + json.dumps(str(ws / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    _write_sources(str(sources), first)

    repo_root = _repo_root()

    rc1 = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    out1 = capsys.readouterr()
    assert rc1 == 0, "first build failed:\n" + out1.out + "\n" + out1.err

    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")

    _write_sources(str(sources), second)

    rc2 = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    out2 = capsys.readouterr()
    assert rc2 == 0, "second build failed:\n" + out2.out + "\n" + out2.err

    lines = out2.out.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no 7r Emptied line in stdout:\n" + out2.out

    header, expected = _expected_rows(second[rewritten_file])
    cols = ", ".join('"' + c + '"::text' for c in header)
    with psycopg.connect(url) as conn:
        got = conn.execute("SELECT " + cols + ' FROM public."' + table + '"').fetchall()
        mine = conn.execute("SELECT x FROM public.mine").fetchall()
    assert sorted(tuple(r) for r in got) == expected
    assert len(got) == len(expected)
    assert [tuple(r) for r in mine] == [(7,)]