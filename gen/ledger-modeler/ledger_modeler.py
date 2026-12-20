"""Ledger Modeler: turns the fact ledger and the detection result into tables."""

import importlib.util
import os
import sys

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy")

_DISCREPANCY_KINDS = ["unstable", "value_conflict", "superseded", "low_support",
                      "dropped", "contradiction", "cross_source"]
_STATUSES = ["open", "accepted", "resolved"]

# Per table, in FIXED order: (primary key, fields); a field is
# (name, type, nullable, accepted_values).
_TABLES = (
    (["run_id"], (
        ("run_id", "string", False, None),
        ("kind", "string", False, None),
        ("source_id", "string", False, None),
        ("content_hash", "string", False, None),
        ("model_name", "string", False, None),
        ("prompt_version", "string", False, None),
        ("pass_no", "bigint", False, None),
        ("output_digest", "string", False, None),
        ("started_at", "timestamp_tz", False, None),
    )),
    (["observation_id"], (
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
    )),
    (["claim_key"], (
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
    )),
    (["claim_key", "value"], (
        ("claim_key", "string", False, None),
        ("value", "string", False, None),
        ("observations", "bigint", False, None),
        ("first_seen", "timestamp_tz", False, None),
        ("last_seen", "timestamp_tz", False, None),
    )),
    (["discrepancy_id"], (
        ("discrepancy_id", "string", False, None),
        ("kind", "string", False, _DISCREPANCY_KINDS),
        ("claim_key", "string", False, None),
        ("status", "string", False, _STATUSES),
        ("observed_values", "string", False, None),
        ("source_ids", "string", False, None),
        ("suggested_check", "string", False, None),
        ("opened_at", "timestamp_tz", True, None),
    )),
    (["discrepancy_id", "observation_id"], (
        ("discrepancy_id", "string", False, None),
        ("observation_id", "string", False, None),
    )),
    (["event_id"], (
        ("event_id", "string", False, None),
        ("occurred_at", "timestamp_tz", False, None),
        ("discrepancy_id", "string", False, None),
        ("action", "string", False, None),
        ("actor", "string", False, None),
        ("note", "string", True, None),
        ("value", "string", True, None),
        ("fingerprint", "string", True, None),
    )),
    (["discrepancy_id"], (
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
    )),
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


def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(current) != "gen" and os.path.dirname(current) != current:
        current = os.path.dirname(current)
    return os.path.dirname(current)


def _load_dependency(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _value_text(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _location_text(fact):
    location = fact["evidence"]["location"]
    return "chars %s-%s" % (location["start"], location["end"])


def _evidence_line(observation):
    evidence = observation["fact"]["evidence"]
    if observation["message_id"] is not None:
        where = "message %s" % observation["message_id"]
    else:
        where = _location_text(observation["fact"])
    return '%s [%s]: "%s"' % (evidence["source_id"], where, evidence["quote"])


def model_ledger(ledger, detection, *, reserved=(), repo_root="."):
    fp_records = _load_dependency("fp-records", repo_root)
    record_loader = _load_dependency("record-loader", repo_root)

    names = []
    for base in FIXED:
        candidate = base
        suffix = 1
        while candidate in reserved or candidate in names:
            suffix += 1
            candidate = "%s_%d" % (base, suffix)
        names.append(candidate)

    source_ids = sorted({run["source_id"] for run in ledger.runs})

    entity_types = []
    for name, (primary_key, fields) in zip(names, _TABLES):
        entity_types.append(fp_records.EntityType(
            name=name,
            description=None,
            primary_key=list(primary_key),
            fields=[
                fp_records.Field(
                    name=field_name,
                    type=field_type,
                    nullable=nullable,
                    accepted_values=None if accepted is None else list(accepted),
                )
                for field_name, field_type, nullable, accepted in fields
            ],
            source_ids=list(source_ids),
        ))

    relationships = [
        fp_records.Relationship(
            name="%s_%s" % (names[from_index], from_field),
            from_entity=names[from_index],
            from_fields=[from_field],
            to_entity=names[to_index],
            to_fields=[to_field],
            nullable=False,
        )
        for from_index, from_field, to_index, to_field in _RELATIONSHIPS
    ]

    model = fp_records.LogicalModel(entity_types=entity_types, relationships=relationships)

    run_rows = [
        [
            run["run_id"],
            run["kind"],
            run["source_id"],
            run["content_hash"],
            run["model"],
            run["prompt_version"],
            str(run["pass_no"]),
            run["output_digest"],
            run["started_at"],
        ]
        for run in ledger.runs
    ]

    observation_rows = []
    for observation in ledger.observations:
        fact = observation["fact"]
        evidence = fact["evidence"]
        observation_rows.append([
            observation["observation_id"],
            observation["run_id"],
            observation["claim_key"],
            evidence["source_id"],
            observation["message_id"],
            fact["kind"],
            fact["entity_type"],
            fact["entity_name"],
            fact["attribute"],
            _value_text(fact["value"]),
            fact["relation"],
            fact["target_type"],
            fact["target_name"],
            evidence["quote"],
            _location_text(fact),
            str(evidence["confidence"]),
        ])

    claim_rows = [
        [
            claim.claim_key,
            claim.kind,
            claim.entity_type,
            claim.entity_name,
            claim.subject,
            claim.target_name,
            claim.current_value,
            str(claim.support),
            str(claim.runs),
            claim.first_seen,
            claim.last_seen,
        ]
        for claim in detection.claims
    ]

    value_rows = [
        [
            value.claim_key,
            value.value,
            str(value.observations),
            value.first_seen,
            value.last_seen,
        ]
        for value in detection.values
    ]

    discrepancy_rows = [
        [
            discrepancy.discrepancy_id,
            discrepancy.kind,
            discrepancy.claim_key,
            discrepancy.status,
            " / ".join(discrepancy.values),
            ", ".join(discrepancy.source_ids),
            discrepancy.suggested_check,
            discrepancy.opened_at,
        ]
        for discrepancy in detection.discrepancies
    ]

    link_rows = [
        [discrepancy.discrepancy_id, observation_id]
        for discrepancy in detection.discrepancies
        for observation_id in discrepancy.observation_ids
    ]

    event_rows = [
        [
            event["event_id"],
            event["at"],
            event["discrepancy_id"],
            event["action"],
            event["actor"],
            event["note"],
            event["value"],
            event["fingerprint"],
        ]
        for event in ledger.events
    ]

    claims_by_key = {claim.claim_key: claim for claim in detection.claims}
    observations_by_id = {
        observation["observation_id"]: observation for observation in ledger.observations
    }
    open_rows = []
    for discrepancy in detection.discrepancies:
        if discrepancy.status == "open":
            claim = claims_by_key[discrepancy.claim_key]
            open_rows.append([
                discrepancy.discrepancy_id,
                discrepancy.kind,
                claim.entity_type,
                claim.entity_name,
                claim.subject,
                claim.target_name,
                claim.current_value,
                " / ".join(discrepancy.values),
                str(claim.support),
                str(claim.runs),
                discrepancy.suggested_check,
                "\n".join(
                    _evidence_line(observations_by_id[observation_id])
                    for observation_id in discrepancy.observation_ids
                ),
                discrepancy.opened_at,
            ])

    all_rows = (run_rows, observation_rows, claim_rows, value_rows,
                discrepancy_rows, link_rows, event_rows, open_rows)

    batches = [
        record_loader.RowBatch(
            entity=name,
            columns=[field[0] for field in fields],
            types=[field[1] for field in fields],
            rows=rows,
            provenance=[],
        )
        for name, (_, fields), rows in zip(names, _TABLES, all_rows)
    ]

    return model, batches
