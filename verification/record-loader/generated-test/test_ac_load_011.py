# hotdocs-criterion: sha256:b30f9fdaeab7495139ef2f312bb67fba4acb3e302c09304743c06f62ea775252
import glob
import os
import shutil
import socket
import subprocess
import tempfile

import psycopg
import pytest

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _find_binary(name):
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
def pg_url():
    initdb = _find_binary("initdb")
    pg_ctl = _find_binary("pg_ctl")
    if initdb is None or pg_ctl is None:
        pytest.fail("initdb and pg_ctl were not found on PATH or under /usr/lib/postgresql/*/bin/")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    base = tempfile.mkdtemp(dir="/tmp")
    data_dir = os.path.join(base, "data")
    log_file = os.path.join(base, "server.log")
    started = False
    try:
        subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        port = _free_port()
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        result = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log_file, "-o", options, "start"],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        if result.returncode != 0:
            log_text = ""
            if os.path.exists(log_file):
                with open(log_file, encoding="utf-8", errors="replace") as f:
                    log_text = f.read()
            pytest.fail("pg_ctl start failed: " + result.stdout.decode("utf-8", "replace") + log_text)
        started = True
        yield "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
        shutil.rmtree(base, ignore_errors=True)


def _execute(url, *statements):
    with psycopg.connect(url, autocommit=True) as conn:
        for statement in statements:
            conn.execute(statement)


def _rows(url, query):
    with psycopg.connect(url, autocommit=True) as conn:
        return sorted(conn.execute(query).fetchall(), key=repr)


def _prov(entity, key, column, quote):
    return record_loader.ProvenanceRow(
        entity=entity,
        entity_key=key,
        field=column,
        source_id="sources/" + entity + ".csv",
        location="row " + key + ", column " + column,
        quote=quote,
        confidence=1.0,
    )


def _batches(zone_first_row):
    return [
        record_loader.RowBatch(
            entity="accounts",
            columns=["account_id", "zone_id"],
            types=["integer", "integer"],
            rows=[["1", "2"], ["2", "1"]],
            provenance=[_prov("accounts", "1", "zone_id", "2")],
        ),
        record_loader.RowBatch(
            entity="zones",
            columns=["zone_id", "parent_id", "main_account"],
            types=["integer", "integer", "integer"],
            rows=[list(zone_first_row), ["2", None, "1"]],
            provenance=[_prov("zones", "1", "parent_id", zone_first_row[1] or "")],
        ),
    ]


ACCOUNTS = sorted([(1, 2), (2, 1)], key=repr)
ZONES = sorted([(1, 2, 2), (2, None, 1)], key=repr)


def _assert_state(url):
    assert _rows(url, 'SELECT account_id, zone_id FROM public.accounts') == ACCOUNTS
    assert _rows(url, 'SELECT zone_id, parent_id, main_account FROM public.zones') == ZONES
    assert _rows(url, 'SELECT count(*) FROM public.factpull_provenance') == [(2,)]
    assert _rows(url, 'SELECT x FROM public.mine') == [(7,)]


def test_ac_load_011_postgres_mutual_foreign_keys_and_outside_references(pg_url):
    url = pg_url
    _execute(
        url,
        "CREATE TABLE public.zones (zone_id INTEGER PRIMARY KEY, parent_id INTEGER, "
        "main_account INTEGER, "
        "CONSTRAINT fk_parent FOREIGN KEY (parent_id) REFERENCES public.zones (zone_id))",
        "CREATE TABLE public.accounts (account_id INTEGER PRIMARY KEY, zone_id INTEGER, "
        "CONSTRAINT fk_zone FOREIGN KEY (zone_id) REFERENCES public.zones (zone_id))",
        "ALTER TABLE public.zones ADD CONSTRAINT fk_main FOREIGN KEY (main_account) "
        "REFERENCES public.accounts (account_id)",
        "CREATE TABLE public.mine (x INTEGER)",
        "INSERT INTO public.mine (x) VALUES (7)",
    )

    expected = {"accounts": 2, "zones": 2, "factpull_provenance": 2}

    for _ in range(2):
        result = record_loader.load("postgres", "", url, "public", _batches(["1", "2", "2"]))
        assert dict(result) == expected
        _assert_state(url)
        deferrable = _rows(url, "SELECT conname, condeferrable FROM pg_constraint WHERE contype = 'f'")
        assert len(deferrable) >= 3
        for name, flag in deferrable:
            assert flag is False, name

    provenance_before = _rows(url, "SELECT * FROM public.factpull_provenance")

    # Second When: a zone refers to a zone that does not exist.
    with pytest.raises(record_loader.LoadError):
        record_loader.load("postgres", "", url, "public", _batches(["1", "9", "2"]))
    _assert_state(url)
    assert _rows(url, "SELECT * FROM public.factpull_provenance") == provenance_before

    # Third When: a table outside the build refers to one of its tables.
    _execute(
        url,
        "CREATE SCHEMA notes",
        "CREATE TABLE notes.remark (zone_id INTEGER, "
        "CONSTRAINT fk_remark FOREIGN KEY (zone_id) REFERENCES public.zones (zone_id))",
        "INSERT INTO notes.remark (zone_id) VALUES (1)",
    )
    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.load("postgres", "", url, "public", _batches(["1", "2", "2"]))
    message = str(excinfo.value)
    assert message == (
        "table notes.remark refers to public.zones (foreign key fk_remark), and a build "
        "replaces every row of that table; drop the foreign key and build again."
    )
    assert "\n" not in message
    assert _rows(url, "SELECT zone_id FROM notes.remark") == [(1,)]
    _assert_state(url)
    assert _rows(url, "SELECT * FROM public.factpull_provenance") == provenance_before