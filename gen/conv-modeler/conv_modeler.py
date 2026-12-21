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
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def table_name(text: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if name[:1].isdigit():
        name = "t_" + name
    return name or "unnamed"


def _text(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _unique(base, used):
    name, i = base, 2
    while name in used:
        name = f"{base}_{i}"
        i += 1
    used.add(name)
    return name


def model_conversations(conversations, facts, *, reserved=(), repo_root="."):
    fpr = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)
    Field, EntityType, Relationship = fpr.Field, fpr.EntityType, fpr.Relationship

    source_ids = sorted({c.source_id for c in conversations})

    def F(name, type_, nullable=False, accepted=None):
        return Field(name=name, type=type_, nullable=nullable, description=None,
                     accepted_values=accepted)

    fixed_fields = [
        ("conversation", ["conversation_id"], [
            F("conversation_id", "string"), F("source_id", "string"),
            F("medium", "string", accepted=["email", "chat", "meeting", "document"]),
            F("title", "string", True), F("started_at", "timestamp_tz", True)]),
        ("participant", ["participant_id"], [
            F("participant_id", "string"), F("display_name", "string"),
            F("email", "string", True), F("handle", "string", True)]),
        ("conversation_participant", ["conversation_id", "participant_id"], [
            F("conversation_id", "string"), F("participant_id", "string")]),
        ("message", ["message_id"], [
            F("message_id", "string"), F("conversation_id", "string"),
            F("sender", "string"), F("sent_at", "timestamp_tz", True),
            F("start_seconds", "decimal(12,3)", True), F("end_seconds", "decimal(12,3)", True),
            F("reply_to", "string", True), F("location", "string", True),
            F("text", "string")]),
        ("fact", ["fact_id"], [
            F("fact_id", "string"), F("kind", "string"), F("entity_type", "string"),
            F("entity_name", "string"), F("attribute", "string", True),
            F("value", "string", True), F("value_type", "string", True),
            F("relation", "string", True), F("target_type", "string", True),
            F("target_name", "string", True), F("source_id", "string"),
            F("message_id", "string", True), F("quote", "string"),
            F("confidence", "decimal(4,3)")]),
        ("entity", ["entity_key"], [
            F("entity_key", "bigint"), F("entity_type", "string"), F("name", "string"),
            F("participant_id", "string", True)]),
        ("entity_link", ["from_entity_key", "relation", "to_entity_key"], [
            F("from_entity_key", "bigint"), F("relation", "string"),
            F("to_entity_key", "bigint")]),
    ]
    entity_types = [EntityType(name=n, description=None, primary_key=pk, fields=fs,
                               source_ids=list(source_ids))
                    for n, pk, fs in fixed_fields]

    def R(from_entity, from_field, to_entity, to_field, nullable):
        return Relationship(name=f"{from_entity}_{from_field}", from_entity=from_entity,
                            from_fields=[from_field], to_entity=to_entity,
                            to_fields=[to_field], nullable=nullable)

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

    # Conversations, participants, messages.
    conv_rows, msg_rows, pair_rows = [], [], []
    parts, part_order, pairs, messages = {}, [], set(), {}

    def meet(pid, dn, email, handle):
        if pid not in parts:
            parts[pid] = {"names": [], "email": None, "handle": None}
            part_order.append(pid)
        rec = parts[pid]
        rec["names"].append(dn)
        if rec["email"] is None:
            rec["email"] = email
        if rec["handle"] is None:
            rec["handle"] = handle

    def pair(cid, pid):
        if (cid, pid) not in pairs:
            pairs.add((cid, pid))
            pair_rows.append([cid, pid])

    for c in conversations:
        conv_rows.append([_text(c.conversation_id), _text(c.source_id), _text(c.medium),
                          _text(c.title), _text(c.started_at)])
        own = set()
        for p in c.participants:
            meet(p.participant_id, p.display_name, p.email, p.handle)
            own.add(p.participant_id)
            pair(c.conversation_id, p.participant_id)
        for m in c.messages:
            messages[m.message_id] = m
            msg_rows.append([_text(m.message_id), _text(c.conversation_id), _text(m.sender),
                             _text(m.sent_at), _text(m.start_seconds), _text(m.end_seconds),
                             _text(m.reply_to), _text(m.location), _text(m.text)])
            if m.sender not in own:
                if m.sender not in parts:
                    meet(m.sender, m.sender, None, None)
                pair(c.conversation_id, m.sender)

    part_rows = []
    for pid in part_order:
        rec = parts[pid]
        names = rec["names"]
        dn = next((n for n in names if n != pid and n != rec["email"]), names[0])
        part_rows.append([pid, dn, rec["email"], rec["handle"]])

    # Facts, entities, links.
    fact_rows, seen_ids = [], set()
    entities, ent_list, first_fact = {}, [], {}
    link_rows, links = [], set()

    def entity(etype, name, item):
        k = (etype, name.casefold())
        if k not in entities:
            key = len(ent_list) + 1
            entities[k] = key
            ent_list.append((key, etype, name))
            first_fact[key] = item
        return entities[k]

    for item in facts:
        f, mid = item
        ev = f.evidence
        fid = fpr.fact_id(f)
        if fid not in seen_ids:
            seen_ids.add(fid)
            fact_rows.append([fid, f.kind, f.entity_type, f.entity_name, f.attribute,
                              _text(f.value), f.value_type, f.relation, f.target_type,
                              f.target_name, ev.source_id, mid, ev.quote, _text(ev.confidence)])
        k1 = entity(f.entity_type, f.entity_name, item)
        if f.kind == "relationship":
            k2 = entity(f.target_type, f.target_name, item)
            if (k1, f.relation, k2) not in links:
                links.add((k1, f.relation, k2))
                link_rows.append([str(k1), f.relation, str(k2)])

    ent_rows = []
    for key, etype, name in ent_list:
        pid = None
        if etype == "person":
            matches = [r[0] for r in part_rows if r[1].casefold() == name.casefold()]
            if len(matches) == 1:
                pid = matches[0]
        ent_rows.append([str(key), etype, name, pid])

    fixed_rows = [conv_rows, part_rows, pair_rows, msg_rows, fact_rows, ent_rows, link_rows]
    batches = [rl.RowBatch(entity=et.name, columns=[x.name for x in et.fields],
                           types=[x.type for x in et.fields], rows=rows, provenance=[])
               for et, rows in zip(entity_types, fixed_rows)]

    # Typed tables.
    def location(item):
        f, mid = item
        if mid is not None:
            return messages[mid].location
        loc = f.evidence.location
        return f"chars {loc.start}-{loc.end}"

    def prov(table, key, field, item):
        ev = item[0].evidence
        return rl.ProvenanceRow(entity=table, entity_key=str(key), field=field,
                                source_id=ev.source_id, location=location(item),
                                quote=ev.quote, confidence=ev.confidence)

    type_order = []
    for _, etype, _ in ent_list:
        if etype not in type_order:
            type_order.append(etype)

    used_tables = set(FIXED) | set(reserved)
    typed_relationships = []
    for etype in type_order:
        table = _unique(table_name(etype), used_tables)
        attrs, cells = [], {}
        for item in facts:
            f = item[0]
            if f.kind == "attribute" and f.entity_type == etype:
                if f.attribute not in attrs:
                    attrs.append(f.attribute)
                key = entities[(etype, f.entity_name.casefold())]
                cells.setdefault((key, f.attribute), item)
        used_fields = {"entity_key", "name"}
        attr_fields = [_unique(table_name(a), used_fields) for a in attrs]
        fields = [F("entity_key", "bigint"), F("name", "string")] + \
                 [F(n, "string", True) for n in attr_fields]
        entity_types.append(EntityType(name=table, description=None, primary_key=["entity_key"],
                                       fields=fields, source_ids=list(source_ids)))
        typed_relationships.append(R(table, "entity_key", "entity", "entity_key", False))
        rows, provenance = [], []
        for key, et, name in ent_list:
            if et != etype:
                continue
            row = [str(key), name]
            provenance.append(prov(table, key, "name", first_fact[key]))
            for a, fname in zip(attrs, attr_fields):
                item = cells.get((key, a))
                value = None if item is None else _text(item[0].value)
                row.append(value)
                if value is not None:
                    provenance.append(prov(table, key, fname, item))
            rows.append(row)
        batches.append(rl.RowBatch(entity=table, columns=[x.name for x in fields],
                                   types=[x.type for x in fields], rows=rows,
                                   provenance=provenance))

    model = fpr.LogicalModel(entity_types=entity_types,
                             relationships=relationships + typed_relationships)
    return model, batches
