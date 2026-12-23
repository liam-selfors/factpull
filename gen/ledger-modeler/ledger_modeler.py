"""Ledger modeler: turns the fact ledger and detection results into tables."""

import importlib.util
import os
import sys

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy", "claim_join")


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _normalize(text):
    return " ".join(text.casefold().split())


def _value_text(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


_TABLES = {
    "extraction_run": [
        ("run_id", "string", False), ("kind", "string", False),
        ("source_id", "string", False), ("content_hash", "string", False),
        ("model_name", "string", False), ("prompt_version", "string", False),
        ("pass_no", "bigint", False), ("output_digest", "string", False),
        ("started_at", "timestamp_tz", False),
    ],
    "observation": [
        ("observation_id", "string", False), ("run_id", "string", False),
        ("claim_key", "string", False), ("source_id", "string", False),
        ("message_id", "string", True), ("kind", "string", False),
        ("entity_type", "string", False), ("entity_name", "string", False),
        ("attribute", "string", True), ("value", "string", True),
        ("relation", "string", True), ("target_type", "string", True),
        ("target_name", "string", True), ("quote", "string", False),
        ("location", "string", False), ("confidence", "decimal(4,3)", False),
        ("claim_id", "string", True),
    ],
    "claim": [
        ("claim_key", "string", False), ("kind", "string", False),
        ("entity_type", "string", False), ("entity_name", "string", False),
        ("subject", "string", True), ("target_name", "string", True),
        ("current_value", "string", True), ("support", "bigint", False),
        ("runs", "bigint", False), ("first_seen", "timestamp_tz", False),
        ("last_seen", "timestamp_tz", False), ("claim_id", "string", True),
    ],
    "claim_value": [
        ("claim_key", "string", False), ("value", "string", False),
        ("observations", "bigint", False), ("first_seen", "timestamp_tz", False),
        ("last_seen", "timestamp_tz", False),
    ],
    "discrepancy": [
        ("discrepancy_id", "string", False), ("kind", "string", False),
        ("claim_key", "string", False), ("status", "string", False),
        ("observed_values", "string", False), ("source_ids", "string", False),
        ("suggested_check", "string", False), ("opened_at", "timestamp_tz", True),
    ],
    "discrepancy_observation": [
        ("discrepancy_id", "string", False), ("observation_id", "string", False),
    ],
    "audit_event": [
        ("event_id", "string", False), ("occurred_at", "timestamp_tz", False),
        ("discrepancy_id", "string", False), ("action", "string", False),
        ("actor", "string", False), ("note", "string", True),
        ("value", "string", True), ("fingerprint", "string", True),
    ],
    "open_discrepancy": [
        ("discrepancy_id", "string", False), ("kind", "string", False),
        ("entity_type", "string", False), ("entity_name", "string", False),
        ("subject", "string", True), ("target_name", "string", True),
        ("current_value", "string", True), ("observed_values", "string", False),
        ("support", "bigint", False), ("runs", "bigint", False),
        ("suggested_check", "string", False), ("evidence", "string", False),
        ("opened_at", "timestamp_tz", True),
    ],
    "claim_join": [
        ("observation_id", "string", False), ("matched_observation_id", "string", False),
        ("claim_id", "string", False), ("claim_key", "string", False),
        ("wording", "string", False), ("matched_wording", "string", False),
        ("quote", "string", False), ("matched_quote", "string", False),
    ],
}

_KEYS = {
    "extraction_run": ["run_id"],
    "observation": ["observation_id"],
    "claim": ["claim_key"],
    "claim_value": ["claim_key", "value"],
    "discrepancy": ["discrepancy_id"],
    "discrepancy_observation": ["discrepancy_id", "observation_id"],
    "audit_event": ["event_id"],
    "open_discrepancy": ["discrepancy_id"],
    "claim_join": ["observation_id"],
}

_ACCEPTED = {
    ("discrepancy", "kind"): ["unstable", "value_conflict", "superseded",
                              "low_support", "dropped", "contradiction", "cross_source"],
    ("discrepancy", "status"): ["open", "accepted", "resolved"],
}

_RELATIONSHIPS = [
    ("observation", "run_id", "extraction_run"),
    ("claim_value", "claim_key", "claim"),
    ("discrepancy", "claim_key", "claim"),
    ("discrepancy_observation", "discrepancy_id", "discrepancy"),
    ("discrepancy_observation", "observation_id", "observation"),
    ("open_discrepancy", "discrepancy_id", "discrepancy"),
    ("claim_join", "observation_id", "observation"),
    ("claim_join", "matched_observation_id", "observation"),
]


def _names(reserved):
    taken = set(reserved)
    names = {}
    for name in FIXED:
        final = name
        n = 2
        while final in taken:
            final = "%s_%d" % (name, n)
            n += 1
        taken.add(final)
        names[name] = final
    return names


def model_ledger(ledger, detection, *, reserved=(), joins=(), repo_root="."):
    fp_records = _load("fp-records", repo_root)
    record_loader = _load("record-loader", repo_root)

    runs = _get(ledger, "runs")
    observations = _get(ledger, "observations")
    events = _get(ledger, "events")
    claims = _get(detection, "claims")
    values = _get(detection, "values")
    discrepancies = _get(detection, "discrepancies")

    names = _names(reserved)
    source_ids = sorted({_get(r, "source_id") for r in runs})

    entity_types = []
    for table in FIXED:
        fields = [
            fp_records.Field(name=f, type=t, nullable=n,
                             accepted_values=_ACCEPTED.get((table, f)))
            for f, t, n in _TABLES[table]
        ]
        entity_types.append(fp_records.EntityType(
            name=names[table], description=None, primary_key=list(_KEYS[table]),
            fields=fields, source_ids=list(source_ids)))

    relationships = [
        fp_records.Relationship(
            name="%s_%s" % (names[src], field), from_entity=names[src],
            from_fields=[field], to_entity=names[dst], to_fields=list(_KEYS[dst]),
            nullable=False)
        for src, field, dst in _RELATIONSHIPS
    ]
    model = fp_records.LogicalModel(entity_types=entity_types, relationships=relationships)

    run_started = {_get(r, "run_id"): _get(r, "started_at") for r in runs}
    obs_by_id = {}
    obs_rows = {}

    rows = {table: [] for table in FIXED}

    for r in runs:
        rows["extraction_run"].append([
            _get(r, "run_id"), _get(r, "kind"), _get(r, "source_id"),
            _get(r, "content_hash"), _get(r, "model"), _get(r, "prompt_version"),
            str(_get(r, "pass_no")), _get(r, "output_digest"), _get(r, "started_at"),
        ])

    for o in observations:
        fact = _get(o, "fact")
        ev = _get(fact, "evidence")
        loc = _get(ev, "location")
        location = "chars %s-%s" % (_get(loc, "start"), _get(loc, "end"))
        row = [
            _get(o, "observation_id"), _get(o, "run_id"), _get(o, "claim_key"),
            _get(ev, "source_id"), o.get("message_id"), _get(fact, "kind"),
            _get(fact, "entity_type"), _get(fact, "entity_name"),
            _get(fact, "attribute"), _value_text(_get(fact, "value")),
            _get(fact, "relation"), _get(fact, "target_type"),
            _get(fact, "target_name"), _get(ev, "quote"), location,
            str(_get(ev, "confidence")), o.get("claim_id"),
        ]
        rows["observation"].append(row)
        obs_by_id[_get(o, "observation_id")] = o
        obs_rows[_get(o, "observation_id")] = row

    claim_by_key = {}
    for c in claims:
        key = _get(c, "claim_key")
        claim_by_key[key] = c
        claim_obs = [o for o in observations if _get(o, "claim_key") == key]
        claim_id = claim_obs[0].get("claim_id") if claim_obs else None
        rows["claim"].append([
            key, _get(c, "kind"), _get(c, "entity_type"), _get(c, "entity_name"),
            _get(c, "subject"), _get(c, "target_name"), _get(c, "current_value"),
            str(_get(c, "support")), str(_get(c, "runs")),
            _get(c, "first_seen"), _get(c, "last_seen"), claim_id,
        ])
        if _get(c, "kind") == "attribute":
            for v in values:
                if _get(v, "claim_key") == key:
                    rows["claim_value"].append([
                        key, _get(v, "value"), str(_get(v, "observations")),
                        _get(v, "first_seen"), _get(v, "last_seen"),
                    ])
        else:
            groups = {}
            for o in claim_obs:
                name = _get(_get(o, "fact"), "entity_name")
                groups.setdefault(_normalize(name), []).append(o)
            for group in groups.values():
                times = [run_started[_get(o, "run_id")] for o in group]
                rows["claim_value"].append([
                    key, _get(_get(group[0], "fact"), "entity_name"),
                    str(len(group)), min(times), max(times),
                ])

    for d in discrepancies:
        observed = " / ".join(_get(d, "values"))
        did = _get(d, "discrepancy_id")
        oids = _get(d, "observation_ids")
        rows["discrepancy"].append([
            did, _get(d, "kind"), _get(d, "claim_key"), _get(d, "status"),
            observed, ", ".join(_get(d, "source_ids")),
            _get(d, "suggested_check"), _get(d, "opened_at"),
        ])
        for oid in oids:
            rows["discrepancy_observation"].append([did, oid])
        if _get(d, "status") == "open":
            c = claim_by_key[_get(d, "claim_key")]
            lines = []
            for oid in oids:
                orow = obs_rows[oid]
                mid = orow[4]
                where = "message %s" % mid if mid else orow[14]
                lines.append('%s [%s]: "%s"' % (orow[3], where, orow[13]))
            rows["open_discrepancy"].append([
                did, _get(d, "kind"), _get(c, "entity_type"), _get(c, "entity_name"),
                _get(c, "subject"), _get(c, "target_name"), _get(c, "current_value"),
                observed, str(_get(c, "support")), str(_get(c, "runs")),
                _get(d, "suggested_check"), "\n".join(lines), _get(d, "opened_at"),
            ])

    for e in events:
        rows["audit_event"].append([
            _get(e, "event_id"), _get(e, "at"), _get(e, "discrepancy_id"),
            _get(e, "action"), _get(e, "actor"), _get(e, "note"),
            _get(e, "value"), _get(e, "fingerprint"),
        ])

    for j in joins:
        oid = _get(j, "observation_id")
        mid = _get(j, "matched")
        if _get(j, "rule") == "match" and oid in obs_by_id and mid in obs_by_id:
            a = obs_rows[oid]
            b = obs_rows[mid]
            rows["claim_join"].append([
                oid, mid, _get(j, "claim_id"), _get(j, "claim_key"),
                a[7], b[7], a[13], b[13],
            ])

    batches = [
        record_loader.RowBatch(
            entity=names[table],
            columns=[f for f, _, _ in _TABLES[table]],
            types=[t for _, t, _ in _TABLES[table]],
            rows=rows[table],
            provenance=[],
        )
        for table in FIXED
    ]
    return model, batches
