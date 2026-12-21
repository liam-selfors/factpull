"""Ledger Modeler: turns the fact ledger and detection results into tables."""

import importlib.util
import os
import sys

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy")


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
            return here
        here = parent


def _load_dep(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _names(reserved):
    taken = set(reserved)
    used = set()
    result = {}
    for base in FIXED:
        candidate = base
        n = 2
        while candidate in taken or candidate in used:
            candidate = "%s_%d" % (base, n)
            n += 1
        used.add(candidate)
        result[base] = candidate
    return result


_KIND_VALUES = ["unstable", "value_conflict", "superseded", "low_support",
                "dropped", "contradiction", "cross_source"]
_STATUS_VALUES = ["open", "accepted", "resolved"]

# (name, type, nullable, accepted_values)
_TABLES = {
    "extraction_run": (["run_id"], [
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
    "observation": (["observation_id"], [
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
    "claim": (["claim_key"], [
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
    "claim_value": (["claim_key", "value"], [
        ("claim_key", "string", False, None),
        ("value", "string", False, None),
        ("observations", "bigint", False, None),
        ("first_seen", "timestamp_tz", False, None),
        ("last_seen", "timestamp_tz", False, None),
    ]),
    "discrepancy": (["discrepancy_id"], [
        ("discrepancy_id", "string", False, None),
        ("kind", "string", False, _KIND_VALUES),
        ("claim_key", "string", False, None),
        ("status", "string", False, _STATUS_VALUES),
        ("observed_values", "string", False, None),
        ("source_ids", "string", False, None),
        ("suggested_check", "string", False, None),
        ("opened_at", "timestamp_tz", True, None),
    ]),
    "discrepancy_observation": (["discrepancy_id", "observation_id"], [
        ("discrepancy_id", "string", False, None),
        ("observation_id", "string", False, None),
    ]),
    "audit_event": (["event_id"], [
        ("event_id", "string", False, None),
        ("occurred_at", "timestamp_tz", False, None),
        ("discrepancy_id", "string", False, None),
        ("action", "string", False, None),
        ("actor", "string", False, None),
        ("note", "string", True, None),
        ("value", "string", True, None),
        ("fingerprint", "string", True, None),
    ]),
    "open_discrepancy": (["discrepancy_id"], [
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


def _value_text(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _num(value):
    return str(value)


def _location_text(evidence):
    loc = _get(evidence, "location")
    return "chars %s-%s" % (_get(loc, "start"), _get(loc, "end"))


def model_ledger(ledger, detection, *, reserved=(), repo_root="."):
    fp_records = _load_dep("fp-records", repo_root)
    record_loader = _load_dep("record-loader", repo_root)

    names = _names(reserved)

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    claims = list(_get(detection, "claims"))
    values = list(_get(detection, "values"))
    discrepancies = list(_get(detection, "discrepancies"))

    source_ids = sorted({_get(r, "source_id") for r in runs})

    entity_types = []
    for base in FIXED:
        key, fields = _TABLES[base]
        entity_types.append(fp_records.EntityType(
            name=names[base],
            description=None,
            primary_key=list(key),
            fields=[
                fp_records.Field(name=fname, type=ftype, nullable=fnull,
                                 description=None,
                                 accepted_values=list(acc) if acc is not None else None)
                for fname, ftype, fnull, acc in fields
            ],
            source_ids=list(source_ids),
        ))

    relationships = []
    for from_t, from_f, to_t, to_f in _RELATIONSHIPS:
        relationships.append(fp_records.Relationship(
            name="%s_%s" % (names[from_t], from_f),
            from_entity=names[from_t],
            from_fields=[from_f],
            to_entity=names[to_t],
            to_fields=[to_f],
            nullable=False,
        ))

    model = fp_records.LogicalModel(entity_types=entity_types,
                                    relationships=relationships)

    rows = {base: [] for base in FIXED}

    for r in runs:
        rows["extraction_run"].append([
            _get(r, "run_id"), _get(r, "kind"), _get(r, "source_id"),
            _get(r, "content_hash"), _get(r, "model"), _get(r, "prompt_version"),
            _num(_get(r, "pass_no")), _get(r, "output_digest"),
            _get(r, "started_at"),
        ])

    obs_by_id = {}
    for o in observations:
        fact = _get(o, "fact")
        evidence = _get(fact, "evidence")
        obs_by_id[_get(o, "observation_id")] = o
        rows["observation"].append([
            _get(o, "observation_id"), _get(o, "run_id"), _get(o, "claim_key"),
            _get(evidence, "source_id"), _get(o, "message_id"),
            _get(fact, "kind"), _get(fact, "entity_type"), _get(fact, "entity_name"),
            _get(fact, "attribute"), _value_text(_get(fact, "value")),
            _get(fact, "relation"), _get(fact, "target_type"),
            _get(fact, "target_name"), _get(evidence, "quote"),
            _location_text(evidence), _num(_get(evidence, "confidence")),
        ])

    claim_by_key = {}
    for c in claims:
        claim_by_key[_get(c, "claim_key")] = c
        rows["claim"].append([
            _get(c, "claim_key"), _get(c, "kind"), _get(c, "entity_type"),
            _get(c, "entity_name"), _get(c, "subject"), _get(c, "target_name"),
            _get(c, "current_value"), _num(_get(c, "support")),
            _num(_get(c, "runs")), _get(c, "first_seen"), _get(c, "last_seen"),
        ])

    for v in values:
        rows["claim_value"].append([
            _get(v, "claim_key"), _get(v, "value"),
            _num(_get(v, "observations")), _get(v, "first_seen"),
            _get(v, "last_seen"),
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

    for e in events:
        rows["audit_event"].append([
            _get(e, "event_id"), _get(e, "at"), _get(e, "discrepancy_id"),
            _get(e, "action"), _get(e, "actor"), _get(e, "note"),
            _get(e, "value"), _get(e, "fingerprint"),
        ])

    for d in discrepancies:
        if _get(d, "status") != "open":
            continue
        claim = claim_by_key[_get(d, "claim_key")]
        lines = []
        for oid in _get(d, "observation_ids"):
            o = obs_by_id[oid]
            evidence = _get(_get(o, "fact"), "evidence")
            message_id = _get(o, "message_id")
            if message_id is not None:
                where = "message %s" % message_id
            else:
                where = _location_text(evidence)
            lines.append('%s [%s]: "%s"' % (_get(evidence, "source_id"), where,
                                            _get(evidence, "quote")))
        rows["open_discrepancy"].append([
            _get(d, "discrepancy_id"), _get(d, "kind"),
            _get(claim, "entity_type"), _get(claim, "entity_name"),
            _get(claim, "subject"), _get(claim, "target_name"),
            _get(claim, "current_value"), " / ".join(_get(d, "values")),
            _num(_get(claim, "support")), _num(_get(claim, "runs")),
            _get(d, "suggested_check"), "\n".join(lines), _get(d, "opened_at"),
        ])

    batches = []
    for base in FIXED:
        _, fields = _TABLES[base]
        batches.append(record_loader.RowBatch(
            entity=names[base],
            columns=[f[0] for f in fields],
            types=[f[1] for f in fields],
            rows=rows[base],
            provenance=[],
        ))

    return model, batches
