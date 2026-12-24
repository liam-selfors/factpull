# hotdocs-criterion: sha256:820daaf84b2c38bfb1185b300533afb639573dde692aa7970df2d7c7fb672acc
"""CS-MODEL-006: model changes that dmt refuses on PostgreSQL empty Factpull's
tables (step 7r), apply the new model, reload the rows and leave the user's
own tables alone."""

import glob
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
        "t",
        "t.csv",
    ),
    (
        "generated key needed",
        {"t.csv": "id,name\n1,a\n2,b\n"},
        {"t.csv": "id,name\n1,a\n1,b\n"},
        "t",
        "t.csv",
    ),
    (
        "renamed column",
        {"t.csv": "id,v\n1,abc\n"},
        {"t.csv": "id,w\n1,abc\n"},
        "t",
        "t.csv",
    ),
    (
        "new relationship",
        {
            "orders.csv": "order_id,cust\n10,1\n",
            "customers.csv": "customer_id,name\n1,a\n",
        },
        {"orders.csv": "order_id,customer_id\n10,1\n"},
        "orders",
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


def _write_sources(src_dir, files):
    for name, text in files.items():
        with open(os.path.join(src_dir, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


def _run_build(ws, capsys, repo_root):
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_cs_model_006_model_changes_empty_and_reload(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found with shutil.which or in /usr/lib/postgresql/*/bin/")

    import psycopg

    repo_root = _tool_root()
    pg_env = dict(os.environ)
    pg_env["LC_ALL"] = "C"

    base = tempfile.mkdtemp(dir="/tmp")
    data_dir = os.path.join(base, "data")
    log_file = os.path.join(base, "server.log")
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=pg_env, capture_output=True, text=True, timeout=300,
        )
        assert r.returncode == 0, "initdb failed:\n" + r.stdout + r.stderr

        port = _free_port()
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data_dir, "-l", log_file,
             "-o", "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F", "start"],
            env=pg_env, capture_output=True, text=True, timeout=300,
        )
        started = True
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_file):
                with open(log_file, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            pytest.fail("pg_ctl start failed:\n" + r.stdout + r.stderr + log)

        def connect(dbname):
            return psycopg.connect(host="127.0.0.1", port=port, user="factpull",
                                   dbname=dbname, autocommit=True)

        for i, (label, first, second, table, source) in enumerate(SHAPES, start=1):
            dbname = "fp_shape_" + str(i)
            with connect("postgres") as conn:
                conn.execute("CREATE DATABASE " + _qi(dbname))

            ws = str(tmp_path / ("ws" + str(i)))
            src_dir = os.path.join(ws, "sources")
            os.makedirs(src_dir)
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
                "duckdb_path = " + json.dumps(os.path.join(ws, "factpull.duckdb")) + "\n"
                "postgres_url = " + json.dumps(url) + "\n"
            )
            with open(os.path.join(ws, "factpull.toml"), "w", encoding="utf-8") as f:
                f.write(toml)

            _write_sources(src_dir, first)
            rc, out, err = _run_build(ws, capsys, repo_root)
            assert rc == 0, label + ": first build exit " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err

            with connect(dbname) as conn:
                conn.execute("CREATE TABLE public.mine (x integer)")
                conn.execute("INSERT INTO public.mine VALUES (7)")

            _write_sources(src_dir, second)
            rc, out, err = _run_build(ws, capsys, repo_root)
            assert rc == 0, label + ": second build exit " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err
            assert any(
                line.startswith("Emptied ") and " to apply the new model: " in line
                for line in out.splitlines()
            ), label + ": no 7r Emptied line\nstdout:\n" + out + "\nstderr:\n" + err

            lines = second[source].split("\n")
            header = lines[0].split(",")
            data = [line.split(",") for line in lines[1:] if line != ""]
            cols = ", ".join(_qi(c) for c in header)
            with connect(dbname) as conn:
                got = conn.execute("SELECT " + cols + " FROM public." + _qi(table)).fetchall()
                mine = conn.execute("SELECT x FROM public.mine").fetchall()
            got_rows = sorted(tuple(None if v is None else str(v) for v in row) for row in got)
            want_rows = sorted(tuple(row) for row in data)
            assert len(got) == len(data), label + ": rows " + repr(got)
            assert got_rows == want_rows, label + ": rows " + repr(got_rows) + " != " + repr(want_rows)
            assert mine == [(7,)], label + ": public.mine holds " + repr(mine)
    finally:
        if started:
            subprocess.run([pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                           env=pg_env, capture_output=True, text=True, timeout=120)
        shutil.rmtree(base, ignore_errors=True)