"""Conversation Modeler: turns conversations and their facts into queryable tables."""

import importlib.util
import os
import re
import sys

FIXED = (
    "conversation",
    "participant",
    "conversation_participant",
    "message",
    "fact",
    "entity",
    "entity_link",
)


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


def table_name(text):
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if s and s[0].isdigit():
        s = "t_" + s
    return s or "unnamed"


def _text(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _unique(base, used):
    name = base
    n = 2
    while name in used:
        name = "%s_%d" % (base, n)
        n += 1
    used.add(name)
    return name


def model_conversations(conversations, facts, *, reserved=(), repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)

    def F(name, typ, nullable=False, accepted_values=None):
        return fp.Field(name=name, type=typ, nullable=nullable,
                        accepted_values=accepted_values)

    source_ids = sorted({c.source_id for c in conversations})

    # ---- conversation tables ----
    conv_rows = []
    part_order = []
    part_info = {}
    cp_rows = []
    msg_rows = []
    msg_by_id = {}

    def meet(pid, dn, email, handle):
        info = part_info.get(pid)
        if info is None:
            info = {"dns": [], "email": None, "handle": None}
            part_info[pid] = info
            part_order.append(pid)
        info["dns"].append(dn)
        if info["email"] is None:
            info["email"] = email
        if info["handle"] is None:
            info["handle"] = handle

    for c in conversations:
        conv_rows.append([_text(c.conversation_id), _text(c.source_id), _text(c.medium),
                          _text(c.title), _text(c.started_at)])
        pairs = []
        members = set()
        for p in c.participants:
            meet(p.participant_id, p.display_name, p.email, p.handle)
            if p.participant_id not in members:
                members.add(p.participant_id)
                pairs.append(p.participant_id)
        for m in c.messages:
            msg_rows.append([_text(m.message_id), _text(c.conversation_id), _text(m.sender),
                             _text(m.sent_at), _text(m.start_seconds), _text(m.end_seconds),
                             _text(m.reply_to), _text(m.location), _text(m.text)])
            msg_by_id.setdefault(m.message_id, m)
            if m.sender not in members:
                meet(m.sender, m.sender, None, None)
                members.add(m.sender)
                pairs.append(m.sender)
        for pid in pairs:
            cp_rows.append([_text(c.conversation_id), _text(pid)])

    part_rows = []
    for pid in part_order:
        info = part_info[pid]
        dn = info["dns"][0]
        for cand in info["dns"]:
            if cand != pid and cand != info["email"]:
                dn = cand
                break
        part_rows.append([_text(pid), _text(dn), _text(info["email"]), _text(info["handle"])])

    # ---- facts ----
    fact_rows = []
    seen_ids = set()
    for f, mid in facts:
        fid = fp.fact_id(f)
        if fid in seen_ids:
            continue
        seen_ids.add(fid)
        ev = f.evidence
        fact_rows.append([fid, f.kind, f.entity_type, f.entity_name, f.attribute,
                          _text(f.value), f.value_type, f.relation, f.target_type,
                          f.target_name, ev.source_id, mid, ev.quote, str(ev.confidence)])

    # ---- entities ----
    entities = {}
    ent_order = []

    def entity(typ, name, f, mid):
        k = (typ, name.casefold())
        e = entities.get(k)
        if e is None:
            e = {"key": len(ent_order) + 1, "type": typ, "name": name, "fact": f, "mid": mid}
            entities[k] = e
            ent_order.append(e)
        return e

    link_rows = []
    seen_links = set()
    first_value = {}
    for f, mid in facts:
        own = entity(f.entity_type, f.entity_name, f, mid)
        if f.kind == "relationship":
            tgt = entity(f.target_type, f.target_name, f, mid)
            link = (own["key"], f.relation, tgt["key"])
            if link not in seen_links:
                seen_links.add(link)
                link_rows.append([str(own["key"]), f.relation, str(tgt["key"])])
        if f.attribute is not None:
            first_value.setdefault((own["key"], f.attribute), (f, mid))

    dn_count = {}
    for row in part_rows:
        cf = row[1].casefold()
        dn_count.setdefault(cf, []).append(row[0])

    ent_rows = []
    for e in ent_order:
        pid = None
        if e["type"] == "person":
            matches = dn_count.get(e["name"].casefold(), [])
            if len(matches) == 1:
                pid = matches[0]
        ent_rows.append([str(e["key"]), e["type"], e["name"], pid])

    # ---- fixed model ----
    fixed_types = [
        ("conversation", ["conversation_id"], [
            F("conversation_id", "string"), F("source_id", "string"),
            F("medium", "string", accepted_values=["email", "chat", "meeting"]),
            F("title", "string", True), F("started_at", "timestamp_tz", True)], conv_rows),
        ("participant", ["participant_id"], [
            F("participant_id", "string"), F("display_name", "string"),
            F("email", "string", True), F("handle", "string", True)], part_rows),
        ("conversation_participant", ["conversation_id", "participant_id"], [
            F("conversation_id", "string"), F("participant_id", "string")], cp_rows),
        ("message", ["message_id"], [
            F("message_id", "string"), F("conversation_id", "string"), F("sender", "string"),
            F("sent_at", "timestamp_tz", True), F("start_seconds", "decimal(12,3)", True),
            F("end_seconds", "decimal(12,3)", True), F("reply_to", "string", True),
            F("location", "string", True), F("text", "string")], msg_rows),
        ("fact", ["fact_id"], [
            F("fact_id", "string"), F("kind", "string"), F("entity_type", "string"),
            F("entity_name", "string"), F("attribute", "string", True),
            F("value", "string", True), F("value_type", "string", True),
            F("relation", "string", True), F("target_type", "string", True),
            F("target_name", "string", True), F("source_id", "string"),
            F("message_id", "string", True), F("quote", "string"),
            F("confidence", "decimal(4,3)")], fact_rows),
        ("entity", ["entity_key"], [
            F("entity_key", "bigint"), F("entity_type", "string"), F("name", "string"),
            F("participant_id", "string", True)], ent_rows),
        ("entity_link", ["from_entity_key", "relation", "to_entity_key"], [
            F("from_entity_key", "bigint"), F("relation", "string"),
            F("to_entity_key", "bigint")], link_rows),
    ]

    def R(frm, field, to, to_field, nullable=False):
        return fp.Relationship(name="%s_%s" % (frm, field), from_entity=frm,
                               from_fields=[field], to_entity=to, to_fields=[to_field],
                               nullable=nullable)

    entity_types = []
    batches = []
    for name, pk, fields, rows in fixed_types:
        entity_types.append(fp.EntityType(name=name, description=None, primary_key=pk,
                                          fields=fields, source_ids=list(source_ids)))
        batches.append(rl.RowBatch(entity=name, columns=[x.name for x in fields],
                                   types=[x.type for x in fields], rows=rows, provenance=[]))

    relationships = [
        R("conversation_participant", "conversation_id", "conversation", "conversation_id"),
        R("conversation_participant", "participant_id", "participant", "participant_id"),
        R("message", "conversation_id", "conversation", "conversation_id"),
        R("message", "sender", "participant", "participant_id"),
        R("fact", "message_id", "message", "message_id", True),
        R("entity", "participant_id", "participant", "participant_id", True),
        R("entity_link", "from_entity_key", "entity", "entity_key"),
        R("entity_link", "to_entity_key", "entity", "entity_key"),
    ]

    # ---- typed tables ----
    def location(f, mid):
        m = msg_by_id.get(mid)
        if m is not None:
            return m.location
        loc = f.evidence.location
        return "chars %s-%s" % (loc.start, loc.end)

    def prov(table, key, field, f, mid):
        ev = f.evidence
        return rl.ProvenanceRow(entity=table, entity_key=str(key), field=field,
                                source_id=ev.source_id, location=location(f, mid),
                                quote=ev.quote, confidence=ev.confidence)

    used_tables = set(FIXED) | set(reserved)
    type_order = []
    for e in ent_order:
        if e["type"] not in type_order:
            type_order.append(e["type"])

    for typ in type_order:
        tname = _unique(table_name(typ), used_tables)
        attrs = []
        for f, _mid in facts:
            if f.entity_type == typ and f.attribute is not None and f.attribute not in attrs:
                attrs.append(f.attribute)
        used_fields = {"entity_key", "name"}
        attr_fields = [_unique(table_name(a), used_fields) for a in attrs]
        fields = [F("entity_key", "bigint"), F("name", "string")]
        fields += [F(n, "string", True) for n in attr_fields]
        entity_types.append(fp.EntityType(name=tname, description=None,
                                          primary_key=["entity_key"], fields=fields))
        relationships.append(R(tname, "entity_key", "entity", "entity_key"))
        rows = []
        provenance = []
        for e in ent_order:
            if e["type"] != typ:
                continue
            key = e["key"]
            row = [str(key), e["name"]]
            provenance.append(prov(tname, key, "name", e["fact"], e["mid"]))
            for a, fname in zip(attrs, attr_fields):
                hit = first_value.get((key, a))
                cell = None
                if hit is not None:
                    cell = _text(hit[0].value)
                    if cell is not None:
                        provenance.append(prov(tname, key, fname, hit[0], hit[1]))
                row.append(cell)
            rows.append(row)
        batches.append(rl.RowBatch(entity=tname, columns=[x.name for x in fields],
                                   types=[x.type for x in fields], rows=rows,
                                   provenance=provenance))

    model = fp.LogicalModel(entity_types=entity_types, relationships=relationships)
    return model, batches
