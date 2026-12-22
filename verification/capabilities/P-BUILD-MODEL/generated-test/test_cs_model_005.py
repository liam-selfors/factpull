# hotdocs-criterion: sha256:4a1d2ceba973bbe84a8994dada89bc8c108fb3b7abca4ffb8b8a5f93bd444842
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


EMPTY_MESSAGE = "factpull: the tables are empty until the next successful build"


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
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


@pytest.fixture
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if initdb is None or pg_ctl is None:
        pytest.fail("initdb and pg_ctl were not found with shutil.which or in /usr/lib/postgresql/*/bin/")
    base = tempfile.mkdtemp(dir="/tmp")
    data_dir = os.path.join(base, "data")
    log_file = os.path.join(base, "server.log")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = _free_port()
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data_dir, "-l", log_file, "-o", options, "start"],
            env=env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            log_text = ""
            if os.path.exists(log_file):
                with open(log_file, encoding="utf-8", errors="replace") as f:
                    log_text = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log_text)
        yield "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
    finally:
        if os.path.isdir(data_dir):
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(base, ignore_errors=True)


def _sql(url, statement):
    import psycopg

    with psycopg.connect(url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(statement)
            if cur.description is not None:
                return cur.fetchall()
            return None


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _build(capsys, workspace, *extra):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", workspace] + list(extra), repo_root=_repo_root())
    out = capsys.readouterr()
    return (0 if code is None else int(code)), out.out, out.err


def test_cs_model_005(tmp_path, monkeypatch, capsys, pg_server):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    url = pg_server
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "duckdb_path = " + repr(str(tmp_path / "factpull.duckdb")).replace("'", "\"") + "\n"
        "postgres_url = \"" + url + "\"\n"
    )
    _write(str(workspace / "factpull.toml"), toml)
    _write(str(sources / "accounts.csv"), "account_id,zone_id\n1,5\n2,6\n")
    _write(str(sources / "zones.csv"), "zone_id,label\n5,abc\n6,def\n")
    ws = str(workspace)

    # First build, then a table of the user's own, then a forced build.
    code, out, err = _build(capsys, ws)
    assert code == 0, out + err
    assert "Emptied" not in out

    _sql(url, "create table public.mine (x integer)")
    _sql(url, "insert into public.mine values (7)")

    code, out, err = _build(capsys, ws, "--force")
    assert code == 0, out + err
    assert "Emptied" not in out

    assert _sql(url, "select count(*) from public.accounts")[0][0] == 2
    assert _sql(url, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _sql(url, "select count(*) from public.factpull_provenance")[0][0] == 8

    # Labels become numbers: the tables are emptied to apply the new model.
    _write(str(sources / "zones.csv"), "zone_id,label\n5,10\n6,20\n")
    code, out, err = _build(capsys, ws)
    assert code == 0, out + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, out
    assert any("accounts" in line and "zones" in line for line in emptied), out
    assert _sql(url, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert _sql(url, "select count(*) from public.accounts")[0][0] == 2
    assert _sql(url, "select x from public.mine") == [(7,)]

    # A view blocks the type change: the build fails with the tables empty.
    _sql(url, "create view public.v as select label from public.zones")
    _write(str(sources / "zones.csv"), "zone_id,label\n5,abc\n6,def\n")
    code, out, err = _build(capsys, ws)
    assert code == 1, out + err
    err_lines = [line for line in err.splitlines() if line.strip()]
    assert err_lines, err
    assert err_lines[-1] == EMPTY_MESSAGE, err
    assert _sql(url, "select count(*) from public.zones")[0][0] == 0

    # Without the view the next build succeeds.
    _sql(url, "drop view public.v")
    code, out, err = _build(capsys, ws)
    assert code == 0, out + err
    assert _sql(url, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _sql(url, "select x from public.mine") == [(7,)]