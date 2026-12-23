"""Prototype: append-only bitemporal history beside Factpull's current DuckDB file.

record(current_db, history_db, model_yml, build) appends one build's changes.
Current tables are only read. History lives in its own file.
"""
import hashlib
import json
import sys
import time

import duckdb
import yaml

# Tables whose keys are rebuilt each build: their durable source key is
# a natural key instead of the declared one.
NATURAL = {
    "entity": "entity_type || '|' || lower(name)",
}
# Tables keyed by entity_key: map to the entity's natural key.
VIA_ENTITY = {"decision", "risk", "open_question", "person", "action_item", "answer"}
# Ledger and extraction tables whose rows are re-made by every extraction:
# with damping, fact meaning is tracked through claim/claim_value only.
DAMPED = {"fact", "observation", "extraction_run", "entity_link", "discrepancy_observation"}
SKIP = {"factpull_provenance", "dmt_audit", "dmt_deploy_lock",
        # derived from other tables, or already an append-only log
        "open_discrepancy", "audit_event"}
# Counters a rebuild moves without the meaning changing: kept out of the
# hash and the history when damping.
VOLATILE = {"claim": {"support", "runs", "first_seen", "last_seen"},
            "claim_value": {"observations", "first_seen", "last_seen"}}
SURROGATE_DESC = "Row number in the source, from 1."


def q(name):
    return '"' + name.replace('"', '""') + '"'


def model_entities(model_yml):
    with open(model_yml) as f:
        doc = yaml.safe_load(f)
    out = {}
    for e in doc.get("entities", []):
        cols = [c["name"] for c in e.get("columns", [])]
        surrogate = [c["name"] for c in e.get("columns", []) if c.get("description") == SURROGATE_DESC]
        fks = []
        for fk in e.get("foreign_keys", []) or []:
            fks.append(fk)
        out[e["name"]] = {"columns": cols, "pk": e.get("primary_key") or [], "surrogate": surrogate, "fks": fks}
    return out


def key_expr(name, ent, cur_cols):
    """SQL for the source key of each current row, and whether it is a content hash."""
    if name in NATURAL:
        return NATURAL[name], False
    if name in VIA_ENTITY:
        return None, False  # handled with a join
    pk = [c for c in ent["pk"] if c not in ent["surrogate"]] if ent else []
    if pk and not (ent and set(ent["pk"]) & set(ent["surrogate"])):
        return "concat_ws('|', " + ", ".join(f"coalesce(CAST({q(c)} AS VARCHAR), '\\N')" for c in pk) + ")", False
    # content hash of the non-surrogate columns, plus an ordinal for duplicates
    cols = [c for c in cur_cols if not ent or c not in ent["surrogate"]]
    h = "md5(concat_ws('|', " + ", ".join(f"coalesce(CAST({q(c)} AS VARCHAR), '\\N')" for c in cols) + "))"
    return h, True


def setup(h):
    h.execute("CREATE SEQUENCE IF NOT EXISTS durable_seq START 1")
    h.execute("""CREATE TABLE IF NOT EXISTS key_map (entity VARCHAR, source_key VARCHAR, durable_id BIGINT,
                 first_build BIGINT, PRIMARY KEY (entity, source_key))""")
    h.execute("""CREATE TABLE IF NOT EXISTS build_log (build_id BIGINT PRIMARY KEY, built_at TIMESTAMP,
                 factpull VARCHAR, cause VARCHAR, inserted BIGINT, closed BIGINT, seconds DOUBLE)""")
    h.execute("""CREATE TABLE IF NOT EXISTS schema_log (build_id BIGINT, entity VARCHAR, column_name VARCHAR,
                 change VARCHAR, old_type VARCHAR, new_type VARCHAR)""")
    h.execute("CREATE TABLE IF NOT EXISTS open_hash (entity VARCHAR, durable_id BIGINT, row_hash VARCHAR)")
    h.execute("CREATE TABLE IF NOT EXISTS table_print (entity VARCHAR PRIMARY KEY, print VARCHAR)")


WIDER = {("INTEGER", "BIGINT"): "BIGINT", ("BIGINT", "INTEGER"): "BIGINT", ("INTEGER", "DOUBLE"): "DOUBLE",
         ("DATE", "TIMESTAMP"): "TIMESTAMP"}


def widen(h, build_id, name, cur_types):
    """Create or widen h.<name>; return its column list (current columns first)."""
    exists = h.execute("SELECT count(*) FROM duckdb_tables() WHERE database_name = current_database() AND table_name = ?",
                       [name]).fetchone()[0]
    sys_cols = ("durable_id BIGINT, recorded_from TIMESTAMP, valid_from DATE, valid_to DATE, cause VARCHAR, "
                "deleted BOOLEAN, row_hash VARCHAR, build_id BIGINT")
    if not exists:
        cols = ", ".join(f"{q(c)} {t}" for c, t in cur_types)
        h.execute(f"CREATE TABLE {q(name)} ({sys_cols}{', ' if cols else ''}{cols})")
        for c, t in cur_types:
            h.execute("INSERT INTO schema_log VALUES (?, ?, ?, 'added', NULL, ?)", [build_id, name, c, t])
        return
    have = dict(h.execute("SELECT column_name, data_type FROM duckdb_columns() WHERE database_name = current_database() "
                          "AND table_name = ?", [name]).fetchall())
    for c, t in cur_types:
        if c not in have:
            h.execute(f"ALTER TABLE {q(name)} ADD COLUMN {q(c)} {t}")
            h.execute("INSERT INTO schema_log VALUES (?, ?, ?, 'added', NULL, ?)", [build_id, name, c, t])
        elif have[c] != t:
            new = WIDER.get((have[c], t), "VARCHAR")
            if new != have[c]:
                h.execute(f"ALTER TABLE {q(name)} ALTER {q(c)} TYPE {new}")
                h.execute("INSERT INTO schema_log VALUES (?, ?, ?, 'widened', ?, ?)", [build_id, name, c, have[c], new])


def helpers(h, name, key_cols):
    """<name>_as_of(ts) and <name>_changes(t0, t1) table macros, and the period view."""
    h.execute(f"""CREATE OR REPLACE VIEW {q(name + '_periods')} AS
        SELECT *, lead(recorded_from) OVER (PARTITION BY durable_id ORDER BY recorded_from) AS recorded_to
        FROM {q(name)}""")
    h.execute(f"""CREATE OR REPLACE MACRO {q(name + '_as_of')}(ts) AS TABLE
        SELECT * EXCLUDE (deleted, row_hash) FROM {q(name + '_periods')}
        WHERE recorded_from <= ts AND (recorded_to IS NULL OR recorded_to > ts) AND NOT deleted""")
    h.execute(f"""CREATE OR REPLACE MACRO {q(name + '_changes')}(t0, t1) AS TABLE
        SELECT * EXCLUDE (row_hash) FROM {q(name)} WHERE recorded_from > t0 AND recorded_from <= t1""")


def record(current_db, history_db, model_yml, build_id, built_at, factpull="dev", causes=None, damp=True):
    """Append one build. causes maps table name to cause; default 'source'."""
    causes = causes or {}
    t0 = time.perf_counter()
    h = duckdb.connect(history_db)
    h.execute(f"ATTACH '{current_db}' AS cur (READ_ONLY)")
    setup(h)
    ents = model_entities(model_yml)
    tables = [r[0] for r in h.execute("SELECT table_name FROM duckdb_tables() WHERE database_name = 'cur' "
                                      "AND schema_name = 'main' ORDER BY 1").fetchall()]
    inserted = closed = 0
    per = {}
    tables = [n for n in tables if not (n in SKIP or (damp and n in DAMPED))]
    # fast path: one query fingerprints every table; unchanged tables are skipped
    prints = {}
    if tables:
        union = " UNION ALL ".join(
            f"SELECT '{n}' AS n, count(*) || ':' || coalesce(CAST(bit_xor(hash(t)) AS VARCHAR), '') AS p "
            f"FROM cur.main.{q(n)} t" for n in tables)
        prints = dict(h.execute(union).fetchall())
    old = dict(h.execute("SELECT entity, print FROM table_print").fetchall())
    h.execute("BEGIN")
    for name in tables:
        if old.get(name) == prints.get(name):
            continue
        ts = time.perf_counter()
        ent = ents.get(name)
        cur_types = h.execute("SELECT column_name, data_type FROM duckdb_columns() WHERE database_name = 'cur' "
                              "AND table_name = ? ORDER BY column_index", [name]).fetchall()
        cur_cols = [c for c, _ in cur_types]
        src = f"cur.main.{q(name)}"
        if name in VIA_ENTITY:
            sk = "e.entity_type || '|' || lower(e.name)"
            base = f"SELECT t.*, {sk} AS __sk FROM {src} t JOIN cur.main.entity e USING (entity_key)"
            is_hash = False
        else:
            expr, is_hash = key_expr(name, ent, cur_cols)
            base = f"SELECT *, {expr} AS __sk FROM {src}"
        if is_hash:
            base = (f"SELECT * EXCLUDE (__sk), __sk || '#' || row_number() OVER (PARTITION BY __sk ORDER BY __sk) AS __sk "
                    f"FROM ({base})")
        # unstable keys (per-build row numbers, entity_key) are left out of the hash and of the stored values
        drop = set(ent["surrogate"]) if ent else set()
        if name in NATURAL or name in VIA_ENTITY:
            drop |= {"entity_key"}
        if damp:
            drop |= VOLATILE.get(name, set())
        keep = [(c, t) for c, t in cur_types if c not in drop]
        hcols = ", ".join(f"coalesce(CAST({q(c)} AS VARCHAR), '\\N')" for c, _ in keep)
        widen(h, build_id, name, keep)
        h.execute(f"CREATE OR REPLACE TEMP TABLE c AS SELECT __sk, md5(concat_ws('|', {hcols})) AS __h, "
                  f"{', '.join(q(c) for c, _ in keep)} FROM ({base})")
        # new source keys get new durable ids, never reused
        h.execute(f"""INSERT INTO key_map SELECT ?, c.__sk, nextval('durable_seq'), ? FROM c
                      WHERE NOT EXISTS (SELECT 1 FROM key_map k WHERE k.entity = ? AND k.source_key = c.__sk)""",
                  [name, build_id, name])
        h.execute("""CREATE OR REPLACE TEMP TABLE d AS SELECT k.durable_id, c.* FROM c JOIN key_map k
                     ON k.entity = ? AND k.source_key = c.__sk""", [name])
        h.execute("CREATE OR REPLACE TEMP TABLE o AS SELECT durable_id, row_hash FROM open_hash WHERE entity = ?", [name])
        cause = causes.get(name, "source")
        cols = ", ".join(q(c) for c, _ in keep)
        n_ins = h.execute(f"""INSERT INTO {q(name)} (durable_id, recorded_from, cause, deleted, row_hash, build_id, {cols})
            SELECT d.durable_id, ?, ?, false, d.__h, ?, {', '.join('d.' + q(c) for c, _ in keep)}
            FROM d LEFT JOIN o USING (durable_id) WHERE o.row_hash IS DISTINCT FROM d.__h""",
                          [built_at, cause, build_id]).fetchone()[0]
        n_del = h.execute(f"""INSERT INTO {q(name)} (durable_id, recorded_from, cause, deleted, row_hash, build_id)
            SELECT o.durable_id, ?, ?, true, NULL, ? FROM o ANTI JOIN d USING (durable_id)""",
                          [built_at, cause, build_id]).fetchone()[0]
        if n_ins or n_del:
            h.execute("DELETE FROM open_hash WHERE entity = ?", [name])
            h.execute("INSERT INTO open_hash SELECT ?, durable_id, __h FROM d", [name])
        if name not in old:
            helpers(h, name, None)
        h.execute("INSERT OR REPLACE INTO table_print VALUES (?, ?)", [name, prints[name]])
        inserted += n_ins
        closed += n_del
        per[name] = (n_ins, n_del, round(time.perf_counter() - ts, 3))
    secs = time.perf_counter() - t0
    h.execute("INSERT INTO build_log VALUES (?, ?, ?, ?, ?, ?, ?)",
              [build_id, built_at, factpull, json.dumps(sorted(set(causes.values())) or ["source"]), inserted, closed, secs])
    h.execute("COMMIT")
    h.execute("DETACH cur")
    h.close()
    return {"inserted": inserted, "closed": closed, "seconds": round(time.perf_counter() - t0, 3), "per": per}


def checks(history_db):
    """Integrity checks (would be dmt tests): one current version per id, no overlapping periods."""
    h = duckdb.connect(history_db, read_only=True)
    out = {}
    names = [r[0] for r in h.execute("SELECT DISTINCT entity FROM key_map").fetchall()]
    t0 = time.perf_counter()
    for n in names:
        multi = h.execute(f"""SELECT count(*) FROM (SELECT durable_id FROM {q(n + '_periods')}
                              WHERE recorded_to IS NULL GROUP BY 1 HAVING count(*) > 1)""").fetchone()[0]
        overlap = h.execute(f"""SELECT count(*) FROM (SELECT durable_id, recorded_from FROM {q(n)}
                                GROUP BY 1, 2 HAVING count(*) > 1)""").fetchone()[0]
        if multi or overlap:
            out[n] = (multi, overlap)
    h.close()
    return out, round(time.perf_counter() - t0, 3)


if __name__ == "__main__":
    a = sys.argv
    print(json.dumps(record(a[1], a[2], a[3], int(a[4]), a[5]), indent=1))
