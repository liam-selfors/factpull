"""Ledger Modeler: turns the fact ledger and detected discrepancies into tables."""

import importlib.util
import os
import sys

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy")

_KINDS = ["unstable", "value_conflict", "superseded", "low_support", "dropped",
          "contradiction", "cross_source"]
_STATUSES = ["open", "accepted", "resolved"]

# (name, type, nullable, accepted_values) per table, in FIXED order.
_TABLES = {
    "extraction_run": [
        ("run_id", "string", False, None),
        ("kind", "string", False, None),
        ("source_id", "string", False, None),
        ("content_hash", "string", False, None),
        ("model_name", "string", False, None),
        ("prompt_version", "string", False, None),
        ("pass_no", "bigint", False, None),
        ("output_digest", "string", False, None),
        ("started_at", "timestamp_tz", False, None),
    ],
    "observation": [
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
    ],
    "claim": [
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
    ],
    "claim_value": [
        ("claim_key", "string", False, None),
        ("value", "string", False, None),
        ("observations", "bigint", False, None),
        ("first_seen", "timestamp_tz", False, None),
        ("last_seen", "timestamp_tz", False, None),
    ],
    "discrepancy": [
        ("discrepancy_id", "string", False, None),
        ("kind", "string", False, _KINDS),
        ("claim_key", "string", False, None),
        ("status", "string", False, _STATUSES),
        ("observed_values", "string", False, None),
        ("source_ids", "string", False, None),
        ("suggested_check", "string", False, None),
        ("opened_at", "timestamp_tz", True, None),
    ],
    "discrepancy_observation": [
        ("discrepancy_id", "string", False, None),
        ("observation_id", "string", False, None),
    ],
    "audit_event": [
        ("event_id", "string", False, None),
        ("occurred_at", "timestamp_tz", False, None),
        ("discrepancy_id", "string", False, None),
        ("action", "string", False, None),
        ("actor", "string", False, None),
        ("note", "string", True, None),
        ("value", "string", True, None),
        ("fingerprint", "string", True, None),
    ],
    "open_discrepancy": [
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
}

# (from table, from field, to table, to field)
_RELATIONSHIPS = [
    ("observation", "run_id", "extraction_run", "run_id"),
    ("claim_value", "claim_key", "claim", "claim_key"),
    ("discrepancy", "claim_key", "claim", "claim_key"),
    ("discrepancy_observation", "discrepancy_id", "discrepancy", "discrepancy_id"),
    ("discrepancy_observation", "observation_id", "observation", "observation_id"),
    ("open_discrepancy", "discrepancy_id", "discrepancy", "discrepancy_id"),
]


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _text(v):
    return None if v is None else str(v)


def _value_text(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _names(reserved):
    taken = set(reserved)
    final = {}
    for name in FIXED:
        candidate = name
        n = 1
        while candidate in taken:
            n += 1
            candidate = f"{name}_{n}"
        taken.add(candidate)
        final[name] = candidate
    return final


def model_ledger(ledger, detection, *, reserved=(), repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)
    names = _names(reserved)

    runs = ledger.runs
    observations = ledger.observations
    events = ledger.events
    claims = detection.claims
    values = detection.values
    discrepancies = detection.discrepancies

    source_ids = sorted({r["source_id"] for r in runs})

    entity_types = []
    for table in FIXED:
        entity_types.append(fp.EntityType(
            name=names[table],
            description=None,
            primary_key=list(_KEYS[table]),
            fields=[fp.Field(name=f, type=t, nullable=n, accepted_values=(list(a) if a else None))
                    for f, t, n, a in _TABLES[table]],
            source_ids=list(source_ids),
        ))
    relationships = [
        fp.Relationship(
            name=f"{names[ft]}_{ff}",
            from_entity=names[ft],
            from_fields=[ff],
            to_entity=names[tt],
            to_fields=[tf],
            nullable=False,
        )
        for ft, ff, tt, tf in _RELATIONSHIPS
    ]
    model = fp.LogicalModel(entity_types=entity_types, relationships=relationships)

    rows = {t: [] for t in FIXED}

    for r in runs:
        rows["extraction_run"].append([
            r["run_id"], r["kind"], r["source_id"], r["content_hash"], r["model"],
            r["prompt_version"], _text(r["pass_no"]), r["output_digest"], r["started_at"],
        ])

    obs_info = {}
    for o in observations:
        fact = o["fact"]
        ev = fact["evidence"]
        loc = ev["location"]
        location = f"chars {loc['start']}-{loc['end']}"
        obs_info[o["observation_id"]] = (ev["source_id"], o["message_id"], location, ev["quote"])
        rows["observation"].append([
            o["observation_id"], o["run_id"], o["claim_key"], ev["source_id"], o["message_id"],
            fact["kind"], fact["entity_type"], fact["entity_name"], fact["attribute"],
            _value_text(fact["value"]), fact["relation"], fact["target_type"],
            fact["target_name"], ev["quote"], location, _text(ev["confidence"]),
        ])

    claim_by_key = {}
    for c in claims:
        claim_by_key[c.claim_key] = c
        rows["claim"].append([
            c.claim_key, c.kind, c.entity_type, c.entity_name, _text(c.subject),
            _text(c.target_name), _text(c.current_value), _text(c.support), _text(c.runs),
            _text(c.first_seen), _text(c.last_seen),
        ])

    for v in values:
        rows["claim_value"].append([
            v.claim_key, _text(v.value), _text(v.observations), _text(v.first_seen),
            _text(v.last_seen),
        ])

    for d in discrepancies:
        observed = " / ".join(str(x) for x in d.values)
        rows["discrepancy"].append([
            d.discrepancy_id, d.kind, d.claim_key, d.status, observed,
            ", ".join(str(x) for x in d.source_ids), d.suggested_check, _text(d.opened_at),
        ])
        for oid in d.observation_ids:
            rows["discrepancy_observation"].append([d.discrepancy_id, oid])
        if d.status == "open":
            c = claim_by_key[d.claim_key]
            lines = []
            for oid in d.observation_ids:
                src, msg, location, quote = obs_info[oid]
                where = f"message {msg}" if msg is not None else location
                lines.append(f'{src} [{where}]: "{quote}"')
            rows["open_discrepancy"].append([
                d.discrepancy_id, d.kind, c.entity_type, c.entity_name, _text(c.subject),
                _text(c.target_name), _text(c.current_value), observed, _text(c.support),
                _text(c.runs), d.suggested_check, "\n".join(lines), _text(d.opened_at),
            ])

    for e in events:
        rows["audit_event"].append([
            e["event_id"], e["at"], e["discrepancy_id"], e["action"], e["actor"],
            e["note"], e["value"], e["fingerprint"],
        ])

    batches = [
        rl.RowBatch(
            entity=names[t],
            columns=[f for f, _, _, _ in _TABLES[t]],
            types=[ty for _, ty, _, _ in _TABLES[t]],
            rows=rows[t],
            provenance=[],
        )
        for t in FIXED
    ]
    return model, batches
