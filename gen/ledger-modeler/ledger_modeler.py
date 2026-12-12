"""Ledger modeler: turns the fact ledger and the detection result into tables."""

import importlib.util
import os
import sys

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy")

_KINDS = ["unstable", "value_conflict", "superseded", "low_support", "dropped",
          "contradiction", "cross_source"]
_STATUSES = ["open", "accepted", "resolved"]

# (field, type, nullable, accepted_values) per table, keys per table.
_TABLES = [
    ([("run_id", "string", False, None), ("kind", "string", False, None),
      ("source_id", "string", False, None), ("content_hash", "string", False, None),
      ("model_name", "string", False, None), ("prompt_version", "string", False, None),
      ("pass_no", "bigint", False, None), ("output_digest", "string", False, None),
      ("started_at", "timestamp_tz", False, None)],
     ["run_id"]),
    ([("observation_id", "string", False, None), ("run_id", "string", False, None),
      ("claim_key", "string", False, None), ("source_id", "string", False, None),
      ("message_id", "string", True, None), ("kind", "string", False, None),
      ("entity_type", "string", False, None), ("entity_name", "string", False, None),
      ("attribute", "string", True, None), ("value", "string", True, None),
      ("relation", "string", True, None), ("target_type", "string", True, None),
      ("target_name", "string", True, None), ("quote", "string", False, None),
      ("location", "string", False, None), ("confidence", "decimal(4,3)", False, None)],
     ["observation_id"]),
    ([("claim_key", "string", False, None), ("kind", "string", False, None),
      ("entity_type", "string", False, None), ("entity_name", "string", False, None),
      ("subject", "string", True, None), ("target_name", "string", True, None),
      ("current_value", "string", True, None), ("support", "bigint", False, None),
      ("runs", "bigint", False, None), ("first_seen", "timestamp_tz", False, None),
      ("last_seen", "timestamp_tz", False, None)],
     ["claim_key"]),
    ([("claim_key", "string", False, None), ("value", "string", False, None),
      ("observations", "bigint", False, None), ("first_seen", "timestamp_tz", False, None),
      ("last_seen", "timestamp_tz", False, None)],
     ["claim_key", "value"]),
    ([("discrepancy_id", "string", False, None), ("kind", "string", False, _KINDS),
      ("claim_key", "string", False, None), ("status", "string", False, _STATUSES),
      ("observed_values", "string", False, None), ("source_ids", "string", False, None),
      ("suggested_check", "string", False, None), ("opened_at", "timestamp_tz", True, None)],
     ["discrepancy_id"]),
    ([("discrepancy_id", "string", False, None), ("observation_id", "string", False, None)],
     ["discrepancy_id", "observation_id"]),
    ([("event_id", "string", False, None), ("occurred_at", "timestamp_tz", False, None),
      ("discrepancy_id", "string", False, None), ("action", "string", False, None),
      ("actor", "string", False, None), ("note", "string", True, None),
      ("value", "string", True, None), ("fingerprint", "string", True, None)],
     ["event_id"]),
    ([("discrepancy_id", "string", False, None), ("kind", "string", False, None),
      ("entity_type", "string", False, None), ("entity_name", "string", False, None),
      ("subject", "string", True, None), ("target_name", "string", True, None),
      ("current_value", "string", True, None), ("observed_values", "string", False, None),
      ("support", "bigint", False, None), ("runs", "bigint", False, None),
      ("suggested_check", "string", False, None), ("evidence", "string", False, None),
      ("opened_at", "timestamp_tz", True, None)],
     ["discrepancy_id"]),
]

# (from table index, from field, to table index)
_RELATIONSHIPS = [
    (1, "run_id", 0),
    (3, "claim_key", 2),
    (4, "claim_key", 2),
    (5, "discrepancy_id", 4),
    (5, "observation_id", 1),
    (7, "discrepancy_id", 4),
]


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load_dep(slug, repo_root):
    mod_name = slug.replace("-", "_")
    rel = os.path.join("gen", slug)
    directory = os.path.join(repo_root, rel)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), rel)
    path = os.path.realpath(os.path.join(directory, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _opt(v):
    return None if v is None else str(v)


def _value_text(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _names(reserved):
    used = set(reserved)
    names = []
    for name in FIXED:
        final = name
        n = 2
        while final in used:
            final = "%s_%d" % (name, n)
            n += 1
        used.add(final)
        names.append(final)
    return names


def model_ledger(ledger, detection, *, reserved=(), repo_root="."):
    fpr = _load_dep("fp-records", repo_root)
    rl = _load_dep("record-loader", repo_root)

    names = _names(reserved)
    runs = _get(ledger, "runs")
    observations = _get(ledger, "observations")
    events = _get(ledger, "events")
    claims = _get(detection, "claims")
    values = _get(detection, "values")
    discrepancies = _get(detection, "discrepancies")

    source_ids = sorted({_get(r, "source_id") for r in runs})

    entity_types = []
    for i, (fields, key) in enumerate(_TABLES):
        entity_types.append(fpr.EntityType(
            name=names[i],
            description=None,
            primary_key=list(key),
            fields=[fpr.Field(name=f, type=t, nullable=nl, description=None,
                              accepted_values=None if av is None else list(av))
                    for f, t, nl, av in fields],
            source_ids=list(source_ids),
        ))
    relationships = []
    for fi, field, ti in _RELATIONSHIPS:
        relationships.append(fpr.Relationship(
            name="%s_%s" % (names[fi], field),
            from_entity=names[fi],
            from_fields=[field],
            to_entity=names[ti],
            to_fields=list(_TABLES[ti][1]),
            nullable=False,
        ))
    model = fpr.LogicalModel(entity_types=entity_types, relationships=relationships)

    rows = [[] for _ in FIXED]

    for r in runs:
        rows[0].append([
            str(_get(r, "run_id")), str(_get(r, "kind")), str(_get(r, "source_id")),
            str(_get(r, "content_hash")), str(_get(r, "model")),
            str(_get(r, "prompt_version")), str(_get(r, "pass_no")),
            str(_get(r, "output_digest")), str(_get(r, "started_at")),
        ])

    obs_by_id = {}
    for o in observations:
        fact = _get(o, "fact")
        ev = _get(fact, "evidence")
        loc = _get(ev, "location")
        location = "chars %s-%s" % (_get(loc, "start"), _get(loc, "end"))
        row = [
            str(_get(o, "observation_id")), str(_get(o, "run_id")),
            str(_get(o, "claim_key")), str(_get(ev, "source_id")),
            _opt(_get(o, "message_id")), str(_get(fact, "kind")),
            str(_get(fact, "entity_type")), str(_get(fact, "entity_name")),
            _opt(_get(fact, "attribute")), _value_text(_get(fact, "value")),
            _opt(_get(fact, "relation")), _opt(_get(fact, "target_type")),
            _opt(_get(fact, "target_name")), str(_get(ev, "quote")),
            location, str(_get(ev, "confidence")),
        ]
        rows[1].append(row)
        obs_by_id[row[0]] = row

    claim_by_key = {}
    for c in claims:
        claim_by_key[_get(c, "claim_key")] = c
        rows[2].append([
            str(_get(c, "claim_key")), str(_get(c, "kind")),
            str(_get(c, "entity_type")), str(_get(c, "entity_name")),
            _opt(_get(c, "subject")), _opt(_get(c, "target_name")),
            _opt(_get(c, "current_value")), str(_get(c, "support")),
            str(_get(c, "runs")), str(_get(c, "first_seen")), str(_get(c, "last_seen")),
        ])

    for v in values:
        rows[3].append([
            str(_get(v, "claim_key")), str(_get(v, "value")),
            str(_get(v, "observations")), str(_get(v, "first_seen")),
            str(_get(v, "last_seen")),
        ])

    for d in discrepancies:
        did = str(_get(d, "discrepancy_id"))
        observed = " / ".join(str(x) for x in _get(d, "values"))
        obs_ids = [str(x) for x in _get(d, "observation_ids")]
        rows[4].append([
            did, str(_get(d, "kind")), str(_get(d, "claim_key")), str(_get(d, "status")),
            observed, ", ".join(str(x) for x in _get(d, "source_ids")),
            str(_get(d, "suggested_check")), _opt(_get(d, "opened_at")),
        ])
        for oid in obs_ids:
            rows[5].append([did, oid])
        if _get(d, "status") == "open":
            c = claim_by_key[_get(d, "claim_key")]
            lines = []
            for oid in obs_ids:
                orow = obs_by_id[oid]
                where = ("message %s" % orow[4]) if orow[4] is not None else orow[14]
                lines.append('%s [%s]: "%s"' % (orow[3], where, orow[13]))
            rows[7].append([
                did, str(_get(d, "kind")),
                str(_get(c, "entity_type")), str(_get(c, "entity_name")),
                _opt(_get(c, "subject")), _opt(_get(c, "target_name")),
                _opt(_get(c, "current_value")), observed,
                str(_get(c, "support")), str(_get(c, "runs")),
                str(_get(d, "suggested_check")), "\n".join(lines),
                _opt(_get(d, "opened_at")),
            ])

    for e in events:
        rows[6].append([
            str(_get(e, "event_id")), str(_get(e, "at")),
            str(_get(e, "discrepancy_id")), str(_get(e, "action")),
            str(_get(e, "actor")), _opt(_get(e, "note")),
            _opt(_get(e, "value")), _opt(_get(e, "fingerprint")),
        ])

    batches = []
    for i, (fields, _key) in enumerate(_TABLES):
        batches.append(rl.RowBatch(
            entity=names[i],
            columns=[f[0] for f in fields],
            types=[f[1] for f in fields],
            rows=rows[i],
            provenance=[],
        ))
    return model, batches
