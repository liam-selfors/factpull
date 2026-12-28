"""Conversation Modeler: turns conversations and their facts into queryable tables."""

import importlib.util
import os
import re
import sys

FIXED = ("conversation", "participant", "conversation_participant", "message", "fact", "entity", "entity_link")


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _txt(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def table_name(text):
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if s and s[0].isdigit():
        s = "t_" + s
    return s or "unnamed"


def model_conversations(conversations, facts, *, reserved=(), current=None, repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)
    facts = list(facts)
    source_ids = sorted({c.source_id for c in conversations})

    def field(name, typ, nullable=False, accepted=None):
        return fp.Field(name=name, type=typ, nullable=nullable, description=None, accepted_values=accepted)

    def entity_type(name, pk, fields):
        return fp.EntityType(name=name, description=None, primary_key=list(pk), fields=fields,
                             source_ids=list(source_ids))

    def rel(from_entity, from_field, to_entity, to_field, nullable):
        return fp.Relationship(name=from_entity + "_" + from_field, from_entity=from_entity,
                               from_fields=[from_field], to_entity=to_entity, to_fields=[to_field],
                               nullable=nullable)

    entity_types = [
        entity_type("conversation", ["conversation_id"], [
            field("conversation_id", "string"),
            field("source_id", "string"),
            field("medium", "string", accepted=["email", "chat", "meeting", "document"]),
            field("title", "string", True),
            field("started_at", "timestamp_tz", True),
        ]),
        entity_type("participant", ["participant_id"], [
            field("participant_id", "string"),
            field("display_name", "string"),
            field("email", "string", True),
            field("handle", "string", True),
        ]),
        entity_type("conversation_participant", ["conversation_id", "participant_id"], [
            field("conversation_id", "string"),
            field("participant_id", "string"),
        ]),
        entity_type("message", ["message_id"], [
            field("message_id", "string"),
            field("conversation_id", "string"),
            field("sender", "string"),
            field("sent_at", "timestamp_tz", True),
            field("start_seconds", "decimal(12,3)", True),
            field("end_seconds", "decimal(12,3)", True),
            field("reply_to", "string", True),
            field("location", "string", True),
            field("text", "string"),
        ]),
        entity_type("fact", ["fact_id"], [
            field("fact_id", "string"),
            field("kind", "string"),
            field("entity_type", "string"),
            field("entity_name", "string"),
            field("attribute", "string", True),
            field("value", "string", True),
            field("value_type", "string", True),
            field("relation", "string", True),
            field("target_type", "string", True),
            field("target_name", "string", True),
            field("source_id", "string"),
            field("message_id", "string", True),
            field("quote", "string"),
            field("confidence", "decimal(4,3)"),
        ]),
        entity_type("entity", ["entity_key"], [
            field("entity_key", "bigint"),
            field("entity_type", "string"),
            field("name", "string"),
            field("participant_id", "string", True),
        ]),
        entity_type("entity_link", ["from_entity_key", "relation", "to_entity_key"], [
            field("from_entity_key", "bigint"),
            field("relation", "string"),
            field("to_entity_key", "bigint"),
        ]),
    ]
    relationships = [
        rel("conversation_participant", "conversation_id", "conversation", "conversation_id", False),
        rel("conversation_participant", "participant_id", "participant", "participant_id", False),
        rel("message", "conversation_id", "conversation", "conversation_id", False),
        rel("message", "sender", "participant", "participant_id", False),
        rel("fact", "message_id", "message", "message_id", True),
        rel("entity", "participant_id", "participant", "participant_id", True),
        rel("entity_link", "from_entity_key", "entity", "entity_key", False),
        rel("entity_link", "to_entity_key", "entity", "entity_key", False),
    ]

    # Conversations, participants, messages
    conv_rows = []
    msg_rows = []
    cp_rows = []
    cp_seen = set()
    part_order = []
    part_info = {}
    msg_map = {}

    def meet(pid, display_name, email, handle):
        info = part_info.get(pid)
        if info is None:
            info = part_info[pid] = [[], None, None]
            part_order.append(pid)
        info[0].append(display_name)
        if info[1] is None:
            info[1] = email
        if info[2] is None:
            info[2] = handle

    def pair(cid, pid):
        if (cid, pid) not in cp_seen:
            cp_seen.add((cid, pid))
            cp_rows.append([_txt(cid), _txt(pid)])

    for c in conversations:
        conv_rows.append([_txt(c.conversation_id), _txt(c.source_id), _txt(c.medium), _txt(c.title),
                          _txt(c.started_at)])
        members = set()
        for p in c.participants:
            meet(p.participant_id, p.display_name, p.email, p.handle)
            members.add(p.participant_id)
            pair(c.conversation_id, p.participant_id)
        for m in c.messages:
            msg_map.setdefault(m.message_id, (m, c))
            msg_rows.append([_txt(m.message_id), _txt(c.conversation_id), _txt(m.sender), _txt(m.sent_at),
                             _txt(m.start_seconds), _txt(m.end_seconds), _txt(m.reply_to), _txt(m.location),
                             _txt(m.text)])
            if m.sender not in members:
                members.add(m.sender)
                if m.sender not in part_info:
                    meet(m.sender, m.sender, None, None)
                pair(c.conversation_id, m.sender)

    part_rows = []
    display = {}
    for pid in part_order:
        names, email, handle = part_info[pid]
        dn = next((n for n in names if n != pid and n != email), names[0])
        display[pid] = dn
        part_rows.append([_txt(pid), _txt(dn), _txt(email), _txt(handle)])

    # Facts
    fact_rows = []
    fid_seen = set()
    for f, mid in facts:
        fid = fp.fact_id(f)
        if fid in fid_seen:
            continue
        fid_seen.add(fid)
        ev = _get(f, "evidence")
        fact_rows.append([
            _txt(fid), _txt(_get(f, "kind")), _txt(_get(f, "entity_type")), _txt(_get(f, "entity_name")),
            _txt(_get(f, "attribute")), _txt(_get(f, "value")), _txt(_get(f, "value_type")),
            _txt(_get(f, "relation")), _txt(_get(f, "target_type")), _txt(_get(f, "target_name")),
            _txt(_get(ev, "source_id")), _txt(mid), _txt(_get(ev, "quote")), _txt(_get(ev, "confidence")),
        ])

    # Entities and links
    ent_keys = {}
    ent_list = []
    ent_first = {}
    own_key = []
    link_rows = []
    link_seen = set()

    def entity(etype, name, i):
        k = (etype, name.casefold())
        if k not in ent_keys:
            key = len(ent_list) + 1
            ent_keys[k] = key
            ent_list.append((key, etype, name))
            ent_first[key] = i
        return ent_keys[k]

    for i, (f, _mid) in enumerate(facts):
        a = entity(_get(f, "entity_type"), _get(f, "entity_name"), i)
        own_key.append(a)
        if _get(f, "kind") == "relationship":
            b = entity(_get(f, "target_type"), _get(f, "target_name"), i)
            lk = (a, _get(f, "relation"), b)
            if lk not in link_seen:
                link_seen.add(lk)
                link_rows.append([str(a), _txt(lk[1]), str(b)])

    ent_rows = []
    for key, etype, name in ent_list:
        pid = None
        if etype == "person":
            hits = [p for p in part_order if _txt(display[p]).casefold() == name.casefold()]
            if len(hits) == 1:
                pid = hits[0]
        ent_rows.append([str(key), _txt(etype), _txt(name), _txt(pid)])

    # Cell machinery
    def said(i):
        hit = msg_map.get(facts[i][1])
        if hit is None:
            return None
        m, c = hit
        return m.sent_at if m.sent_at is not None else c.started_at

    def start_of(i):
        s = _get(_get(_get(facts[i][0], "evidence"), "location"), "start")
        return -1 if s is None else s

    def order(i):
        t = said(i)
        return ((0,) if t is None else (1, t), start_of(i), i)

    entries = []
    if current is not None:
        dd = _load("discrepancy-detector", repo_root)
        fl = _load("fact-ledger", repo_root)
        for e in current:
            if e is None:
                entries.append(None)
            else:
                e = list(e)
                entries.append(e + [None] * (4 - len(e)))

        def canon(text):
            return dd.canonical(fl.normalize(text))

    def correction(i):
        return entries[i][3] if current is not None and entries[i] is not None else None

    def own(i):
        corr = correction(i)
        if corr is not None:
            return _txt(_get(corr, "value"))
        return _txt(_get(facts[i][0], "value"))

    def fact_prov(table, key, fname, i, with_correction):
        f, mid = facts[i]
        ev = _get(f, "evidence")
        loc = _get(ev, "location")
        hit = msg_map.get(mid)
        if hit is not None:
            location = hit[0].location
        else:
            location = "chars %s-%s" % (_get(loc, "start"), _get(loc, "end"))
        if with_correction:
            corr = correction(i)
            if corr is not None:
                cid, actor, at = _get(corr, "correction_id"), _get(corr, "actor"), _get(corr, "at")
                if _get(corr, "added"):
                    location = "%s; entered by %s at %s (%s)" % (location, actor, at, cid)
                else:
                    location = "%s; corrected %s by %s at %s" % (location, cid, actor, at)
        return rl.ProvenanceRow(entity=table, entity_key=str(key), field=fname,
                                source_id=_get(ev, "source_id"), location=location,
                                quote=_get(ev, "quote"), confidence=_get(ev, "confidence"))

    def cell(table, key, fname, idx):
        i = max(idx, key=order)
        if current is None:
            value = own(i)
            return value, (fact_prov(table, key, fname, i, False) if value is not None else None)
        e = entries[i]
        if e is None or e[1] is None:
            quote = "no claim" if e is None else "no current value for claim %s" % e[0]
            return None, rl.ProvenanceRow(entity=table, entity_key=str(key), field=fname, source_id="",
                                          location="", quote=quote, confidence=0.0)
        ck, cv, res, _corr = e
        if res is not None:
            actor, note = _get(res, "actor"), _get(res, "note")
            quote = actor if note is None else "%s: %s" % (actor, note)
            return cv, rl.ProvenanceRow(entity=table, entity_key=str(key), field=fname,
                                        source_id="factpull resolve", location=_get(res, "at"),
                                        quote=quote, confidence=1.0)
        target = canon(cv)
        cands = [j for j in range(len(facts))
                 if entries[j] is not None and entries[j][0] == ck and canon(own(j)) == target]
        if cands:
            j = max(cands, key=lambda j: (not _get(correction(j), "added"), order(j)))
            value = own(j)
            return value, (fact_prov(table, key, fname, j, True) if value is not None else None)
        return cv, fact_prov(table, key, fname, i, True)

    # Typed tables
    cells = {}
    for i, (f, _mid) in enumerate(facts):
        attr = _get(f, "attribute")
        if attr is not None:
            cells.setdefault((own_key[i], attr), []).append(i)

    taken = set(FIXED) | set(reserved)
    type_order = []
    for _key, etype, _name in ent_list:
        if etype not in type_order:
            type_order.append(etype)

    typed_batches = []
    for etype in type_order:
        base = table_name(etype)
        tname = base
        n = 1
        while tname in taken:
            n += 1
            tname = "%s_%d" % (base, n)
        taken.add(tname)
        attrs = []
        for f, _mid in facts:
            attr = _get(f, "attribute")
            if _get(f, "entity_type") == etype and attr is not None and attr not in attrs:
                attrs.append(attr)
        fnames = ["entity_key", "name"]
        afields = []
        for attr in attrs:
            fbase = table_name(attr)
            fname = fbase
            n = 1
            while fname in fnames:
                n += 1
                fname = "%s_%d" % (fbase, n)
            fnames.append(fname)
            afields.append((attr, fname))
        fields = [field("entity_key", "bigint"), field("name", "string")]
        fields += [field(fname, "string", True) for _attr, fname in afields]
        entity_types.append(entity_type(tname, ["entity_key"], fields))
        relationships.append(rel(tname, "entity_key", "entity", "entity_key", False))

        rows = []
        prov = []
        for key, et, name in ent_list:
            if et != etype:
                continue
            row = [str(key), _txt(name)]
            prov.append(fact_prov(tname, key, "name", ent_first[key], False))
            for attr, fname in afields:
                idx = cells.get((key, attr))
                if not idx:
                    row.append(None)
                    continue
                value, p = cell(tname, key, fname, idx)
                row.append(value)
                if p is not None:
                    prov.append(p)
            rows.append(row)
        typed_batches.append((tname, fields, rows, prov))

    fixed_rows = [conv_rows, part_rows, cp_rows, msg_rows, fact_rows, ent_rows, link_rows]
    batches = []
    for et, rows in zip(entity_types[:len(FIXED)], fixed_rows):
        batches.append(rl.RowBatch(entity=et.name, columns=[x.name for x in et.fields],
                                   types=[x.type for x in et.fields], rows=rows, provenance=[]))
    for tname, fields, rows, prov in typed_batches:
        batches.append(rl.RowBatch(entity=tname, columns=[x.name for x in fields],
                                   types=[x.type for x in fields], rows=rows, provenance=prov))

    model = fp.LogicalModel(entity_types=entity_types, relationships=relationships)
    return model, batches
