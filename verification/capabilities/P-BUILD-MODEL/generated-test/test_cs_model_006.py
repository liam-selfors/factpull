# hotdocs-criterion: sha256:5386f09e09dc8b9384e83ee2c00051904b133ddeb10361a7901b47bece121921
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
        pytest.fail("the real dmt command is missing at " + path)
    return path


@pytest.fixture(scope="module")
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found with shutil.which or in /usr/lib/postgresql/*/bin/")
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
        log_path = os.path.join(data_dir, "server.log")
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log_path, "-o", opts, "start"],
            env=env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        started = True
        yield {"port": port}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _url(port, dbname):
    return "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname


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

SHAPE_IDS = [s[0] for s in SHAPES]


def _write_sources(sources_dir, files):
    for name, text in files.items():
        with open(os.path.join(sources_dir, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)


def _run_build(ws, repo_root, capsys):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.mark.parametrize("index", [0, 1, 2, 3], ids=SHAPE_IDS)
def test_cs_model_006(index, pg_server, tmp_path, monkeypatch, capsys):
    import psycopg

    shape_id, first, second, rewritten = SHAPES[index]
    monkeypatch.setenv("FACTPULL_DMT", _real_dmt())
    port = pg_server["port"]
    dbname = "cs_model_006_" + str(index)

    repo_root = str(tmp_path / "root")
    os.makedirs(repo_root)

    with psycopg.connect(_url(port, "postgres"), autocommit=True) as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')

    url = _url(port, dbname)
    ws = str(tmp_path / "ws")
    sources_dir = os.path.join(ws, "sources")
    os.makedirs(sources_dir)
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
    with open(os.path.join(ws, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write(toml)

    _write_sources(sources_dir, first)
    code1, out1, err1 = _run_build(ws, repo_root, capsys)
    assert code1 == 0, "first build failed:\n" + out1 + "\n" + err1

    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")

    _write_sources(sources_dir, second)
    code2, out2, err2 = _run_build(ws, repo_root, capsys)
    assert code2 == 0, "second build failed:\n" + out2 + "\n" + err2
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line
        for line in out2.splitlines()
    ), "no Emptied line on stdout:\n" + out2

    text = second[rewritten]
    lines = [l for l in text.split("\n") if l != ""]
    header = lines[0].split(",")
    expected = sorted(tuple(l.split(",")) for l in lines[1:])
    table = rewritten[: -len(".csv")]
    cols = ", ".join('"' + c + '"::text' for c in header)
    with psycopg.connect(url, autocommit=True) as conn:
        rows = conn.execute("SELECT " + cols + ' FROM public."' + table + '"').fetchall()
        mine = conn.execute("SELECT x FROM public.mine").fetchall()
    actual = sorted(tuple(r) for r in rows)
    assert actual == expected, shape_id + ": table " + table + " holds " + repr(actual)
    assert [tuple(r) for r in mine] == [(7,)]