# hotdocs-criterion: sha256:27c348b9d09a0ae5611e6e69e1f951662581804119ce1f2d04754dde8b5b4aff
import glob
import os
import shutil
import socket
import subprocess
import tempfile

import pytest

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def find_tool(name):
    found = shutil.which(name)
    if found:
        return found
    matches = sorted(glob.glob("/usr/lib/postgresql/*/bin/" + name))
    if matches:
        return matches[-1]
    pytest.fail(name + " was not found on PATH or under /usr/lib/postgresql/*/bin/")


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


@pytest.fixture
def pg_server():
    initdb = find_tool("initdb")
    pg_ctl = find_tool("pg_ctl")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    directory = tempfile.mkdtemp(dir="/tmp")
    started = False
    log_path = None
    try:
        result = subprocess.run(
            [initdb, "-D", directory, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        assert result.returncode == 0, result.stdout.decode("utf-8", "replace")
        port = free_port()
        log_fd, log_path = tempfile.mkstemp(dir="/tmp", suffix=".log")
        with os.fdopen(log_fd, "wb") as log_file:
            result = subprocess.run(
                [
                    pg_ctl,
                    "-D",
                    directory,
                    "-w",
                    "-o",
                    "-h 127.0.0.1 -p " + str(port) + " -k " + directory + " -F",
                    "start",
                ],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log_file,
                stderr=subprocess.STDOUT,
            )
        started = True
        if result.returncode != 0:
            with open(log_path, "rb") as f:
                pytest.fail("pg_ctl start failed: " + f.read().decode("utf-8", "replace"))
        url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
        yield url
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", directory, "-m", "immediate", "-w", "stop"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        shutil.rmtree(directory, ignore_errors=True)
        if log_path is not None:
            try:
                os.remove(log_path)
            except OSError:
                pass


def make_batches(zones_first_row=None):
    if zones_first_row is None:
        zones_first_row = ["1", "2", "2"]
    accounts = record_loader.RowBatch(
        entity="accounts",
        columns=["account_id", "zone_id"],
        types=["integer", "integer"],
        rows=[["1", "2"], ["2", "1"]],
        provenance=[
            record_loader.ProvenanceRow(
                entity="accounts",
                entity_key="1",
                field="zone_id",
                source_id="sources/accounts.csv",
                location="row 1, column zone_id",
                quote="2",
                confidence=1.0,
            )
        ],
    )
    zones = record_loader.RowBatch(
        entity="zones",
        columns=["zone_id", "parent_id", "main_account"],
        types=["integer", "integer", "integer"],
        rows=[list(zones_first_row), ["2", None, "1"]],
        provenance=[
            record_loader.ProvenanceRow(
                entity="zones",
                entity_key="1",
                field="parent_id",
                source_id="sources/zones.csv",
                location="row 1, column parent_id",
                quote="2",
                confidence=1.0,
            )
        ],
    )
    return [accounts, zones]


def rows(conn, sql):
    with conn.cursor() as cur:
        cur.execute(sql)
        return [tuple(r) for r in cur.fetchall()]


def snapshot(conn):
    return {
        "accounts": rows(conn, "SELECT account_id, zone_id FROM public.accounts ORDER BY account_id"),
        "zones": rows(
            conn, "SELECT zone_id, parent_id, main_account FROM public.zones ORDER BY zone_id"
        ),
        "factpull_provenance": rows(
            conn,
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM public.factpull_provenance ORDER BY 1, 2, 3, 4, 5, 6, 7",
        ),
    }


def test_ac_load_011(pg_server):
    import psycopg

    url = pg_server
    conn = psycopg.connect(url, autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE TABLE public.accounts (account_id INTEGER PRIMARY KEY, zone_id INTEGER)")
            cur.execute(
                "CREATE TABLE public.zones (zone_id INTEGER PRIMARY KEY, parent_id INTEGER, "
                "main_account INTEGER, "
                "CONSTRAINT fk_parent FOREIGN KEY (parent_id) REFERENCES public.zones (zone_id), "
                "CONSTRAINT fk_main FOREIGN KEY (main_account) REFERENCES public.accounts (account_id))"
            )
            cur.execute(
                "ALTER TABLE public.accounts ADD CONSTRAINT fk_zone "
                "FOREIGN KEY (zone_id) REFERENCES public.zones (zone_id)"
            )
            cur.execute("CREATE TABLE public.mine (x INTEGER)")
            cur.execute("INSERT INTO public.mine (x) VALUES (7)")

        expected_counts = {"accounts": 2, "zones": 2, "factpull_provenance": 2}

        for _ in range(2):
            result = record_loader.load("postgres", "", url, "public", make_batches())
            assert dict(result) == expected_counts
            assert rows(conn, "SELECT account_id, zone_id FROM public.accounts ORDER BY account_id") == [
                (1, 2),
                (2, 1),
            ]
            assert rows(
                conn, "SELECT zone_id, parent_id, main_account FROM public.zones ORDER BY zone_id"
            ) == [(1, 2, 2), (2, None, 1)]
            assert rows(conn, "SELECT count(*) FROM public.factpull_provenance") == [(2,)]
            assert rows(conn, "SELECT x FROM public.mine") == [(7,)]
            fks = rows(conn, "SELECT conname, condeferrable FROM pg_constraint WHERE contype = 'f'")
            assert len(fks) >= 3
            for name, deferrable in fks:
                assert deferrable is False, name

        before = snapshot(conn)

        with pytest.raises(record_loader.LoadError):
            record_loader.load(
                "postgres", "", url, "public", make_batches(zones_first_row=["1", "9", "2"])
            )
        assert snapshot(conn) == before

        with conn.cursor() as cur:
            cur.execute("CREATE SCHEMA notes")
            cur.execute(
                "CREATE TABLE notes.remark (zone_id INTEGER, "
                "CONSTRAINT fk_remark FOREIGN KEY (zone_id) REFERENCES public.zones (zone_id))"
            )
            cur.execute("INSERT INTO notes.remark (zone_id) VALUES (1)")

        with pytest.raises(record_loader.LoadError) as excinfo:
            record_loader.load("postgres", "", url, "public", make_batches())
        expected = (
            "table notes.remark refers to public.zones (foreign key fk_remark), and a build "
            "replaces every row of that table; drop the foreign key and build again."
        )
        message = str(excinfo.value)
        assert "\n" not in message
        assert message == expected
        assert rows(conn, "SELECT zone_id FROM notes.remark") == [(1,)]
        after = snapshot(conn)
        assert after["accounts"] == before["accounts"]
        assert after["zones"] == before["zones"]
    finally:
        conn.close()