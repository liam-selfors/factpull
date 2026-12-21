"""Conversation Modeler: turns conversations and their facts into queryable tables."""

import importlib.util
import os
import re
import sys

FIXED = ("conversation", "participant", "conversation_participant", "message",
         "fact", "entity", "entity_link")


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    name = slug.replace("-", "_")
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def table_name(text):
    result = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if result[:1].isdigit():
        result = "t_" + result
    return result or "unnamed"


def _cell(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _field(fp, name, type_, nullable=False, accepted_values=None):
    return fp.Field(name=name, type=type_, nullable=nullable, accepted_values=accepted_values)


def _fixed_entity_types(fp, source_ids):
    S, T, D = "string", "timestamp_tz", "decimal(12,3)"
    specs = [
        ("conversation", ["conversation_id"], [
            ("conversation_id", S, False), ("source_id", S, False), ("medium", S, False),
            ("title", S, True), ("started_at", T, True)]),
        ("participant", ["participant_id"], [
            ("participant_id", S, False), ("display_name", S, False),
            ("email", S, True), ("handle", S, True)]),
        ("conversation_participant", ["conversation_id", "participant_id"], [
            ("conversation_id", S, False), ("participant_id", S, False)]),
        ("message", ["message_id"], [
            ("message_id", S, False), ("conversation_id", S, False), ("sender", S, False),
            ("sent_at", T, True), ("start_seconds", D, True), ("end_seconds", D, True),
            ("reply_to", S, True), ("location", S, True), ("text", S, False)]),
        ("fact", ["fact_id"], [
            ("fact_id", S, False), ("kind", S, False), ("entity_type", S, False),
            ("entity_name", S, False), ("attribute", S, True), ("value", S, True),
            ("value_type", S, True), ("relation", S, True), ("target_type", S, True),
            ("target_name", S, True), ("source_id", S, False), ("message_id", S, True),
            ("quote", S, False), ("confidence", "decimal(4,3)", False)]),
        ("entity", ["entity_key"], [
            ("entity_key", "bigint", False), ("entity_type", S, False), ("name", S, False),
            ("participant_id", S, True)]),
        ("entity_link", ["from_entity_key", "relation", "to_entity_key"], [
            ("from_entity_key", "bigint", False), ("relation", S, False),
            ("to_entity_key", "bigint", False)]),
    ]
    result = []
    for name, key, fields in specs:
        built = []
        for fname, ftype, nullable in fields:
            accepted = ["email", "chat", "meeting", "document"] if (name, fname) == ("conversation", "medium") else None
            built.append(_field(fp, fname, ftype, nullable, accepted))
        result.append(fp.EntityType(name=name, description=None, primary_key=list(key),
                                    fields=built, source_ids=list(source_ids)))
    return result


def _fixed_relationships(fp):
    specs = [
        ("conversation_participant", "conversation_id", "conversation", "conversation_id", False),
        ("conversation_participant", "participant_id", "participant", "participant_id", False),
        ("message", "conversation_id", "conversation", "conversation_id", False),
        ("message", "sender", "participant", "participant_id", False),
        ("fact", "message_id", "message", "message_id", True),
        ("entity", "participant_id", "participant", "participant_id", True),
        ("entity_link", "from_entity_key", "entity", "entity_key", False),
        ("entity_link", "to_entity_key", "entity", "entity_key", False),
    ]
    return [fp.Relationship(name=f"{fe}_{ff}", from_entity=fe, from_fields=[ff],
                            to_entity=te, to_fields=[tf], nullable=nullable)
            for fe, ff, te, tf, nullable in specs]


def model_conversations(conversations, facts, *, reserved=(), repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)

    source_ids = sorted({c.source_id for c in conversations})
    entity_types = _fixed_entity_types(fp, source_ids)
    relationships = _fixed_relationships(fp)

    # Conversation, participant, conversation_participant, message rows.
    conversation_rows = []
    participants = {}
    pair_rows = []
    pairs = set()
    message_rows = []
    message_locations = {}

    def meet(pid, name, email, handle):
        entry = participants.setdefault(pid, {"names": [], "email": None, "handle": None})
        entry["names"].append(name)
        if entry["email"] is None:
            entry["email"] = email
        if entry["handle"] is None:
            entry["handle"] = handle

    def pair(cid, pid):
        if (cid, pid) not in pairs:
            pairs.add((cid, pid))
            pair_rows.append([_cell(cid), _cell(pid)])

    for conv in conversations:
        cid = conv.conversation_id
        conversation_rows.append([_cell(cid), _cell(conv.source_id), _cell(conv.medium),
                                  _cell(conv.title), _cell(conv.started_at)])
        own = set()
        for p in conv.participants:
            meet(p.participant_id, p.display_name, p.email, p.handle)
            own.add(p.participant_id)
            pair(cid, p.participant_id)
        for m in conv.messages:
            message_rows.append([_cell(m.message_id), _cell(cid), _cell(m.sender),
                                 _cell(m.sent_at), _cell(m.start_seconds), _cell(m.end_seconds),
                                 _cell(m.reply_to), _cell(m.location), _cell(m.text)])
            message_locations[m.message_id] = m.location
            if m.sender not in own:
                if m.sender not in participants:
                    meet(m.sender, m.sender, None, None)
                pair(cid, m.sender)

    participant_rows = []
    for pid, entry in participants.items():
        others = [n for n in entry["names"] if n != pid and n != entry["email"]]
        display = (others or entry["names"])[0]
        participant_rows.append([_cell(pid), _cell(display), _cell(entry["email"]),
                                 _cell(entry["handle"])])

    # Fact rows.
    fact_rows = []
    seen_ids = set()
    for f, mid in facts:
        fid = fp.fact_id(f)
        if fid in seen_ids:
            continue
        seen_ids.add(fid)
        ev = f.evidence
        fact_rows.append([fid, _cell(f.kind), _cell(f.entity_type), _cell(f.entity_name),
                          _cell(f.attribute), _cell(f.value), _cell(f.value_type),
                          _cell(f.relation), _cell(f.target_type), _cell(f.target_name),
                          _cell(ev.source_id), _cell(mid), _cell(ev.quote),
                          _cell(ev.confidence)])

    # Entities.
    entities = {}  # (type, casefolded name) -> dict
    ordered = []

    def entity(etype, name, f, mid):
        k = (etype, name.casefold())
        if k not in entities:
            e = {"key": len(ordered) + 1, "type": etype, "name": name, "fact": f, "mid": mid}
            entities[k] = e
            ordered.append(e)
        return entities[k]

    link_rows = []
    links = set()
    attr_facts = []  # (entity, fact, mid)
    for f, mid in facts:
        own_entity = entity(f.entity_type, f.entity_name, f, mid)
        if f.kind == "relationship":
            target = entity(f.target_type, f.target_name, f, mid)
            link = (own_entity["key"], f.relation, target["key"])
            if link not in links:
                links.add(link)
                link_rows.append([str(link[0]), _cell(f.relation), str(link[2])])
        if f.kind == "attribute":
            attr_facts.append((own_entity, f, mid))

    entity_rows = []
    for e in ordered:
        pid = None
        if e["type"] == "person":
            matches = [r[0] for r in participant_rows if r[1].casefold() == e["name"].casefold()]
            if len(matches) == 1:
                pid = matches[0]
        entity_rows.append([str(e["key"]), _cell(e["type"]), _cell(e["name"]), pid])

    batches = []
    fixed_rows = [conversation_rows, participant_rows, pair_rows, message_rows,
                  fact_rows, entity_rows, link_rows]
    for et, rows in zip(entity_types, fixed_rows):
        batches.append(rl.RowBatch(entity=et.name, columns=[fl.name for fl in et.fields],
                                   types=[fl.type for fl in et.fields], rows=rows,
                                   provenance=[]))

    def location_of(f, mid):
        if mid in message_locations:
            return message_locations[mid]
        loc = f.evidence.location
        return f"chars {loc.start}-{loc.end}"

    # Typed tables.
    taken = []
    for etype in dict.fromkeys(e["type"] for e in ordered):
        base = table_name(etype)
        tname, n = base, 2
        while tname in FIXED or tname in reserved or tname in taken:
            tname = f"{base}_{n}"
            n += 1
        taken.append(tname)

        field_of = {}
        field_names = ["entity_key", "name"]
        for e, f, _mid in attr_facts:
            if e["type"] == etype and f.attribute not in field_of:
                fbase = table_name(f.attribute)
                fname, n = fbase, 2
                while fname in field_names:
                    fname = f"{fbase}_{n}"
                    n += 1
                field_of[f.attribute] = fname
                field_names.append(fname)

        fields = [_field(fp, "entity_key", "bigint"), _field(fp, "name", "string")]
        fields += [_field(fp, fname, "string", True) for fname in field_names[2:]]
        entity_types.append(fp.EntityType(name=tname, description=None,
                                          primary_key=["entity_key"], fields=fields))
        relationships.append(fp.Relationship(name=f"{tname}_entity_key", from_entity=tname,
                                             from_fields=["entity_key"], to_entity="entity",
                                             to_fields=["entity_key"], nullable=False))

        rows = []
        provenance = []
        for e in ordered:
            if e["type"] != etype:
                continue
            key = str(e["key"])
            first = {}
            for owner, f, mid in attr_facts:
                if owner is e and f.attribute not in first:
                    first[f.attribute] = (f, mid)
            row = [key, _cell(e["name"])]
            ev = e["fact"].evidence
            provenance.append(rl.ProvenanceRow(
                entity=tname, entity_key=key, field="name", source_id=ev.source_id,
                location=location_of(e["fact"], e["mid"]), quote=ev.quote,
                confidence=ev.confidence))
            for attribute, fname in field_of.items():
                value = None
                if attribute in first:
                    f, mid = first[attribute]
                    value = _cell(f.value)
                    if value is not None:
                        fev = f.evidence
                        provenance.append(rl.ProvenanceRow(
                            entity=tname, entity_key=key, field=fname,
                            source_id=fev.source_id, location=location_of(f, mid),
                            quote=fev.quote, confidence=fev.confidence))
                row.append(value)
            rows.append(row)
        batches.append(rl.RowBatch(entity=tname, columns=[fl.name for fl in fields],
                                   types=[fl.type for fl in fields], rows=rows,
                                   provenance=provenance))

    model = fp.LogicalModel(entity_types=entity_types, relationships=relationships)
    return model, batches
