# hotdocs-criterion: sha256:a3a15d36b8ea4348b05305a3ea721e893f416c6f7cc52288cd939aa6129d2f95
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile

import pytest

import psycopg

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


@pytest.fixture
def pg_server():
    initdb = find_pg_tool("initdb")
    pg_ctl = find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found on PATH or under /usr/lib/postgresql/*/bin/")
    data_dir = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed:\n" + r.stdout + r.stderr
        log_path = os.path.join(data_dir, "server.log")
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data_dir, "-o", opts, "-l", log_path, "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        if r.returncode != 0:
            log = ""
            try:
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            except OSError:
                pass
            pytest.fail("pg_ctl start failed:\n" + r.stdout + r.stderr + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def connect(port):
    return psycopg.connect(
        host="127.0.0.1", port=port, user="factpull", dbname="postgres", autocommit=True
    )


def fetch(port, sql):
    with connect(port) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()


def execute(port, sql):
    with connect(port) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)


def run_build(capsys, repo_root, workspace, *extra):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", workspace] + list(extra), repo_root=repo_root)
    out, err = capsys.readouterr()
    return code, out, err


def names_in(line, name):
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", line) is not None


def test_cs_model_005_postgres_rebuild_empties_only_factpull_tables(tmp_path, monkeypatch, capsys, pg_server):
    port = pg_server

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    repo_root = str(tmp_path / "repo")
    os.makedirs(repo_root)

    workspace = str(tmp_path / "ws")
    sources = os.path.join(workspace, "sources")
    os.makedirs(sources)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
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
    write_text(os.path.join(workspace, "factpull.toml"), toml)
    write_text(os.path.join(sources, "accounts.csv"), "account_id,zone_id\n1,5\n2,6\n")
    zones_path = os.path.join(sources, "zones.csv")
    write_text(zones_path, "zone_id,label\n5,abc\n6,def\n")

    # First build, then a table of the user's own, then a forced build.
    code, out, err = run_build(capsys, repo_root, workspace)
    assert code == 0, "first build failed:\n" + out + err
    assert "Emptied" not in out, out

    execute(port, "create table public.mine (x integer)")
    execute(port, "insert into public.mine (x) values (7)")

    code, out, err = run_build(capsys, repo_root, workspace, "--force")
    assert code == 0, "forced build failed:\n" + out + err
    assert "Emptied" not in out, out

    assert fetch(port, "select count(*) from public.accounts")[0][0] == 2
    assert fetch(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert fetch(port, "select count(*) from public.factpull_provenance")[0][0] == 8

    # A changed column type: Factpull's tables are emptied, the user's table stays.
    write_text(zones_path, "zone_id,label\n5,10\n6,20\n")
    code, out, err = run_build(capsys, repo_root, workspace)
    assert code == 0, "build after type change failed:\n" + out + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, "no Emptied line in stdout:\n" + out
    assert any(names_in(line, "accounts") and names_in(line, "zones") for line in emptied), emptied
    assert fetch(port, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert fetch(port, "select count(*) from public.accounts")[0][0] == 2
    assert fetch(port, "select x from public.mine") == [(7,)]

    # A view blocks the type change: the build fails and the tables stay empty.
    execute(port, "create view public.v as select label from public.zones")
    write_text(zones_path, "zone_id,label\n5,abc\n6,def\n")
    code, out, err = run_build(capsys, repo_root, workspace)
    assert code == 1, "expected exit 1:\n" + out + err
    err_lines = [line for line in err.splitlines() if line.strip()]
    assert err_lines, "no stderr"
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
    assert fetch(port, "select count(*) from public.zones")[0][0] == 0

    # Without the view the build succeeds again.
    execute(port, "drop view public.v")
    code, out, err = run_build(capsys, repo_root, workspace)
    assert code == 0, "build after dropping the view failed:\n" + out + err
    assert fetch(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert fetch(port, "select x from public.mine") == [(7,)]