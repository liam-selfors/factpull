# hotdocs-criterion: sha256:0fd0b7511f33ae53ea62389d9d37ffb7c3fb6c9bc6d8b7fe2d29383c2de3395f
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
        {
            "orders.csv": "order_id,customer_id\n10,1\n",
            "customers.csv": "customer_id,name\n1,a\n",
        },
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
    return matches[-1] if matches else None


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _pg_connect(url):
    import psycopg

    return psycopg.connect(url, autocommit=True)


def _sql(url, statement, fetch=False):
    conn = _pg_connect(url)
    try:
        cur = conn.cursor()
        try:
            cur.execute(statement)
            if fetch:
                return [tuple(r) for r in cur.fetchall()]
            return None
        finally:
            cur.close()
    finally:
        conn.close()


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _write_sources(sources_dir, files):
    os.makedirs(sources_dir, exist_ok=True)
    for name, text in files.items():
        with open(os.path.join(sources_dir, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)


def _run_build(capfd, workspace, repo_root):
    capfd.readouterr()
    rc = build_task.main(["build", "--workspace", workspace], repo_root=repo_root)
    captured = capfd.readouterr()
    return rc, captured.out, captured.err


def test_cs_model_006_model_changes_empty_and_reload_tables(tmp_path, monkeypatch, capfd):
    dmt_path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not (os.path.isfile(dmt_path) and os.access(dmt_path, os.X_OK)):
        pytest.fail("the real dmt command is missing at " + dmt_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl were not found; a real PostgreSQL server is required")

    repo_root = _repo_root()
    pg_env = dict(os.environ)
    pg_env["LC_ALL"] = "C"

    data_dir = tempfile.mkdtemp(dir="/tmp")
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=pg_env,
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr

        port = _free_port()
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", os.path.join(data_dir, "server.log"), "-o", options, "start"],
            env=pg_env,
            capture_output=True,
            text=True,
        )
        started = True
        assert r.returncode == 0, "pg_ctl start failed: " + r.stdout + r.stderr

        admin_url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"

        for index, (label, first, second, rewritten_file, table) in enumerate(SHAPES, start=1):
            dbname = "cs_model_006_shape_" + str(index)
            _sql(admin_url, "CREATE DATABASE " + _quote_ident(dbname))
            url = "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname

            workspace = str(tmp_path / ("ws" + str(index)))
            os.makedirs(workspace)
            toml = (
                "[model]\n"
                "provider = \"none\"\n"
                "\n"
                "[output]\n"
                "target = \"postgres\"\n"
                "postgres_url = " + json.dumps(url) + "\n"
            )
            with open(os.path.join(workspace, "factpull.toml"), "w", encoding="utf-8") as f:
                f.write(toml)
            sources_dir = os.path.join(workspace, "sources")
            _write_sources(sources_dir, first)

            rc, out, err = _run_build(capfd, workspace, repo_root)
            assert rc == 0, label + ": first build exit " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err

            _sql(url, "CREATE TABLE public.mine (x integer)")
            _sql(url, "INSERT INTO public.mine (x) VALUES (7)")

            _write_sources(sources_dir, second)

            rc, out, err = _run_build(capfd, workspace, repo_root)
            assert rc == 0, label + ": second build exit " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err
            assert any(
                line.startswith("Emptied ") and " to apply the new model: " in line
                for line in out.splitlines()
            ), label + ": no 'Emptied ... to apply the new model: ' line in stdout:\n" + out

            reader = csv.reader(io.StringIO(second[rewritten_file], newline=""))
            rows = list(reader)
            header, data = rows[0], rows[1:]
            cols = ", ".join(_quote_ident(c) for c in header)
            got = _sql(url, "SELECT " + cols + " FROM public." + _quote_ident(table), fetch=True)
            got_text = sorted(tuple(None if v is None else str(v) for v in row) for row in got)
            expected = sorted(tuple(row) for row in data)
            assert len(got) == len(data), label + ": rows " + repr(got)
            assert got_text == expected, label + ": " + repr(got_text) + " != " + repr(expected)

            mine = _sql(url, "SELECT x FROM public.mine", fetch=True)
            assert mine == [(7,)], label + ": public.mine holds " + repr(mine)
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=pg_env,
                capture_output=True,
                text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)