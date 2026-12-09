"""Conversation Modeler: turns conversations and their facts into queryable tables."""

import importlib.util
import os
import re
import sys

FIXED = ("conversation", "participant", "conversation_participant", "message",
         "fact", "entity", "entity_link")

# (entity, [(field, type, nullable)], primary_key)
_FIXED_DEFS = [
    ("conversation", [
        ("conversation_id", "string", False),
        ("source_id", "string", False),
        ("medium", "string", False),
        ("title", "string", True),
        ("started_at", "timestamp_tz", True),
    ], ["conversation_id"]),
    ("participant", [
        ("participant_id", "string", False),
        ("display_name", "string", False),
        ("email", "string", True),
        ("handle", "string", True),
    ], ["participant_id"]),
    ("conversation_participant", [
        ("conversation_id", "string", False),
        ("participant_id", "string", False),
    ], ["conversation_id", "participant_id"]),
    ("message", [
        ("message_id", "string", False),
        ("conversation_id", "string", False),
        ("sender", "string", False),
        ("sent_at", "timestamp_tz", True),
        ("start_seconds", "decimal(12,3)", True),
        ("end_seconds", "decimal(12,3)", True),
        ("reply_to", "string", True),
        ("location", "string", True),
        ("text", "string", False),
    ], ["message_id"]),
    ("fact", [
        ("fact_id", "string", False),
        ("kind", "string", False),
        ("entity_type", "string", False),
        ("entity_name", "string", False),
        ("attribute", "string", True),
        ("value", "string", True),
        ("value_type", "string", True),
        ("relation", "string", True),
        ("target_type", "string", True),
        ("target_name", "string", True),
        ("source_id", "string", False),
        ("message_id", "string", True),
        ("quote", "string", False),
        ("confidence", "decimal(4,3)", False),
    ], ["fact_id"]),
    ("entity", [
        ("entity_key", "bigint", False),
        ("entity_type", "string", False),
        ("name", "string", False),
        ("participant_id", "string", True),
    ], ["entity_key"]),
    ("entity_link", [
        ("from_entity_key", "bigint", False),
        ("relation", "string", False),
        ("to_entity_key", "bigint", False),
    ], ["from_entity_key", "relation", "to_entity_key"]),
]

# (from_entity, from_field, to_entity, to_field)
_FIXED_RELS = [
    ("conversation_participant", "conversation_id", "conversation", "conversation_id"),
    ("conversation_participant", "participant_id", "participant", "participant_id"),
    ("message", "conversation_id", "conversation", "conversation_id"),
    ("message", "sender", "participant", "participant_id"),
    ("fact", "message_id", "message", "message_id"),
    ("entity", "participant_id", "participant", "participant_id"),
    ("entity_link", "from_entity_key", "entity", "entity_key"),
    ("entity_link", "to_entity_key", "entity", "entity_key"),
]


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    mod_name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def table_name(text):
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if not s:
        return "unnamed"
    if s[0].isdigit():
        return "t_" + s
    return s


def _text(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _unique_name(base, taken):
    name = base
    i = 2
    while name in taken:
        name = "%s_%d" % (base, i)
        i += 1
    return name


def model_conversations(conversations, facts, *, reserved=(), repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)

    source_ids = sorted({c.source_id for c in conversations})
    rows = {name: [] for name in FIXED}
    provenance = {name: [] for name in FIXED}

    # participants
    participants = {}
    for c in conversations:
        for p in c.participants:
            if p.participant_id not in participants:
                participants[p.participant_id] = [
                    _text(p.participant_id), _text(p.display_name), _text(p.email), _text(p.handle)]

    pairs = set()

    def add_pair(cid, pid):
        if (cid, pid) not in pairs:
            pairs.add((cid, pid))
            rows["conversation_participant"].append([_text(cid), _text(pid)])

    messages = {}
    for c in conversations:
        rows["conversation"].append([
            _text(c.conversation_id), _text(c.source_id), _text(c.medium),
            _text(c.title), _text(c.started_at)])
        members = [p.participant_id for p in c.participants]
        for pid in members:
            add_pair(c.conversation_id, pid)
        for m in c.messages:
            if m.sender not in members:
                participants.setdefault(m.sender, [_text(m.sender), _text(m.sender), None, None])
                add_pair(c.conversation_id, m.sender)
            messages[m.message_id] = m
            rows["message"].append([
                _text(m.message_id), _text(c.conversation_id), _text(m.sender),
                _text(m.sent_at), _text(m.start_seconds), _text(m.end_seconds),
                _text(m.reply_to), _text(m.location), _text(m.text)])
    rows["participant"] = list(participants.values())

    # facts
    seen = set()
    unique = []
    for f, mid in facts:
        fid = fp.fact_id(f)
        if fid not in seen:
            seen.add(fid)
            unique.append((f, mid))
            ev = f.evidence
            rows["fact"].append([
                _text(fid), _text(f.kind), _text(f.entity_type), _text(f.entity_name),
                _text(f.attribute), _text(f.value), _text(f.value_type), _text(f.relation),
                _text(f.target_type), _text(f.target_name), _text(ev.source_id), _text(mid),
                _text(ev.quote), _text(ev.confidence)])

    # entities
    entities = {}  # (type, folded) -> [key, type, name, (fact, mid)]

    def meet(etype, name, f, mid):
        k = (etype, name.casefold())
        if k not in entities:
            entities[k] = [len(entities) + 1, etype, name, (f, mid)]
        return entities[k][0]

    links = {}
    for f, mid in unique:
        from_key = meet(f.entity_type, f.entity_name, f, mid)
        if f.kind == "relationship":
            to_key = meet(f.target_type, f.target_name, f, mid)
            links.setdefault((from_key, f.relation, to_key), None)

    display_counts = {}
    for prow in rows["participant"]:
        folded = prow[1].casefold()
        display_counts.setdefault(folded, []).append(prow[0])

    ordered = list(entities.values())
    for key, etype, name, _first in ordered:
        pid = None
        matches = display_counts.get(name.casefold(), [])
        if etype == "person" and len(matches) == 1:
            pid = matches[0]
        rows["entity"].append([str(key), _text(etype), _text(name), pid])
    rows["entity_link"] = [[str(a), _text(r), str(b)] for a, r, b in links]

    # model: fixed tables
    entity_types = []
    nullable_of = {}
    batches_def = []  # (table, columns, types)
    for ent, fields, pk in _FIXED_DEFS:
        fobjs = []
        for fname, ftype, nullable in fields:
            nullable_of[(ent, fname)] = nullable
            fobjs.append(fp.Field(
                name=fname, type=ftype, nullable=nullable,
                accepted_values=["email", "chat", "meeting"] if (ent, fname) == ("conversation", "medium") else None))
        entity_types.append(fp.EntityType(
            name=ent, description=None, primary_key=list(pk), fields=fobjs,
            source_ids=list(source_ids)))
        batches_def.append((ent, [x[0] for x in fields], [x[1] for x in fields]))
    relationships = [
        fp.Relationship(name="%s_%s" % (fe, ff), from_entity=fe, from_fields=[ff],
                        to_entity=te, to_fields=[tf], nullable=nullable_of[(fe, ff)])
        for fe, ff, te, tf in _FIXED_RELS]

    # typed tables
    def prov(table, key, field, f, mid):
        ev = f.evidence
        msg = messages.get(mid)
        if msg is not None:
            loc = msg.location
        else:
            loc = "chars %s-%s" % (ev.location.start, ev.location.end)
        return rl.ProvenanceRow(entity=table, entity_key=str(key), field=field,
                                source_id=ev.source_id, location=loc, quote=ev.quote,
                                confidence=ev.confidence)

    first_values = {}
    for f, mid in unique:
        if f.kind == "attribute":
            first_values.setdefault((f.entity_type, f.entity_name.casefold(), f.attribute), (f, mid))

    types = []
    for ent in ordered:
        if ent[1] not in types:
            types.append(ent[1])

    taken = set(FIXED) | set(reserved)
    for etype in types:
        table = _unique_name(table_name(etype), taken)
        taken.add(table)
        attrs = []
        for f, _mid in unique:
            if f.kind == "attribute" and f.entity_type == etype and f.attribute not in attrs:
                attrs.append(f.attribute)
        field_names = ["entity_key", "name"]
        for a in attrs:
            field_names.append(_unique_name(table_name(a), field_names))
        field_types = ["bigint", "string"] + ["string"] * len(attrs)
        fobjs = [fp.Field(name="entity_key", type="bigint", nullable=False),
                 fp.Field(name="name", type="string", nullable=False)]
        fobjs += [fp.Field(name=n, type="string", nullable=True) for n in field_names[2:]]
        entity_types.append(fp.EntityType(
            name=table, description=None, primary_key=["entity_key"], fields=fobjs,
            source_ids=list(source_ids)))
        relationships.append(fp.Relationship(
            name="%s_entity_key" % table, from_entity=table, from_fields=["entity_key"],
            to_entity="entity", to_fields=["entity_key"], nullable=False))
        trows = []
        tprov = []
        for key, t, name, (ff, fmid) in ordered:
            if t != etype:
                continue
            row = [str(key), _text(name)]
            tprov.append(prov(table, key, "name", ff, fmid))
            for a, fname in zip(attrs, field_names[2:]):
                hit = first_values.get((etype, name.casefold(), a))
                cell = _text(hit[0].value) if hit is not None else None
                row.append(cell)
                if cell is not None:
                    tprov.append(prov(table, key, fname, hit[0], hit[1]))
            trows.append(row)
        rows[table] = trows
        provenance[table] = tprov
        batches_def.append((table, field_names, field_types))

    model = fp.LogicalModel(entity_types=entity_types, relationships=relationships)
    batches = [rl.RowBatch(entity=t, columns=cols, types=tys, rows=rows[t], provenance=provenance[t])
               for t, cols, tys in batches_def]
    return model, batches
