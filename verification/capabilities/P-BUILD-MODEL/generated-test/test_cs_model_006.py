# hotdocs-criterion: sha256:a675f4febb2e1a79a8eb046f74b14562fec76748a43fa365e15effc5e0f18253
import contextlib
import glob
import os
import shutil
import socket
import subprocess
import sys
import tempfile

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


def find_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt not found at " + path)
    return path


def find_pg_tools():
    initdb = shutil.which("initdb")
    pg_ctl = shutil.which("pg_ctl")
    if initdb and pg_ctl:
        return initdb, pg_ctl
    initdbs = sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"))
    pg_ctls = sorted(glob.glob("/usr/lib/postgresql/*/bin/pg_ctl"))
    initdb = initdb or (initdbs[-1] if initdbs else None)
    pg_ctl = pg_ctl or (pg_ctls[-1] if pg_ctls else None)
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found (PATH or /usr/lib/postgresql/*/bin/)")
    return initdb, pg_ctl


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@contextlib.contextmanager
def postgres_server():
    initdb, pg_ctl = find_pg_tools()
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
                with open(log_path, encoding="utf-8", errors="replace") as fh:
                    log = fh.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def connect(port, dbname):
    import psycopg
    return psycopg.connect(
        "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname, autocommit=True
    )


def write_sources(sources_dir, files):
    for name in os.listdir(sources_dir):
        os.remove(os.path.join(sources_dir, name))
    for name, text in files.items():
        with open(os.path.join(sources_dir, name), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


@pytest.mark.parametrize(
    "shape,first,second,rewritten", SHAPES, ids=[s[0] for s in SHAPES]
)
def test_cs_model_006(shape, first, second, rewritten, tmp_path, monkeypatch, capsys):
    dmt = find_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    with postgres_server() as port:
        dbname = "shape_" + shape
        admin = connect(port, "postgres")
        try:
            admin.execute("CREATE DATABASE " + quote_ident(dbname))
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
            "duckdb_path = " + repr(str(tmp_path / "factpull.duckdb")) + "\n"
            "postgres_url = " + repr(url) + "\n"
        )
        (ws / "factpull.toml").write_text(toml, encoding="utf-8")

        write_sources(str(sources), first)
        capsys.readouterr()
        code1 = build_task.main(["build", "--workspace", str(ws)])
        out1 = capsys.readouterr()
        assert code1 == 0, "first build failed:\n" + out1.out + "\n" + out1.err

        conn = connect(port, dbname)
        try:
            conn.execute("CREATE TABLE public.mine (x integer)")
            conn.execute("INSERT INTO public.mine VALUES (7)")
        finally:
            conn.close()

        write_sources(str(sources), second)
        code2 = build_task.main(["build", "--workspace", str(ws)])
        out2 = capsys.readouterr()
        assert code2 == 0, "second build failed:\n" + out2.out + "\n" + out2.err

        assert any(
            line.startswith("Emptied ") and " to apply the new model: " in line
            for line in out2.out.splitlines()
        ), "no Emptied line in stdout:\n" + out2.out

        text = second[rewritten]
        lines = [l for l in text.split("\n") if l != ""]
        header = lines[0].split(",")
        expected = sorted(tuple(l.split(",")) for l in lines[1:])
        table = rewritten[: -len(".csv")]

        conn = connect(port, dbname)
        try:
            cols = ", ".join(quote_ident(c) + "::text" for c in header)
            rows = conn.execute(
                "SELECT " + cols + " FROM public." + quote_ident(table)
            ).fetchall()
            got = sorted(tuple(r) for r in rows)
            assert got == expected
            mine = conn.execute("SELECT x FROM public.mine").fetchall()
            assert [tuple(r) for r in mine] == [(7,)]
        finally:
            conn.close()