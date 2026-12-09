"""Ledger Modeler: turns the fact ledger and detection results into tables."""

import importlib.util
import sys
from pathlib import Path

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy")

_DISCREPANCY_KINDS = ["unstable", "value_conflict", "superseded", "low_support"]
_DISCREPANCY_STATUSES = ["open", "accepted", "resolved"]

# (name, type, nullable, accepted_values) per table, in FIXED order.
_FIELDS = {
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
        ("kind", "string", False, _DISCREPANCY_KINDS),
        ("claim_key", "string", False, None),
        ("status", "string", False, _DISCREPANCY_STATUSES),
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


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return parent.parent
    return Path(__file__).resolve().parent


def _load(slug, repo_root):
    modname = slug.replace("-", "_")
    directory = Path(repo_root) / "gen" / slug
    if not directory.is_dir():
        directory = _tool_root() / "gen" / slug
    path = (directory / f"{modname}.py").resolve()
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path:
        return existing
    spec = importlib.util.spec_from_file_location(modname, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _cell(value):
    if value is None:
        return None
    return str(value)


def _fact_value(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _location_text(evidence):
    loc = _get(evidence, "location")
    return f"chars {_get(loc, 'start')}-{_get(loc, 'end')}"


def _names(reserved):
    used = set(reserved)
    names = {}
    for name in FIXED:
        final = name
        if final in used:
            n = 2
            while f"{name}_{n}" in used:
                n += 1
            final = f"{name}_{n}"
        used.add(final)
        names[name] = final
    return names


def model_ledger(ledger, detection, *, reserved=(), repo_root="."):
    fp_records = _load("fp-records", repo_root)
    record_loader = _load("record-loader", repo_root)

    names = _names(reserved)

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    claims = list(_get(detection, "claims"))
    values = list(_get(detection, "values"))
    discrepancies = list(_get(detection, "discrepancies"))

    source_ids = sorted({_get(r, "source_id") for r in runs})

    entity_types = []
    for table in FIXED:
        fields = [
            fp_records.Field(name=fname, type=ftype, nullable=fnull,
                             description=None, accepted_values=accepted)
            for fname, ftype, fnull, accepted in _FIELDS[table]
        ]
        entity_types.append(fp_records.EntityType(
            name=names[table],
            description=None,
            primary_key=list(_KEYS[table]),
            fields=fields,
            source_ids=list(source_ids),
        ))

    relationships = [
        fp_records.Relationship(
            name=f"{names[from_t]}_{from_f}",
            from_entity=names[from_t],
            from_fields=[from_f],
            to_entity=names[to_t],
            to_fields=[to_f],
            nullable=False,
        )
        for from_t, from_f, to_t, to_f in _RELATIONSHIPS
    ]

    model = fp_records.LogicalModel(entity_types=entity_types,
                                    relationships=relationships)

    rows = {table: [] for table in FIXED}

    for r in runs:
        rows["extraction_run"].append([
            _cell(_get(r, "run_id")),
            _cell(_get(r, "kind")),
            _cell(_get(r, "source_id")),
            _cell(_get(r, "content_hash")),
            _cell(_get(r, "model")),
            _cell(_get(r, "prompt_version")),
            _cell(_get(r, "pass_no")),
            _cell(_get(r, "output_digest")),
            _cell(_get(r, "started_at")),
        ])

    obs_by_id = {}
    for o in observations:
        fact = _get(o, "fact")
        evidence = _get(fact, "evidence")
        source_id = _cell(_get(evidence, "source_id"))
        message_id = _cell(_get(o, "message_id"))
        quote = _cell(_get(evidence, "quote"))
        location = _location_text(evidence)
        obs_id = _cell(_get(o, "observation_id"))
        obs_by_id[obs_id] = (source_id, message_id, quote, location)
        rows["observation"].append([
            obs_id,
            _cell(_get(o, "run_id")),
            _cell(_get(o, "claim_key")),
            source_id,
            message_id,
            _cell(_get(fact, "kind")),
            _cell(_get(fact, "entity_type")),
            _cell(_get(fact, "entity_name")),
            _cell(_get(fact, "attribute")),
            _fact_value(_get(fact, "value")),
            _cell(_get(fact, "relation")),
            _cell(_get(fact, "target_type")),
            _cell(_get(fact, "target_name")),
            quote,
            location,
            _cell(_get(evidence, "confidence")),
        ])

    claims_by_key = {}
    for c in claims:
        claims_by_key[_get(c, "claim_key")] = c
        rows["claim"].append([
            _cell(_get(c, "claim_key")),
            _cell(_get(c, "kind")),
            _cell(_get(c, "entity_type")),
            _cell(_get(c, "entity_name")),
            _cell(_get(c, "subject")),
            _cell(_get(c, "target_name")),
            _cell(_get(c, "current_value")),
            _cell(_get(c, "support")),
            _cell(_get(c, "runs")),
            _cell(_get(c, "first_seen")),
            _cell(_get(c, "last_seen")),
        ])

    for v in values:
        rows["claim_value"].append([
            _cell(_get(v, "claim_key")),
            _cell(_get(v, "value")),
            _cell(_get(v, "observations")),
            _cell(_get(v, "first_seen")),
            _cell(_get(v, "last_seen")),
        ])

    for d in discrepancies:
        disc_id = _cell(_get(d, "discrepancy_id"))
        observed = " / ".join(str(x) for x in _get(d, "values"))
        obs_ids = [str(x) for x in _get(d, "observation_ids")]
        rows["discrepancy"].append([
            disc_id,
            _cell(_get(d, "kind")),
            _cell(_get(d, "claim_key")),
            _cell(_get(d, "status")),
            observed,
            ", ".join(str(x) for x in _get(d, "source_ids")),
            _cell(_get(d, "suggested_check")),
            _cell(_get(d, "opened_at")),
        ])
        for obs_id in obs_ids:
            rows["discrepancy_observation"].append([disc_id, obs_id])
        if _get(d, "status") == "open":
            claim = claims_by_key[_get(d, "claim_key")]
            lines = []
            for obs_id in obs_ids:
                source_id, message_id, quote, location = obs_by_id[obs_id]
                where = f"message {message_id}" if message_id else location
                lines.append(f'{source_id} [{where}]: "{quote}"')
            rows["open_discrepancy"].append([
                disc_id,
                _cell(_get(d, "kind")),
                _cell(_get(claim, "entity_type")),
                _cell(_get(claim, "entity_name")),
                _cell(_get(claim, "subject")),
                _cell(_get(claim, "target_name")),
                _cell(_get(claim, "current_value")),
                observed,
                _cell(_get(claim, "support")),
                _cell(_get(claim, "runs")),
                _cell(_get(d, "suggested_check")),
                "\n".join(lines),
                _cell(_get(d, "opened_at")),
            ])

    for e in events:
        rows["audit_event"].append([
            _cell(_get(e, "event_id")),
            _cell(_get(e, "at")),
            _cell(_get(e, "discrepancy_id")),
            _cell(_get(e, "action")),
            _cell(_get(e, "actor")),
            _cell(_get(e, "note")),
            _cell(_get(e, "value")),
            _cell(_get(e, "fingerprint")),
        ])

    batches = [
        record_loader.RowBatch(
            entity=names[table],
            columns=[f[0] for f in _FIELDS[table]],
            types=[f[1] for f in _FIELDS[table]],
            rows=rows[table],
            provenance=[],
        )
        for table in FIXED
    ]

    return model, batches
