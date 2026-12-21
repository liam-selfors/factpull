"""Conversation Modeler: turns conversations and their facts into tables."""

import importlib.util
import os
import re
import sys

FIXED = ("conversation", "participant", "conversation_participant", "message",
         "fact", "entity", "entity_link")


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) \
            and os.path.realpath(mod.__file__) == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _g(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _cell(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def table_name(text):
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if not s:
        return "unnamed"
    if s[0].isdigit():
        s = "t_" + s
    return s


_FIXED_FIELDS = {
    "conversation": [
        ("conversation_id", "string", False), ("source_id", "string", False),
        ("medium", "string", False), ("title", "string", True),
        ("started_at", "timestamp_tz", True)],
    "participant": [
        ("participant_id", "string", False), ("display_name", "string", False),
        ("email", "string", True), ("handle", "string", True)],
    "conversation_participant": [
        ("conversation_id", "string", False), ("participant_id", "string", False)],
    "message": [
        ("message_id", "string", False), ("conversation_id", "string", False),
        ("sender", "string", False), ("sent_at", "timestamp_tz", True),
        ("start_seconds", "decimal(12,3)", True), ("end_seconds", "decimal(12,3)", True),
        ("reply_to", "string", True), ("location", "string", True),
        ("text", "string", False)],
    "fact": [
        ("fact_id", "string", False), ("kind", "string", False),
        ("entity_type", "string", False), ("entity_name", "string", False),
        ("attribute", "string", True), ("value", "string", True),
        ("value_type", "string", True), ("relation", "string", True),
        ("target_type", "string", True), ("target_name", "string", True),
        ("source_id", "string", False), ("message_id", "string", True),
        ("quote", "string", False), ("confidence", "decimal(4,3)", False)],
    "entity": [
        ("entity_key", "bigint", False), ("entity_type", "string", False),
        ("name", "string", False), ("participant_id", "string", True)],
    "entity_link": [
        ("from_entity_key", "bigint", False), ("relation", "string", False),
        ("to_entity_key", "bigint", False)],
}

_FIXED_KEYS = {
    "conversation": ["conversation_id"],
    "participant": ["participant_id"],
    "conversation_participant": ["conversation_id", "participant_id"],
    "message": ["message_id"],
    "fact": ["fact_id"],
    "entity": ["entity_key"],
    "entity_link": ["from_entity_key", "relation", "to_entity_key"],
}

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


def model_conversations(conversations, facts, *, reserved=(), repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)

    source_ids = sorted({c.source_id for c in conversations})

    # Conversation, participant, pair and message rows.
    conv_rows = []
    part_order = []
    part_names = {}
    part_email = {}
    part_handle = {}
    pairs = []
    pair_seen = set()
    msg_rows = []
    msg_loc = {}

    def meet(pid, name, email, handle):
        if pid not in part_names:
            part_order.append(pid)
            part_names[pid] = []
            part_email[pid] = None
            part_handle[pid] = None
        part_names[pid].append(name)
        if part_email[pid] is None:
            part_email[pid] = email
        if part_handle[pid] is None:
            part_handle[pid] = handle

    def pair(cid, pid):
        if (cid, pid) not in pair_seen:
            pair_seen.add((cid, pid))
            pairs.append([cid, pid])

    for c in conversations:
        cid = c.conversation_id
        conv_rows.append([_cell(cid), _cell(c.source_id), _cell(c.medium),
                          _cell(c.title), _cell(c.started_at)])
        own = set()
        for p in c.participants:
            pid = p.participant_id
            own.add(pid)
            meet(pid, p.display_name, p.email, p.handle)
            pair(cid, pid)
        for m in c.messages:
            sender = m.sender
            if sender not in own:
                if sender not in part_names:
                    meet(sender, sender, None, None)
                pair(cid, sender)
            msg_loc[m.message_id] = m.location
            msg_rows.append([_cell(m.message_id), _cell(cid), _cell(sender),
                             _cell(m.sent_at), _cell(m.start_seconds),
                             _cell(m.end_seconds), _cell(m.reply_to),
                             _cell(m.location), _cell(m.text)])

    part_rows = []
    for pid in part_order:
        email = part_email[pid]
        names = part_names[pid]
        display = next((n for n in names if n != pid and n != email), names[0])
        part_rows.append([_cell(pid), _cell(display), _cell(email),
                          _cell(part_handle[pid])])

    # Fact rows.
    fact_rows = []
    fact_seen = set()
    for f, mid in facts:
        fid = fp.fact_id(f)
        if fid in fact_seen:
            continue
        fact_seen.add(fid)
        ev = _g(f, "evidence")
        fact_rows.append([
            _cell(fid), _cell(_g(f, "kind")), _cell(_g(f, "entity_type")),
            _cell(_g(f, "entity_name")), _cell(_g(f, "attribute")),
            _cell(_g(f, "value")), _cell(_g(f, "value_type")),
            _cell(_g(f, "relation")), _cell(_g(f, "target_type")),
            _cell(_g(f, "target_name")), _cell(_g(ev, "source_id")),
            _cell(mid), _cell(_g(ev, "quote")), _cell(_g(ev, "confidence"))])

    # Entities.
    keys = {}
    entities = []  # (key, type, name, first fact, message id)

    def entity(etype, name, f, mid):
        k = (etype, name.casefold())
        if k not in keys:
            keys[k] = len(entities) + 1
            entities.append((keys[k], etype, name, f, mid))
        return keys[k]

    links = []
    link_seen = set()
    for f, mid in facts:
        a = entity(_g(f, "entity_type"), _g(f, "entity_name"), f, mid)
        if _g(f, "kind") == "relationship":
            b = entity(_g(f, "target_type"), _g(f, "target_name"), f, mid)
            link = (a, _g(f, "relation"), b)
            if link not in link_seen:
                link_seen.add(link)
                links.append([str(a), _cell(link[1]), str(b)])

    entity_rows = []
    for key, etype, name, _f, _m in entities:
        pid = None
        if etype == "person":
            matches = [r[0] for r in part_rows
                       if r[1].casefold() == name.casefold()]
            if len(matches) == 1:
                pid = matches[0]
        entity_rows.append([str(key), _cell(etype), _cell(name), pid])

    # Model.
    def field(name, ftype, nullable, accepted=None):
        return fp.Field(name=name, type=ftype, nullable=nullable,
                        description=None, accepted_values=accepted)

    entity_types = []
    for ename in FIXED:
        fields = [field(n, t, nl, ["email", "chat", "meeting", "document"]
                        if (ename, n) == ("conversation", "medium") else None)
                  for n, t, nl in _FIXED_FIELDS[ename]]
        entity_types.append(fp.EntityType(
            name=ename, description=None, primary_key=list(_FIXED_KEYS[ename]),
            fields=fields, source_ids=list(source_ids)))

    relationships = [
        fp.Relationship(name=f"{fe}_{ff}", from_entity=fe, from_fields=[ff],
                        to_entity=te, to_fields=[tf], nullable=nl)
        for fe, ff, te, tf, nl in _FIXED_RELS]

    batches = []
    fixed_rows = {
        "conversation": conv_rows, "participant": part_rows,
        "conversation_participant": pairs, "message": msg_rows,
        "fact": fact_rows, "entity": entity_rows, "entity_link": links,
    }
    for et in entity_types:
        batches.append(rl.RowBatch(
            entity=et.name, columns=[fd.name for fd in et.fields],
            types=[fd.type for fd in et.fields], rows=fixed_rows[et.name],
            provenance=[]))

    # Typed tables.
    def location(f, mid):
        if mid is not None:
            return msg_loc.get(mid)
        loc = _g(_g(f, "evidence"), "location")
        return f"chars {_g(loc, 'start')}-{_g(loc, 'end')}"

    def prov(table, key, fname, f, mid):
        ev = _g(f, "evidence")
        return rl.ProvenanceRow(
            entity=table, entity_key=str(key), field=fname,
            source_id=_g(ev, "source_id"), location=location(f, mid),
            quote=_g(ev, "quote"), confidence=_g(ev, "confidence"))

    taken = set(FIXED) | set(reserved)
    type_order = []
    for _k, etype, _n, _f, _m in entities:
        if etype not in type_order:
            type_order.append(etype)

    for etype in type_order:
        tname = table_name(etype)
        if tname in taken:
            n = 2
            while f"{tname}_{n}" in taken:
                n += 1
            tname = f"{tname}_{n}"
        taken.add(tname)

        attr_fields = {}
        field_names = {"entity_key", "name"}
        cells = {}
        for f, mid in facts:
            if _g(f, "kind") != "attribute" or _g(f, "entity_type") != etype:
                continue
            attr = _g(f, "attribute")
            if attr not in attr_fields:
                fname = table_name(attr)
                if fname in field_names:
                    n = 2
                    while f"{fname}_{n}" in field_names:
                        n += 1
                    fname = f"{fname}_{n}"
                field_names.add(fname)
                attr_fields[attr] = fname
            ck = (keys[(etype, _g(f, "entity_name").casefold())], attr)
            if ck not in cells:
                cells[ck] = (f, mid)

        fields = [field("entity_key", "bigint", False), field("name", "string", False)]
        fields += [field(fn, "string", True) for fn in attr_fields.values()]
        entity_types.append(fp.EntityType(
            name=tname, description=None, primary_key=["entity_key"],
            fields=fields, source_ids=list(source_ids)))
        relationships.append(fp.Relationship(
            name=f"{tname}_entity_key", from_entity=tname,
            from_fields=["entity_key"], to_entity="entity",
            to_fields=["entity_key"], nullable=False))

        rows = []
        provenance = []
        for key, et, name, ff, fmid in entities:
            if et != etype:
                continue
            row = [str(key), _cell(name)]
            provenance.append(prov(tname, key, "name", ff, fmid))
            for attr, fname in attr_fields.items():
                hit = cells.get((key, attr))
                value = _cell(_g(hit[0], "value")) if hit else None
                row.append(value)
                if value is not None:
                    provenance.append(prov(tname, key, fname, hit[0], hit[1]))
            rows.append(row)

        batches.append(rl.RowBatch(
            entity=tname, columns=[fd.name for fd in fields],
            types=[fd.type for fd in fields], rows=rows,
            provenance=provenance))

    model = fp.LogicalModel(entity_types=entity_types, relationships=relationships)
    return model, batches
