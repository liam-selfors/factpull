"""Conversation Modeler: turns conversations and their facts into queryable tables."""

import importlib.util
import os
import re
import sys

FIXED = ("conversation", "participant", "conversation_participant", "message", "fact", "entity", "entity_link")


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def table_name(text):
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if not s:
        return "unnamed"
    if s[0].isdigit():
        s = "t_" + s
    return s


def _cell(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


_FIXED_TYPES = [
    ("conversation", ["conversation_id"], [
        ("conversation_id", "string", False, None),
        ("source_id", "string", False, None),
        ("medium", "string", False, ["email", "chat", "meeting", "document"]),
        ("title", "string", True, None),
        ("started_at", "timestamp_tz", True, None),
    ]),
    ("participant", ["participant_id"], [
        ("participant_id", "string", False, None),
        ("display_name", "string", False, None),
        ("email", "string", True, None),
        ("handle", "string", True, None),
    ]),
    ("conversation_participant", ["conversation_id", "participant_id"], [
        ("conversation_id", "string", False, None),
        ("participant_id", "string", False, None),
    ]),
    ("message", ["message_id"], [
        ("message_id", "string", False, None),
        ("conversation_id", "string", False, None),
        ("sender", "string", False, None),
        ("sent_at", "timestamp_tz", True, None),
        ("start_seconds", "decimal(12,3)", True, None),
        ("end_seconds", "decimal(12,3)", True, None),
        ("reply_to", "string", True, None),
        ("location", "string", True, None),
        ("text", "string", False, None),
    ]),
    ("fact", ["fact_id"], [
        ("fact_id", "string", False, None),
        ("kind", "string", False, None),
        ("entity_type", "string", False, None),
        ("entity_name", "string", False, None),
        ("attribute", "string", True, None),
        ("value", "string", True, None),
        ("value_type", "string", True, None),
        ("relation", "string", True, None),
        ("target_type", "string", True, None),
        ("target_name", "string", True, None),
        ("source_id", "string", False, None),
        ("message_id", "string", True, None),
        ("quote", "string", False, None),
        ("confidence", "decimal(4,3)", False, None),
    ]),
    ("entity", ["entity_key"], [
        ("entity_key", "bigint", False, None),
        ("entity_type", "string", False, None),
        ("name", "string", False, None),
        ("participant_id", "string", True, None),
    ]),
    ("entity_link", ["from_entity_key", "relation", "to_entity_key"], [
        ("from_entity_key", "bigint", False, None),
        ("relation", "string", False, None),
        ("to_entity_key", "bigint", False, None),
    ]),
]

_FIXED_RELS = [
    ("conversation_participant", "conversation_id", "conversation", "conversation_id", False),
    ("conversation_participant", "participant_id", "participant", "participant_id", False),
    ("message", "conversation_id", "conversation", "conversation_id", False),
    ("message", "sender", "participant", "participant_id", False),
    ("fact", "message_id", "message", "message_id", True),
    ("entity", "participant_id", "participant", "participant_id", True),
    ("entity_link", "from_entity_key", "entity", "entity_key", False),
    ("entity_link", "to_entity_key", "entity", "entity_key", False),
]


def _unique(base, taken):
    name = base
    i = 2
    while name in taken:
        name = "%s_%d" % (base, i)
        i += 1
    taken.add(name)
    return name


def model_conversations(conversations, facts, *, reserved=(), repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)

    source_ids = sorted({c.source_id for c in conversations})

    # conversation, participant, conversation_participant, message rows
    conv_rows = []
    part_order = []
    part_occ = {}
    cp_rows = []
    msg_rows = []
    msg_by_id = {}

    def meet(pid, display, email, handle):
        if pid not in part_occ:
            part_order.append(pid)
            part_occ[pid] = []
        part_occ[pid].append((display, email, handle))

    for c in conversations:
        conv_rows.append([_cell(c.conversation_id), _cell(c.source_id), _cell(c.medium),
                          _cell(c.title), _cell(c.started_at)])
        pairs = []
        for p in c.participants:
            meet(p.participant_id, p.display_name, p.email, p.handle)
            if p.participant_id not in pairs:
                pairs.append(p.participant_id)
        own = set(pairs)
        for m in c.messages:
            msg_rows.append([_cell(m.message_id), _cell(c.conversation_id), _cell(m.sender),
                             _cell(m.sent_at), _cell(m.start_seconds), _cell(m.end_seconds),
                             _cell(m.reply_to), _cell(m.location), _cell(m.text)])
            if m.message_id not in msg_by_id:
                msg_by_id[m.message_id] = m
            if m.sender not in own:
                if m.sender not in part_occ:
                    meet(m.sender, m.sender, None, None)
                if m.sender not in pairs:
                    pairs.append(m.sender)
        for pid in pairs:
            cp_rows.append([_cell(c.conversation_id), _cell(pid)])

    part_rows = []
    for pid in part_order:
        occ = part_occ[pid]
        email = next((o[1] for o in occ if o[1] is not None), None)
        handle = next((o[2] for o in occ if o[2] is not None), None)
        display = next((o[0] for o in occ if o[0] != pid and o[0] != email), occ[0][0])
        part_rows.append([_cell(pid), _cell(display), _cell(email), _cell(handle)])

    # fact rows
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
                          _cell(ev.source_id), _cell(mid), _cell(ev.quote), _cell(ev.confidence)])

    # entities
    keys = {}
    entities = []  # (key, type, name, first fact, message_id)

    def entity_key(etype, name, f, mid):
        ident = (etype, name.casefold())
        if ident not in keys:
            keys[ident] = len(entities) + 1
            entities.append((keys[ident], etype, name, f, mid))
        return keys[ident]

    link_rows = []
    seen_links = set()
    for f, mid in facts:
        k = entity_key(f.entity_type, f.entity_name, f, mid)
        if f.kind == "relationship":
            t = entity_key(f.target_type, f.target_name, f, mid)
            link = (k, f.relation, t)
            if link not in seen_links:
                seen_links.add(link)
                link_rows.append([str(k), _cell(f.relation), str(t)])

    display_names = {}
    for row in part_rows:
        display_names.setdefault(row[1].casefold(), []).append(row[0])

    entity_rows = []
    for k, etype, name, _f, _m in entities:
        pid = None
        if etype == "person":
            matches = display_names.get(name.casefold(), [])
            if len(matches) == 1:
                pid = matches[0]
        entity_rows.append([str(k), _cell(etype), _cell(name), pid])

    # logical model: fixed part
    entity_types = []
    for name, pk, fields in _FIXED_TYPES:
        entity_types.append(fp.EntityType(
            name=name, description=None, primary_key=list(pk),
            fields=[fp.Field(name=fn, type=ft, nullable=fnull, description=None,
                             accepted_values=list(acc) if acc is not None else None)
                    for fn, ft, fnull, acc in fields],
            source_ids=list(source_ids)))
    relationships = [
        fp.Relationship(name="%s_%s" % (fe, ff), from_entity=fe, from_fields=[ff],
                        to_entity=te, to_fields=[tf], nullable=nl)
        for fe, ff, te, tf, nl in _FIXED_RELS
    ]

    def location_of(f, mid):
        m = msg_by_id.get(mid)
        if m is not None:
            return m.location
        loc = f.evidence.location
        return "chars %s-%s" % (loc.start, loc.end)

    def prov(table, key, field, f, mid):
        ev = f.evidence
        return rl.ProvenanceRow(entity=table, entity_key=str(key), field=field,
                                source_id=ev.source_id, location=location_of(f, mid),
                                quote=ev.quote, confidence=ev.confidence)

    batches = []
    fixed_rows = [conv_rows, part_rows, cp_rows, msg_rows, fact_rows, entity_rows, link_rows]
    for et, rows in zip(entity_types, fixed_rows):
        batches.append(rl.RowBatch(entity=et.name, columns=[fl.name for fl in et.fields],
                                   types=[fl.type for fl in et.fields], rows=rows, provenance=[]))

    # typed tables
    type_order = []
    for _k, etype, _n, _f, _m in entities:
        if etype not in type_order:
            type_order.append(etype)

    taken = set(FIXED) | set(reserved)
    for etype in type_order:
        tname = _unique(table_name(etype), taken)
        field_names = {"entity_key", "name"}
        attrs = []  # (attribute, field name)
        values = {}  # (key, attribute) -> (fact, mid)
        for f, mid in facts:
            if f.entity_type == etype and f.kind == "attribute":
                if f.attribute not in [a for a, _ in attrs]:
                    attrs.append((f.attribute, _unique(table_name(f.attribute), field_names)))
                k = keys[(etype, f.entity_name.casefold())]
                values.setdefault((k, f.attribute), (f, mid))
        fields = [fp.Field(name="entity_key", type="bigint", nullable=False, description=None,
                           accepted_values=None),
                  fp.Field(name="name", type="string", nullable=False, description=None,
                           accepted_values=None)]
        fields += [fp.Field(name=fn, type="string", nullable=True, description=None,
                            accepted_values=None) for _a, fn in attrs]
        entity_types.append(fp.EntityType(name=tname, description=None,
                                          primary_key=["entity_key"], fields=fields))
        relationships.append(fp.Relationship(
            name="%s_entity_key" % tname, from_entity=tname, from_fields=["entity_key"],
            to_entity="entity", to_fields=["entity_key"], nullable=False))
        rows = []
        provenance = []
        for k, et2, name, f0, m0 in entities:
            if et2 != etype:
                continue
            row = [str(k), name]
            provenance.append(prov(tname, k, "name", f0, m0))
            for attr, fn in attrs:
                got = values.get((k, attr))
                v = _cell(got[0].value) if got is not None else None
                row.append(v)
                if v is not None:
                    provenance.append(prov(tname, k, fn, got[0], got[1]))
            rows.append(row)
        batches.append(rl.RowBatch(entity=tname, columns=[fl.name for fl in fields],
                                   types=[fl.type for fl in fields], rows=rows,
                                   provenance=provenance))

    model = fp.LogicalModel(entity_types=entity_types, relationships=relationships)
    return model, batches
