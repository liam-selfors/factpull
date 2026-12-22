# hotdocs-criterion: sha256:94cd7ffe398b7b4ccca36a78b5dc2058d8ca54a580a58b87a673283ae3154ab1
"""AC-LOAD-012: empty_tables empties Factpull tables only when needed, never
with CASCADE, refuses foreign keys from outside, and raises LoadError when it
cannot connect."""

import glob
import os
import shutil
import socket
import subprocess
import tempfile

import pytest

import record_loader


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _pg_bindir():
    initdb = shutil.which("initdb")
    if initdb and shutil.which("pg_ctl") and shutil.which("psql"):
        return os.path.dirname(initdb)
    pg_config = shutil.which("pg_config")
    candidates = []
    if pg_config:
        try:
            out = subprocess.run(
                [pg_config, "--bindir"], capture_output=True, text=True, check=True
            ).stdout.strip()
            if out:
                candidates.append(out)
        except (OSError, subprocess.CalledProcessError):
            pass
    for pattern in (
        "/opt/homebrew/opt/postgresql*/bin",
        "/usr/local/opt/postgresql*/bin",
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/lib/postgresql/*/bin",
        "/usr/local/pgsql/bin",
        "/Applications/Postgres.app/Contents/Versions/*/bin",
    ):
        candidates.extend(sorted(glob.glob(pattern), reverse=True))
    for d in candidates:
        if all(os.path.isfile(os.path.join(d, n)) for n in ("initdb", "pg_ctl", "psql")):
            return d
    return None


def _env():
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    env.pop("PGPASSWORD", None)
    env.pop("PGSERVICE", None)
    return env


@pytest.fixture
def pg_server():
    bindir = _pg_bindir()
    if bindir is None:
        pytest.skip("PostgreSQL server binaries (initdb, pg_ctl, psql) not found")
    workdir = tempfile.mkdtemp(prefix="pg-ac-load-012-")
    datadir = os.path.join(workdir, "data")
    logfile = os.path.join(workdir, "server.log")
    env = _env()
    started = False
    try:
        subprocess.run(
            [
                os.path.join(bindir, "initdb"),
                "-D", datadir,
                "-U", "postgres",
                "-A", "trust",
                "--encoding=UTF8",
                "--locale=C",
            ],
            check=True, capture_output=True, text=True, env=env,
        )
        port = _free_port()
        with open(os.path.join(datadir, "postgresql.conf"), "a", encoding="utf-8") as f:
            f.write("\nport = " + str(port) + "\n")
            f.write("listen_addresses = '127.0.0.1'\n")
            f.write("unix_socket_directories = ''\n")
            f.write("fsync = off\n")
        subprocess.run(
            [os.path.join(bindir, "pg_ctl"), "-D", datadir, "-l", logfile, "-w", "-t", "60", "start"],
            check=True, capture_output=True, text=True, env=env,
        )
        started = True
        url = "postgresql://postgres@127.0.0.1:" + str(port) + "/postgres"
        yield {"url": url, "psql": os.path.join(bindir, "psql")}
    finally:
        if started:
            subprocess.run(
                [os.path.join(bindir, "pg_ctl"), "-D", datadir, "-m", "fast", "-w", "stop"],
                capture_output=True, text=True, env=env,
            )
        shutil.rmtree(workdir, ignore_errors=True)


def _psql(server, sql):
    proc = subprocess.run(
        [server["psql"], "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1",
         "-d", server["url"], "-c", sql],
        capture_output=True, text=True, env=_env(),
    )
    assert proc.returncode == 0, proc.stderr
    return [line for line in proc.stdout.splitlines() if line != ""]


def _rows(server, table):
    return _psql(server, "SELECT * FROM public." + table + " ORDER BY 1")


def _snapshot(server, tables):
    return {t: _rows(server, t) for t in tables}


BASE_TABLES = ["a", "b", "c", "factpull_provenance", "mine"]


def test_empty_tables_against_real_postgres(pg_server):
    url = pg_server["url"]
    _psql(
        pg_server,
        "CREATE TABLE public.a (id INTEGER PRIMARY KEY);"
        "INSERT INTO public.a VALUES (1);"
        "CREATE TABLE public.b (id INTEGER, a_id INTEGER,"
        " CONSTRAINT fk_a FOREIGN KEY (a_id) REFERENCES public.a (id));"
        "INSERT INTO public.b VALUES (1, 1);"
        "CREATE TABLE public.c (id INTEGER);"
        "CREATE TABLE public.factpull_provenance (entity VARCHAR);"
        "INSERT INTO public.factpull_provenance VALUES ('customers');"
        "CREATE TABLE public.mine (x INTEGER);"
        "INSERT INTO public.mine VALUES (7);",
    )
    before = _snapshot(pg_server, BASE_TABLES)
    assert before == {
        "a": ["1"],
        "b": ["1|1"],
        "c": [],
        "factpull_provenance": ["customers"],
        "mine": ["7"],
    }

    # No changed table holds a row: nothing changes, [] is returned.
    assert record_loader.empty_tables(url, "public", [], ["a", "b", "c"]) == []
    assert _snapshot(pg_server, BASE_TABLES) == before

    assert record_loader.empty_tables(url, "public", ["c"], ["a", "b", "c"]) == []
    assert _snapshot(pg_server, BASE_TABLES) == before

    assert record_loader.empty_tables(
        url, "public", ["not_there"], ["a", "b", "c", "not_there"]
    ) == []
    assert _snapshot(pg_server, BASE_TABLES) == before

    # A foreign key from a table that is not a Factpull table is refused.
    _psql(
        pg_server,
        "CREATE TABLE public.remark (a_id INTEGER,"
        " CONSTRAINT fk_remark FOREIGN KEY (a_id) REFERENCES public.a (id));"
        "INSERT INTO public.remark VALUES (1);",
    )
    with_remark = BASE_TABLES + ["remark"]
    before_remark = _snapshot(pg_server, with_remark)
    assert before_remark["remark"] == ["1"]

    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.empty_tables(url, "public", ["a"], ["a", "b", "c"])
    assert "table public.remark refers to public.a (foreign key fk_remark)" in str(excinfo.value)
    assert _snapshot(pg_server, with_remark) == before_remark

    # Without the outside foreign key, the existing tables are emptied.
    _psql(pg_server, "DROP TABLE public.remark;")
    result = record_loader.empty_tables(
        url, "public", ["a"], ["a", "b", "c", "not_there"]
    )
    assert result == ["a", "b"]
    assert _rows(pg_server, "a") == []
    assert _rows(pg_server, "b") == []
    assert _rows(pg_server, "c") == []
    assert _rows(pg_server, "factpull_provenance") == []
    assert _rows(pg_server, "mine") == ["7"]


def test_empty_tables_unreachable_port_raises_load_error():
    port = _free_port()
    url = "postgresql://postgres@127.0.0.1:" + str(port) + "/postgres"
    with pytest.raises(record_loader.LoadError):
        record_loader.empty_tables(url, "public", ["a"], ["a", "b", "c"])