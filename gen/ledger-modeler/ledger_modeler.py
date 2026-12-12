"""Ledger Modeler: turns the fact ledger and detection results into tables."""

import importlib.util
import os
import sys

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy")


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load_dep(slug, repo_root):
    mod_name = slug.replace("-", "_")
    rel = os.path.join("gen", slug)
    base = os.path.join(repo_root, rel)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), rel)
    path = os.path.realpath(os.path.join(base, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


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
    ],
    "claim": [
        ("claim_key", "string", False), ("kind", "string", False),
        ("entity_type", "string", False), ("entity_name", "string", False),
        ("subject", "string", True), ("target_name", "string", True),
        ("current_value", "string", True), ("support", "bigint", False),
        ("runs", "bigint", False), ("first_seen", "timestamp_tz", False),
        ("last_seen", "timestamp_tz", False),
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

_ACCEPTED = {
    ("discrepancy", "kind"): ["unstable", "value_conflict", "superseded",
                              "low_support", "dropped", "contradiction"],
    ("discrepancy", "status"): ["open", "accepted", "resolved"],
}

_RELATIONSHIPS = [
    ("observation", "run_id", "extraction_run"),
    ("claim_value", "claim_key", "claim"),
    ("discrepancy", "claim_key", "claim"),
    ("discrepancy_observation", "discrepancy_id", "discrepancy"),
    ("discrepancy_observation", "observation_id", "observation"),
    ("open_discrepancy", "discrepancy_id", "discrepancy"),
]


def _value_text(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def model_ledger(ledger, detection, *, reserved=(), repo_root="."):
    fp = _load_dep("fp-records", repo_root)
    rl = _load_dep("record-loader", repo_root)

    used = set(reserved)
    names = {}
    for name in FIXED:
        final = name
        n = 2
        while final in used:
            final = "%s_%d" % (name, n)
            n += 1
        used.add(final)
        names[name] = final

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    claims = list(_get(detection, "claims"))
    values = list(_get(detection, "values"))
    discrepancies = list(_get(detection, "discrepancies"))

    source_ids = sorted({_get(r, "source_id") for r in runs})

    entity_types = []
    for name in FIXED:
        fields = [
            fp.Field(name=fname, type=ftype, nullable=fnull, description=None,
                     accepted_values=(list(_ACCEPTED[(name, fname)])
                                      if (name, fname) in _ACCEPTED else None))
            for fname, ftype, fnull in _TABLES[name]
        ]
        entity_types.append(fp.EntityType(
            name=names[name], description=None,
            primary_key=list(_KEYS[name]), fields=fields,
            source_ids=list(source_ids)))

    relationships = []
    for from_t, from_f, to_t in _RELATIONSHIPS:
        relationships.append(fp.Relationship(
            name="%s_%s" % (names[from_t], from_f),
            from_entity=names[from_t], from_fields=[from_f],
            to_entity=names[to_t], to_fields=list(_KEYS[to_t]),
            nullable=False))

    model = fp.LogicalModel(entity_types=entity_types, relationships=relationships)

    rows = {name: [] for name in FIXED}

    for r in runs:
        rows["extraction_run"].append([
            _get(r, "run_id"), _get(r, "kind"), _get(r, "source_id"),
            _get(r, "content_hash"), _get(r, "model"), _get(r, "prompt_version"),
            str(_get(r, "pass_no")), _get(r, "output_digest"), _get(r, "started_at"),
        ])

    obs_info = {}
    for o in observations:
        fact = _get(o, "fact")
        ev = fact["evidence"]
        loc = ev["location"]
        location = "chars %s-%s" % (loc["start"], loc["end"])
        message_id = _get(o, "message_id")
        obs_info[_get(o, "observation_id")] = (
            ev["source_id"], message_id, location, ev["quote"])
        rows["observation"].append([
            _get(o, "observation_id"), _get(o, "run_id"), _get(o, "claim_key"),
            ev["source_id"], message_id, fact["kind"], fact["entity_type"],
            fact["entity_name"], fact["attribute"], _value_text(fact["value"]),
            fact["relation"], fact["target_type"], fact["target_name"],
            ev["quote"], location, str(ev["confidence"]),
        ])

    claim_by_key = {}
    for c in claims:
        claim_by_key[_get(c, "claim_key")] = c
        rows["claim"].append([
            _get(c, "claim_key"), _get(c, "kind"), _get(c, "entity_type"),
            _get(c, "entity_name"), _get(c, "subject"), _get(c, "target_name"),
            _get(c, "current_value"), str(_get(c, "support")), str(_get(c, "runs")),
            _get(c, "first_seen"), _get(c, "last_seen"),
        ])

    for v in values:
        rows["claim_value"].append([
            _get(v, "claim_key"), _get(v, "value"), str(_get(v, "observations")),
            _get(v, "first_seen"), _get(v, "last_seen"),
        ])

    for d in discrepancies:
        observed = " / ".join(_get(d, "values"))
        obs_ids = list(_get(d, "observation_ids"))
        rows["discrepancy"].append([
            _get(d, "discrepancy_id"), _get(d, "kind"), _get(d, "claim_key"),
            _get(d, "status"), observed, ", ".join(_get(d, "source_ids")),
            _get(d, "suggested_check"), _get(d, "opened_at"),
        ])
        for oid in obs_ids:
            rows["discrepancy_observation"].append([_get(d, "discrepancy_id"), oid])
        if _get(d, "status") == "open":
            c = claim_by_key[_get(d, "claim_key")]
            lines = []
            for oid in obs_ids:
                src, message_id, location, quote = obs_info[oid]
                where = ("message %s" % message_id) if message_id is not None else location
                lines.append('%s [%s]: "%s"' % (src, where, quote))
            rows["open_discrepancy"].append([
                _get(d, "discrepancy_id"), _get(d, "kind"),
                _get(c, "entity_type"), _get(c, "entity_name"), _get(c, "subject"),
                _get(c, "target_name"), _get(c, "current_value"), observed,
                str(_get(c, "support")), str(_get(c, "runs")),
                _get(d, "suggested_check"), "\n".join(lines), _get(d, "opened_at"),
            ])

    for e in events:
        rows["audit_event"].append([
            _get(e, "event_id"), _get(e, "at"), _get(e, "discrepancy_id"),
            _get(e, "action"), _get(e, "actor"), _get(e, "note"),
            _get(e, "value"), _get(e, "fingerprint"),
        ])

    batches = []
    for name in FIXED:
        batches.append(rl.RowBatch(
            entity=names[name],
            columns=[f[0] for f in _TABLES[name]],
            types=[f[1] for f in _TABLES[name]],
            rows=rows[name],
            provenance=[]))

    return model, batches
