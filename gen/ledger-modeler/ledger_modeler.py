"""Ledger Modeler: turns the fact ledger and detected discrepancies into tables."""

import importlib.util
import os
import sys

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy")

_KINDS = ["unstable", "value_conflict", "superseded", "low_support", "dropped",
          "contradiction", "cross_source"]
_STATUSES = ["open", "accepted", "resolved"]

# Per table, in FIXED order: (key fields, [(name, type, nullable, accepted_values)])
_TABLES = (
    (["run_id"], [
        ("run_id", "string", False, None),
        ("kind", "string", False, None),
        ("source_id", "string", False, None),
        ("content_hash", "string", False, None),
        ("model_name", "string", False, None),
        ("prompt_version", "string", False, None),
        ("pass_no", "bigint", False, None),
        ("output_digest", "string", False, None),
        ("started_at", "timestamp_tz", False, None),
    ]),
    (["observation_id"], [
        ("observation_id", "string", False, None),
        ("run_id", "string", False, None),
        ("claim_key", "string", False, None),
        ("source_id", "string", False, None),
        ("message_id", "string", True, None),
        ("kind", "string", False, None),
        ("entity_type", "string", False, None),
        ("entity_name", "string", False, None),
        ("attribute", "string", True, None),
        ("value", "string", True, None),
        ("relation", "string", True, None),
        ("target_type", "string", True, None),
        ("target_name", "string", True, None),
        ("quote", "string", False, None),
        ("location", "string", False, None),
        ("confidence", "decimal(4,3)", False, None),
    ]),
    (["claim_key"], [
        ("claim_key", "string", False, None),
        ("kind", "string", False, None),
        ("entity_type", "string", False, None),
        ("entity_name", "string", False, None),
        ("subject", "string", True, None),
        ("target_name", "string", True, None),
        ("current_value", "string", True, None),
        ("support", "bigint", False, None),
        ("runs", "bigint", False, None),
        ("first_seen", "timestamp_tz", False, None),
        ("last_seen", "timestamp_tz", False, None),
    ]),
    (["claim_key", "value"], [
        ("claim_key", "string", False, None),
        ("value", "string", False, None),
        ("observations", "bigint", False, None),
        ("first_seen", "timestamp_tz", False, None),
        ("last_seen", "timestamp_tz", False, None),
    ]),
    (["discrepancy_id"], [
        ("discrepancy_id", "string", False, None),
        ("kind", "string", False, _KINDS),
        ("claim_key", "string", False, None),
        ("status", "string", False, _STATUSES),
        ("observed_values", "string", False, None),
        ("source_ids", "string", False, None),
        ("suggested_check", "string", False, None),
        ("opened_at", "timestamp_tz", True, None),
    ]),
    (["discrepancy_id", "observation_id"], [
        ("discrepancy_id", "string", False, None),
        ("observation_id", "string", False, None),
    ]),
    (["event_id"], [
        ("event_id", "string", False, None),
        ("occurred_at", "timestamp_tz", False, None),
        ("discrepancy_id", "string", False, None),
        ("action", "string", False, None),
        ("actor", "string", False, None),
        ("note", "string", True, None),
        ("value", "string", True, None),
        ("fingerprint", "string", True, None),
    ]),
    (["discrepancy_id"], [
        ("discrepancy_id", "string", False, None),
        ("kind", "string", False, None),
        ("entity_type", "string", False, None),
        ("entity_name", "string", False, None),
        ("subject", "string", True, None),
        ("target_name", "string", True, None),
        ("current_value", "string", True, None),
        ("observed_values", "string", False, None),
        ("support", "bigint", False, None),
        ("runs", "bigint", False, None),
        ("suggested_check", "string", False, None),
        ("evidence", "string", False, None),
        ("opened_at", "timestamp_tz", True, None),
    ]),
)

# (from table index, from field, to table index, to field)
_RELATIONSHIPS = (
    (1, "run_id", 0, "run_id"),
    (3, "claim_key", 2, "claim_key"),
    (4, "claim_key", 2, "claim_key"),
    (5, "discrepancy_id", 4, "discrepancy_id"),
    (5, "observation_id", 1, "observation_id"),
    (7, "discrepancy_id", 4, "discrepancy_id"),
)


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _s(value):
    return None if value is None else str(value)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file is not None and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _names(reserved):
    used = set(reserved)
    final = []
    for name in FIXED:
        chosen = name
        n = 2
        while chosen in used:
            chosen = f"{name}_{n}"
            n += 1
        used.add(chosen)
        final.append(chosen)
    return final


def _fact_value(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def model_ledger(ledger, detection, *, reserved=(), repo_root="."):
    fpr = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)

    names = _names(reserved)

    runs = _get(ledger, "runs")
    observations = _get(ledger, "observations")
    events = _get(ledger, "events")
    claims = _get(detection, "claims")
    values = _get(detection, "values")
    discrepancies = _get(detection, "discrepancies")

    source_ids = sorted({_get(r, "source_id") for r in runs})

    entity_types = []
    for name, (key, fields) in zip(names, _TABLES):
        entity_types.append(fpr.EntityType(
            name=name,
            description=None,
            primary_key=list(key),
            fields=[fpr.Field(name=fn, type=ft, nullable=fnull, description=None,
                              accepted_values=None if acc is None else list(acc))
                    for fn, ft, fnull, acc in fields],
            source_ids=list(source_ids),
        ))

    relationships = []
    for fi, ff, ti, tf in _RELATIONSHIPS:
        relationships.append(fpr.Relationship(
            name=f"{names[fi]}_{ff}",
            from_entity=names[fi],
            from_fields=[ff],
            to_entity=names[ti],
            to_fields=[tf],
            nullable=False,
        ))

    model = fpr.LogicalModel(entity_types=entity_types, relationships=relationships)

    # extraction_run
    run_rows = [[
        str(_get(r, "run_id")),
        str(_get(r, "kind")),
        str(_get(r, "source_id")),
        str(_get(r, "content_hash")),
        str(_get(r, "model")),
        str(_get(r, "prompt_version")),
        str(_get(r, "pass_no")),
        str(_get(r, "output_digest")),
        str(_get(r, "started_at")),
    ] for r in runs]

    # observation
    obs_by_id = {}
    obs_rows = []
    for o in observations:
        fact = _get(o, "fact")
        ev = _get(fact, "evidence")
        loc = _get(ev, "location")
        location = f"chars {_get(loc, 'start')}-{_get(loc, 'end')}"
        source_id = str(_get(ev, "source_id"))
        quote = str(_get(ev, "quote"))
        message_id = _s(_get(o, "message_id"))
        obs_by_id[_get(o, "observation_id")] = (source_id, quote, message_id, location)
        obs_rows.append([
            str(_get(o, "observation_id")),
            str(_get(o, "run_id")),
            str(_get(o, "claim_key")),
            source_id,
            message_id,
            str(_get(fact, "kind")),
            str(_get(fact, "entity_type")),
            str(_get(fact, "entity_name")),
            _s(_get(fact, "attribute")),
            _fact_value(_get(fact, "value")),
            _s(_get(fact, "relation")),
            _s(_get(fact, "target_type")),
            _s(_get(fact, "target_name")),
            quote,
            location,
            str(_get(ev, "confidence")),
        ])

    # claim
    claim_by_key = {}
    claim_rows = []
    for c in claims:
        claim_by_key[_get(c, "claim_key")] = c
        claim_rows.append([
            str(_get(c, "claim_key")),
            str(_get(c, "kind")),
            str(_get(c, "entity_type")),
            str(_get(c, "entity_name")),
            _s(_get(c, "subject")),
            _s(_get(c, "target_name")),
            _s(_get(c, "current_value")),
            str(_get(c, "support")),
            str(_get(c, "runs")),
            str(_get(c, "first_seen")),
            str(_get(c, "last_seen")),
        ])

    # claim_value
    value_rows = [[
        str(_get(v, "claim_key")),
        str(_get(v, "value")),
        str(_get(v, "observations")),
        str(_get(v, "first_seen")),
        str(_get(v, "last_seen")),
    ] for v in values]

    # discrepancy, discrepancy_observation, open_discrepancy
    disc_rows = []
    link_rows = []
    open_rows = []
    for d in discrepancies:
        observed = " / ".join(str(x) for x in _get(d, "values"))
        obs_ids = _get(d, "observation_ids")
        disc_rows.append([
            str(_get(d, "discrepancy_id")),
            str(_get(d, "kind")),
            str(_get(d, "claim_key")),
            str(_get(d, "status")),
            observed,
            ", ".join(str(x) for x in _get(d, "source_ids")),
            str(_get(d, "suggested_check")),
            _s(_get(d, "opened_at")),
        ])
        for oid in obs_ids:
            link_rows.append([str(_get(d, "discrepancy_id")), str(oid)])
        if _get(d, "status") == "open":
            claim = claim_by_key[_get(d, "claim_key")]
            lines = []
            for oid in obs_ids:
                source_id, quote, message_id, location = obs_by_id[oid]
                where = f"message {message_id}" if message_id is not None else location
                lines.append(f'{source_id} [{where}]: "{quote}"')
            open_rows.append([
                str(_get(d, "discrepancy_id")),
                str(_get(d, "kind")),
                str(_get(claim, "entity_type")),
                str(_get(claim, "entity_name")),
                _s(_get(claim, "subject")),
                _s(_get(claim, "target_name")),
                _s(_get(claim, "current_value")),
                observed,
                str(_get(claim, "support")),
                str(_get(claim, "runs")),
                str(_get(d, "suggested_check")),
                "\n".join(lines),
                _s(_get(d, "opened_at")),
            ])

    # audit_event
    event_rows = [[
        str(_get(e, "event_id")),
        str(_get(e, "at")),
        str(_get(e, "discrepancy_id")),
        str(_get(e, "action")),
        str(_get(e, "actor")),
        _s(_get(e, "note")),
        _s(_get(e, "value")),
        _s(_get(e, "fingerprint")),
    ] for e in events]

    all_rows = (run_rows, obs_rows, claim_rows, value_rows, disc_rows,
                link_rows, event_rows, open_rows)

    batches = []
    for name, (_key, fields), rows in zip(names, _TABLES, all_rows):
        batches.append(rl.RowBatch(
            entity=name,
            columns=[f[0] for f in fields],
            types=[f[1] for f in fields],
            rows=rows,
            provenance=[],
        ))

    return model, batches
