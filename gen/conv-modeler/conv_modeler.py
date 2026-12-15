"""Conversation Modeler: turns conversations and their facts into queryable tables."""

import importlib.util
import os
import re
import sys

FIXED = ("conversation", "participant", "conversation_participant", "message",
         "fact", "entity", "entity_link")


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, modname, repo_root):
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, modname + ".py"))
    existing = sys.modules.get(modname)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def table_name(text):
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if not s:
        return "unnamed"
    if s[0].isdigit():
        return "t_" + s
    return s


def _cell(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _unique(base, taken):
    candidate = base
    n = 2
    while candidate in taken:
        candidate = "%s_%d" % (base, n)
        n += 1
    return candidate


def model_conversations(conversations, facts, *, reserved=(), repo_root="."):
    fpr = _load("fp-records", "fp_records", repo_root)
    rl = _load("record-loader", "record_loader", repo_root)
    Field = fpr.Field
    EntityType = fpr.EntityType
    Relationship = fpr.Relationship

    source_ids = sorted({getattr(c, "source_id") for c in conversations})

    def F(name, typ, null=False, accepted=None):
        return Field(name=name, type=typ, nullable=null, accepted_values=accepted)

    fixed_specs = [
        ("conversation", ["conversation_id"], [
            F("conversation_id", "string"),
            F("source_id", "string"),
            F("medium", "string", accepted=["email", "chat", "meeting", "document"]),
            F("title", "string", True),
            F("started_at", "timestamp_tz", True),
        ]),
        ("participant", ["participant_id"], [
            F("participant_id", "string"),
            F("display_name", "string"),
            F("email", "string", True),
            F("handle", "string", True),
        ]),
        ("conversation_participant", ["conversation_id", "participant_id"], [
            F("conversation_id", "string"),
            F("participant_id", "string"),
        ]),
        ("message", ["message_id"], [
            F("message_id", "string"),
            F("conversation_id", "string"),
            F("sender", "string"),
            F("sent_at", "timestamp_tz", True),
            F("start_seconds", "decimal(12,3)", True),
            F("end_seconds", "decimal(12,3)", True),
            F("reply_to", "string", True),
            F("location", "string", True),
            F("text", "string"),
        ]),
        ("fact", ["fact_id"], [
            F("fact_id", "string"),
            F("kind", "string"),
            F("entity_type", "string"),
            F("entity_name", "string"),
            F("attribute", "string", True),
            F("value", "string", True),
            F("value_type", "string", True),
            F("relation", "string", True),
            F("target_type", "string", True),
            F("target_name", "string", True),
            F("source_id", "string"),
            F("message_id", "string", True),
            F("quote", "string"),
            F("confidence", "decimal(4,3)"),
        ]),
        ("entity", ["entity_key"], [
            F("entity_key", "bigint"),
            F("entity_type", "string"),
            F("name", "string"),
            F("participant_id", "string", True),
        ]),
        ("entity_link", ["from_entity_key", "relation", "to_entity_key"], [
            F("from_entity_key", "bigint"),
            F("relation", "string"),
            F("to_entity_key", "bigint"),
        ]),
    ]
    entity_types = [
        EntityType(name=name, description=None, primary_key=list(pk),
                   fields=fields, source_ids=list(source_ids))
        for name, pk, fields in fixed_specs
    ]

    def R(from_entity, from_field, to_entity, to_field, nullable):
        return Relationship(name="%s_%s" % (from_entity, from_field),
                            from_entity=from_entity, from_fields=[from_field],
                            to_entity=to_entity, to_fields=[to_field],
                            nullable=nullable)

    relationships = [
        R("conversation_participant", "conversation_id", "conversation", "conversation_id", False),
        R("conversation_participant", "participant_id", "participant", "participant_id", False),
        R("message", "conversation_id", "conversation", "conversation_id", False),
        R("message", "sender", "participant", "participant_id", False),
        R("fact", "message_id", "message", "message_id", True),
        R("entity", "participant_id", "participant", "participant_id", True),
        R("entity_link", "from_entity_key", "entity", "entity_key", False),
        R("entity_link", "to_entity_key", "entity", "entity_key", False),
    ]

    # --- conversation, participant, conversation_participant, message rows ---
    conv_rows = []
    part_order = []
    part_info = {}
    pair_rows = []
    pair_seen = set()
    msg_rows = []
    msg_location = {}

    def meet(pid, display, email, handle):
        if pid not in part_info:
            part_order.append(pid)
            part_info[pid] = {"displays": [], "email": None, "handle": None}
        info = part_info[pid]
        info["displays"].append(display)
        if info["email"] is None:
            info["email"] = email
        if info["handle"] is None:
            info["handle"] = handle

    def pair(cid, pid):
        if (cid, pid) not in pair_seen:
            pair_seen.add((cid, pid))
            pair_rows.append([_cell(cid), _cell(pid)])

    for c in conversations:
        cid = getattr(c, "conversation_id")
        conv_rows.append([_cell(cid), _cell(getattr(c, "source_id")),
                          _cell(getattr(c, "medium")), _cell(getattr(c, "title")),
                          _cell(getattr(c, "started_at"))])
        members = set()
        for p in getattr(c, "participants"):
            pid = getattr(p, "participant_id")
            members.add(pid)
            meet(pid, getattr(p, "display_name"), getattr(p, "email"), getattr(p, "handle"))
            pair(cid, pid)
        for m in getattr(c, "messages"):
            mid = getattr(m, "message_id")
            sender = getattr(m, "sender")
            if sender not in members:
                if sender not in part_info:
                    meet(sender, sender, None, None)
                pair(cid, sender)
            loc = getattr(m, "location")
            msg_location[mid] = loc
            msg_rows.append([_cell(mid), _cell(cid), _cell(sender),
                             _cell(getattr(m, "sent_at")),
                             _cell(getattr(m, "start_seconds")),
                             _cell(getattr(m, "end_seconds")),
                             _cell(getattr(m, "reply_to")),
                             _cell(loc), _cell(getattr(m, "text"))])

    part_rows = []
    for pid in part_order:
        info = part_info[pid]
        display = info["displays"][0]
        for d in info["displays"]:
            if d != pid and d != info["email"]:
                display = d
                break
        part_rows.append([_cell(pid), _cell(display), _cell(info["email"]),
                          _cell(info["handle"])])

    # --- fact rows ---
    fact_rows = []
    fact_seen = set()
    for f, mid in facts:
        fid = fpr.fact_id(f)
        if fid in fact_seen:
            continue
        fact_seen.add(fid)
        ev = _get(f, "evidence")
        fact_rows.append([
            _cell(fid), _cell(_get(f, "kind")), _cell(_get(f, "entity_type")),
            _cell(_get(f, "entity_name")), _cell(_get(f, "attribute")),
            _cell(_get(f, "value")), _cell(_get(f, "value_type")),
            _cell(_get(f, "relation")), _cell(_get(f, "target_type")),
            _cell(_get(f, "target_name")), _cell(_get(ev, "source_id")),
            _cell(mid), _cell(_get(ev, "quote")), _cell(_get(ev, "confidence")),
        ])

    # --- entities and links ---
    entity_keys = {}
    entities = []  # (key, etype, name, first_fact, first_mid)

    def entity(etype, name, f, mid):
        ident = (etype, name.casefold())
        if ident not in entity_keys:
            key = len(entities) + 1
            entity_keys[ident] = key
            entities.append((key, etype, name, f, mid))
        return entity_keys[ident]

    link_rows = []
    link_seen = set()
    for f, mid in facts:
        from_key = entity(_get(f, "entity_type"), _get(f, "entity_name"), f, mid)
        if _get(f, "kind") == "relationship":
            to_key = entity(_get(f, "target_type"), _get(f, "target_name"), f, mid)
            link = (from_key, _get(f, "relation"), to_key)
            if link not in link_seen:
                link_seen.add(link)
                link_rows.append([_cell(from_key), _cell(link[1]), _cell(to_key)])

    entity_rows = []
    for key, etype, name, _f, _mid in entities:
        pid = None
        if etype == "person":
            matches = [r[0] for r in part_rows if r[1].casefold() == name.casefold()]
            if len(matches) == 1:
                pid = matches[0]
        entity_rows.append([_cell(key), _cell(etype), _cell(name), pid])

    batches = [
        rl.RowBatch(entity=et.name,
                    columns=[_get(fl, "name") for fl in et.fields],
                    types=[_get(fl, "type") for fl in et.fields],
                    rows=rows, provenance=[])
        for et, rows in zip(entity_types, [conv_rows, part_rows, pair_rows, msg_rows,
                                           fact_rows, entity_rows, link_rows])
    ]

    # --- typed tables ---
    def provenance_location(f, mid):
        if mid in msg_location:
            return msg_location[mid]
        loc = _get(_get(f, "evidence"), "location")
        return "chars %s-%s" % (_get(loc, "start"), _get(loc, "end"))

    def prov(table, key, field, f, mid):
        ev = _get(f, "evidence")
        return rl.ProvenanceRow(entity=table, entity_key=str(key), field=field,
                                source_id=_get(ev, "source_id"),
                                location=provenance_location(f, mid),
                                quote=_get(ev, "quote"),
                                confidence=_get(ev, "confidence"))

    type_order = []
    for _key, etype, _name, _f, _mid in entities:
        if etype not in type_order:
            type_order.append(etype)

    taken = set(FIXED) | set(reserved)
    for etype in type_order:
        table = _unique(table_name(etype), taken)
        taken.add(table)

        attrs = []
        for f, _mid in facts:
            attr = _get(f, "attribute")
            if _get(f, "entity_type") == etype and attr is not None and attr not in attrs:
                attrs.append(attr)
        field_names = ["entity_key", "name"]
        for attr in attrs:
            field_names.append(_unique(table_name(attr), set(field_names)))

        fields = [Field(name="entity_key", type="bigint", nullable=False),
                  Field(name="name", type="string", nullable=False)]
        fields += [Field(name=n, type="string", nullable=True) for n in field_names[2:]]
        entity_types.append(EntityType(name=table, description=None,
                                       primary_key=["entity_key"], fields=fields))
        relationships.append(Relationship(name="%s_entity_key" % table, from_entity=table,
                                          from_fields=["entity_key"], to_entity="entity",
                                          to_fields=["entity_key"], nullable=False))

        rows = []
        provenance = []
        for key, et, name, first_f, first_mid in entities:
            if et != etype:
                continue
            row = [_cell(key), _cell(name)]
            provenance.append(prov(table, key, "name", first_f, first_mid))
            folded = name.casefold()
            for attr, fname in zip(attrs, field_names[2:]):
                source = None
                for f, mid in facts:
                    if (_get(f, "entity_type") == etype
                            and _get(f, "entity_name").casefold() == folded
                            and _get(f, "attribute") == attr):
                        source = (f, mid)
                        break
                value = None if source is None else _cell(_get(source[0], "value"))
                row.append(value)
                if value is not None:
                    provenance.append(prov(table, key, fname, source[0], source[1]))
            rows.append(row)

        batches.append(rl.RowBatch(entity=table, columns=list(field_names),
                                   types=[_get(fl, "type") for fl in fields],
                                   rows=rows, provenance=provenance))

    model = fpr.LogicalModel(entity_types=entity_types, relationships=relationships)
    return model, batches
