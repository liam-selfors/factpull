"""Conversation Modeler: turns conversations and their facts into queryable tables."""

import importlib.util
import os
import re
import sys

FIXED = ("conversation", "participant", "conversation_participant", "message", "fact", "entity", "entity_link")


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == path:
            return existing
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


def model_conversations(conversations, facts, *, reserved=(), current=None, repo_root="."):
    fpr = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)
    Field = fpr.Field
    EntityType = fpr.EntityType
    Relationship = fpr.Relationship
    ProvenanceRow = rl.ProvenanceRow
    RowBatch = rl.RowBatch

    source_ids = sorted({c.source_id for c in conversations})

    def F(name, type_, null=False, accepted=None):
        return Field(name=name, type=type_, nullable=null, description=None, accepted_values=accepted)

    fixed_fields = {
        "conversation": [
            F("conversation_id", "string"), F("source_id", "string"),
            F("medium", "string", accepted=["email", "chat", "meeting", "document"]),
            F("title", "string", True), F("started_at", "timestamp_tz", True)],
        "participant": [
            F("participant_id", "string"), F("display_name", "string"),
            F("email", "string", True), F("handle", "string", True)],
        "conversation_participant": [F("conversation_id", "string"), F("participant_id", "string")],
        "message": [
            F("message_id", "string"), F("conversation_id", "string"), F("sender", "string"),
            F("sent_at", "timestamp_tz", True), F("start_seconds", "decimal(12,3)", True),
            F("end_seconds", "decimal(12,3)", True), F("reply_to", "string", True),
            F("location", "string", True), F("text", "string")],
        "fact": [
            F("fact_id", "string"), F("kind", "string"), F("entity_type", "string"),
            F("entity_name", "string"), F("attribute", "string", True), F("value", "string", True),
            F("value_type", "string", True), F("relation", "string", True),
            F("target_type", "string", True), F("target_name", "string", True),
            F("source_id", "string"), F("message_id", "string", True), F("quote", "string"),
            F("confidence", "decimal(4,3)")],
        "entity": [
            F("entity_key", "bigint"), F("entity_type", "string"), F("name", "string"),
            F("participant_id", "string", True)],
        "entity_link": [F("from_entity_key", "bigint"), F("relation", "string"), F("to_entity_key", "bigint")],
    }
    keys = {
        "conversation": ["conversation_id"],
        "participant": ["participant_id"],
        "conversation_participant": ["conversation_id", "participant_id"],
        "message": ["message_id"],
        "fact": ["fact_id"],
        "entity": ["entity_key"],
        "entity_link": ["from_entity_key", "relation", "to_entity_key"],
    }
    entity_types = [
        EntityType(name=n, description=None, primary_key=list(keys[n]), fields=fixed_fields[n],
                   source_ids=list(source_ids))
        for n in FIXED
    ]

    def rel(from_entity, field, to_entity, to_field):
        nullable = next(f.nullable for f in fixed_fields[from_entity] if f.name == field)
        return Relationship(name=from_entity + "_" + field, from_entity=from_entity, from_fields=[field],
                            to_entity=to_entity, to_fields=[to_field], nullable=nullable)

    relationships = [
        rel("conversation_participant", "conversation_id", "conversation", "conversation_id"),
        rel("conversation_participant", "participant_id", "participant", "participant_id"),
        rel("message", "conversation_id", "conversation", "conversation_id"),
        rel("message", "sender", "participant", "participant_id"),
        rel("fact", "message_id", "message", "message_id"),
        rel("entity", "participant_id", "participant", "participant_id"),
        rel("entity_link", "from_entity_key", "entity", "entity_key"),
        rel("entity_link", "to_entity_key", "entity", "entity_key"),
    ]

    # conversation rows
    conv_rows = [[_cell(c.conversation_id), _cell(c.source_id), _cell(c.medium), _cell(c.title),
                  _cell(c.started_at)] for c in conversations]

    # participants, pairs, messages
    p_order = []
    p_names = {}
    p_email = {}
    p_handle = {}
    pairs = []
    pair_seen = set()
    msg_rows = []
    messages = {}

    def meet(pid, name, email, handle):
        if pid not in p_names:
            p_order.append(pid)
            p_names[pid] = []
            p_email[pid] = None
            p_handle[pid] = None
        p_names[pid].append(name)
        if p_email[pid] is None:
            p_email[pid] = email
        if p_handle[pid] is None:
            p_handle[pid] = handle

    def pair(cid, pid):
        if (cid, pid) not in pair_seen:
            pair_seen.add((cid, pid))
            pairs.append([_cell(cid), _cell(pid)])

    for c in conversations:
        own = set()
        for p in c.participants:
            meet(p.participant_id, p.display_name, p.email, p.handle)
            own.add(p.participant_id)
            pair(c.conversation_id, p.participant_id)
        for m in c.messages:
            if m.sender not in own:
                if m.sender not in p_names:
                    meet(m.sender, m.sender, None, None)
                pair(c.conversation_id, m.sender)
            msg_rows.append([_cell(m.message_id), _cell(c.conversation_id), _cell(m.sender),
                             _cell(m.sent_at), _cell(m.start_seconds), _cell(m.end_seconds),
                             _cell(m.reply_to), _cell(m.location), _cell(m.text)])
            messages.setdefault(m.message_id, (m, c))

    display = {}
    for pid in p_order:
        email = p_email[pid]
        chosen = next((n for n in p_names[pid] if n != pid and n != email), p_names[pid][0])
        display[pid] = chosen
    part_rows = [[_cell(pid), _cell(display[pid]), _cell(p_email[pid]), _cell(p_handle[pid])]
                 for pid in p_order]

    # facts
    fact_rows = []
    fact_seen = set()
    for fact, mid in facts:
        fid = fpr.fact_id(fact)
        if fid in fact_seen:
            continue
        fact_seen.add(fid)
        ev = _g(fact, "evidence")
        fact_rows.append([
            _cell(fid), _cell(_g(fact, "kind")), _cell(_g(fact, "entity_type")),
            _cell(_g(fact, "entity_name")), _cell(_g(fact, "attribute")), _cell(_g(fact, "value")),
            _cell(_g(fact, "value_type")), _cell(_g(fact, "relation")), _cell(_g(fact, "target_type")),
            _cell(_g(fact, "target_name")), _cell(_g(ev, "source_id")), _cell(mid),
            _cell(_g(ev, "quote")), _cell(_g(ev, "confidence"))])

    # entities
    ent_keys = {}
    ents = []  # (key, type, name, first fact index)
    fact_ent = []

    def entity(t, name, i):
        k = (t, name.casefold())
        if k not in ent_keys:
            ent_keys[k] = len(ents) + 1
            ents.append((ent_keys[k], t, name, i))
        return ent_keys[k]

    links = []
    link_seen = set()
    for i, (fact, _mid) in enumerate(facts):
        ek = entity(_g(fact, "entity_type"), _g(fact, "entity_name"), i)
        fact_ent.append(ek)
        if _g(fact, "kind") == "relationship":
            tk = entity(_g(fact, "target_type"), _g(fact, "target_name"), i)
            link = (ek, _g(fact, "relation"), tk)
            if link not in link_seen:
                link_seen.add(link)
                links.append([str(ek), _cell(link[1]), str(tk)])

    ent_rows = []
    for key, t, name, _i in ents:
        pid = None
        if t == "person":
            matches = [p for p in p_order if display[p] is not None and str(display[p]).casefold() == name.casefold()]
            if len(matches) == 1:
                pid = matches[0]
        ent_rows.append([str(key), _cell(t), _cell(name), _cell(pid)])

    batches_rows = {
        "conversation": conv_rows, "participant": part_rows, "conversation_participant": pairs,
        "message": msg_rows, "fact": fact_rows, "entity": ent_rows, "entity_link": links,
    }
    batches = []
    for et in entity_types:
        batches.append(RowBatch(entity=et.name, columns=[f.name for f in et.fields],
                                types=[f.type for f in et.fields], rows=batches_rows[et.name],
                                provenance=[]))

    # helpers for cells
    def said_key(i):
        fact, mid = facts[i]
        t = None
        if mid is not None and mid in messages:
            m, c = messages[mid]
            t = m.sent_at
            if t is None:
                t = c.started_at
        start = _g(_g(_g(fact, "evidence"), "location"), "start")
        return ((0, "") if t is None else (1, t), -1 if start is None else start, i)

    def last(idxs):
        return max(idxs, key=said_key)

    def entry_of(i):
        return current[i]

    def correction_of(i):
        e = current[i] if current is not None else None
        if e is None or len(e) < 4:
            return None
        return e[3]

    def own_value(i):
        corr = correction_of(i)
        if corr is not None:
            v = _g(corr, "value")
            return None if v is None else str(v)
        return _cell(_g(facts[i][0], "value"))

    def location(i):
        fact, mid = facts[i]
        if mid is not None and mid in messages:
            return messages[mid][0].location
        loc = _g(_g(fact, "evidence"), "location")
        return "chars %s-%s" % (_g(loc, "start"), _g(loc, "end"))

    def prov_of(i):
        ev = _g(facts[i][0], "evidence")
        return (_g(ev, "source_id"), location(i), _g(ev, "quote"), _g(ev, "confidence"))

    def prov_with_correction(i):
        sid, loc, quote, conf = prov_of(i)
        corr = correction_of(i)
        if corr is not None:
            loc = "%s; corrected %s by %s at %s" % (loc, _g(corr, "correction_id"), _g(corr, "actor"),
                                                    _g(corr, "at"))
        return (sid, loc, quote, conf)

    dd = {}

    def cell_value(idxs):
        """Return (value, provenance tuple or None)."""
        li = last(idxs)
        if current is None:
            v = own_value(li)
            return v, (prov_of(li) if v is not None else None)
        entry = entry_of(li)
        if entry is None:
            return None, ("", "", "no claim", 0.0)
        claim_key, current_value, resolution = entry[0], entry[1], entry[2]
        if current_value is None:
            return None, ("", "", "no current value for claim %s" % claim_key, 0.0)
        if resolution is not None:
            actor = _g(resolution, "actor")
            note = _g(resolution, "note")
            quote = actor if note is None else "%s: %s" % (actor, note)
            return current_value, ("factpull resolve", _g(resolution, "at"), quote, 1.0)
        if not dd:
            dd["canonical"] = _load("discrepancy-detector", repo_root).canonical
            dd["normalize"] = _load("fact-ledger", repo_root).normalize
        canonical, normalize = dd["canonical"], dd["normalize"]
        target = canonical(normalize(current_value))
        same = [j for j in range(len(facts))
                if current[j] is not None and current[j][0] == claim_key
                and canonical(normalize(own_value(j))) == target]
        if same:
            j = last(same)
            return own_value(j), prov_with_correction(j)
        return current_value, prov_with_correction(li)

    # typed tables
    taken = set()
    type_order = []
    for _key, t, _name, _i in ents:
        if t not in type_order:
            type_order.append(t)

    for t in type_order:
        base = table_name(t)
        tname = base
        n = 2
        while tname in FIXED or tname in reserved or tname in taken:
            tname = "%s_%d" % (base, n)
            n += 1
        taken.add(tname)

        attrs = []
        for fact, _mid in facts:
            a = _g(fact, "attribute")
            if _g(fact, "entity_type") == t and a is not None and a not in attrs:
                attrs.append(a)
        field_names = ["entity_key", "name"]
        for a in attrs:
            fb = table_name(a)
            fn = fb
            n = 2
            while fn in field_names:
                fn = "%s_%d" % (fb, n)
                n += 1
            field_names.append(fn)
        fields = [F("entity_key", "bigint"), F("name", "string")] + [
            F(fn, "string", True) for fn in field_names[2:]]
        entity_types.append(EntityType(name=tname, description=None, primary_key=["entity_key"],
                                       fields=fields, source_ids=list(source_ids)))
        relationships.append(Relationship(name=tname + "_entity_key", from_entity=tname,
                                          from_fields=["entity_key"], to_entity="entity",
                                          to_fields=["entity_key"], nullable=False))

        rows = []
        prov = []
        for key, et, name, first in ents:
            if et != t:
                continue
            ks = str(key)
            row = [ks, _cell(name)]
            sid, loc, quote, conf = prov_of(first)
            prov.append(ProvenanceRow(entity=tname, entity_key=ks, field="name", source_id=sid,
                                      location=loc, quote=quote, confidence=conf))
            for a, fn in zip(attrs, field_names[2:]):
                idxs = [i for i, (fact, _mid) in enumerate(facts)
                        if fact_ent[i] == key and _g(fact, "attribute") == a]
                if not idxs:
                    row.append(None)
                    continue
                v, p = cell_value(idxs)
                row.append(v)
                if p is not None:
                    prov.append(ProvenanceRow(entity=tname, entity_key=ks, field=fn, source_id=p[0],
                                              location=p[1], quote=p[2], confidence=p[3]))
            rows.append(row)
        batches.append(RowBatch(entity=tname, columns=list(field_names), types=[f.type for f in fields],
                                rows=rows, provenance=prov))

    model = fpr.LogicalModel(entity_types=entity_types, relationships=relationships)
    return model, batches
