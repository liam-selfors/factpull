# hotdocs-criterion: sha256:375e96a7f6a43a66894921f26fa5bb49f7aa1151a20e6e978c6bf0e376c3d34a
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

import pytest

import build_task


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


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt is missing: no file " + path)
    return path


@pytest.fixture(scope="module")
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if initdb is None or pg_ctl is None:
        pytest.fail("initdb and pg_ctl were not found (shutil.which or /usr/lib/postgresql/*/bin/)")
    import psycopg  # noqa: F401  (a missing psycopg fails the test)

    directory = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = _free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", directory, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        log_path = os.path.join(directory, "server.log")
        started = True
        r = subprocess.run(
            [pg_ctl, "-D", directory, "-w", "-l", log_path,
             "-o", "-h 127.0.0.1 -p " + str(port) + " -k " + directory + " -F", "start"],
            env=env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        yield {"port": port}
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", directory, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(directory, ignore_errors=True)


def _connect(port, dbname):
    import psycopg

    return psycopg.connect(host="127.0.0.1", port=port, user="factpull", dbname=dbname, autocommit=True)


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


def _write_sources(workspace, sources):
    src = os.path.join(workspace, "sources")
    os.makedirs(src, exist_ok=True)
    for name, text in sources.items():
        with open(os.path.join(src, name), "wb") as f:
            f.write(text.encode("utf-8"))


def _run_build(workspace, repo_root, capsys):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", workspace], repo_root=repo_root)
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.mark.parametrize("shape", SHAPES, ids=[s[0] for s in SHAPES])
def test_cs_model_006_model_change_empties_and_reloads(shape, pg_server, tmp_path, monkeypatch, capsys):
    name, first, second, rewritten = shape
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    port = pg_server["port"]

    # A repo_root without gen/: every dependency comes from the tool's own copy.
    repo_root = str(tmp_path / "repo")
    os.makedirs(repo_root)

    dbname = "cs006_" + name
    with _connect(port, "postgres") as conn:
        conn.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
        conn.execute('CREATE DATABASE "' + dbname + '"')

    workspace = str(tmp_path / "ws")
    os.makedirs(workspace)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/" + dbname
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

    _write_sources(workspace, first)
    code1, out1, err1 = _run_build(workspace, repo_root, capsys)
    assert code1 == 0, "first build failed\nstdout:\n" + out1 + "\nstderr:\n" + err1

    with _connect(port, dbname) as conn:
        conn.execute("CREATE TABLE public.mine (x integer)")
        conn.execute("INSERT INTO public.mine VALUES (7)")

    _write_sources(workspace, second)
    code2, out2, err2 = _run_build(workspace, repo_root, capsys)
    assert code2 == 0, "second build failed\nstdout:\n" + out2 + "\nstderr:\n" + err2

    lines = out2.splitlines()
    assert any(
        line.startswith("Emptied ") and " to apply the new model: " in line for line in lines
    ), "no 'Emptied ... to apply the new model: ' line in stdout:\n" + out2

    rows = list(csv.reader(io.StringIO(second[rewritten])))
    header = rows[0]
    expected = sorted(tuple(r) for r in rows[1:])
    table = rewritten[: -len(".csv")]
    select = ", ".join('"' + c + '"::text' for c in header)
    with _connect(port, dbname) as conn:
        got = conn.execute("SELECT " + select + ' FROM public."' + table + '"').fetchall()
        mine = conn.execute("SELECT x FROM public.mine").fetchall()
    actual = sorted(tuple(r) for r in got)
    assert actual == expected
    assert mine == [(7,)]