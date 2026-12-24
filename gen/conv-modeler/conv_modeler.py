"""Conversation Modeler: turns conversations and their facts into queryable tables."""

import importlib.util
import os
import re
import sys

FIXED = ("conversation", "participant", "conversation_participant", "message", "fact", "entity", "entity_link")


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        here = os.path.dirname(os.path.abspath(__file__))
        while os.path.basename(here) != "gen" and os.path.dirname(here) != here:
            here = os.path.dirname(here)
        base = os.path.join(os.path.dirname(here), "gen", slug)
    path = os.path.join(base, name + ".py")
    mod = sys.modules.get(name)
    mod_file = getattr(mod, "__file__", None)
    if mod_file and os.path.realpath(mod_file) == os.path.realpath(path):
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def table_name(text):
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if s[:1].isdigit():
        s = "t_" + s
    return s or "unnamed"


def _cell(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def model_conversations(conversations, facts, *, reserved=(), current=None, repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    fl = _load("fact-ledger", repo_root)

    Field = fp.Field
    EntityType = fp.EntityType
    Relationship = fp.Relationship
    RowBatch = rl.RowBatch
    ProvenanceRow = rl.ProvenanceRow

    source_ids = sorted({c.source_id for c in conversations})

    def F(name, type_, nullable=False, accepted=None):
        return Field(name=name, type=type_, nullable=nullable, description=None, accepted_values=accepted)

    def ET(name, pk, fields):
        return EntityType(name=name, description=None, primary_key=list(pk), fields=fields,
                          source_ids=list(source_ids))

    entity_types = [
        ET("conversation", ["conversation_id"], [
            F("conversation_id", "string"),
            F("source_id", "string"),
            F("medium", "string", False, ["email", "chat", "meeting", "document"]),
            F("title", "string", True),
            F("started_at", "timestamp_tz", True),
        ]),
        ET("participant", ["participant_id"], [
            F("participant_id", "string"),
            F("display_name", "string"),
            F("email", "string", True),
            F("handle", "string", True),
        ]),
        ET("conversation_participant", ["conversation_id", "participant_id"], [
            F("conversation_id", "string"),
            F("participant_id", "string"),
        ]),
        ET("message", ["message_id"], [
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
        ET("fact", ["fact_id"], [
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
        ET("entity", ["entity_key"], [
            F("entity_key", "bigint"),
            F("entity_type", "string"),
            F("name", "string"),
            F("participant_id", "string", True),
        ]),
        ET("entity_link", ["from_entity_key", "relation", "to_entity_key"], [
            F("from_entity_key", "bigint"),
            F("relation", "string"),
            F("to_entity_key", "bigint"),
        ]),
    ]

    def R(from_entity, from_field, to_entity, to_field, nullable):
        return Relationship(name=from_entity + "_" + from_field, from_entity=from_entity,
                            from_fields=[from_field], to_entity=to_entity, to_fields=[to_field],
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

    # Conversations, participants, messages.
    conv_rows = []
    parts = {}
    pairs = []
    pair_seen = set()
    msg_rows = []
    msg_index = {}

    def meet(pid, name, email, handle):
        p = parts.setdefault(pid, {"names": [], "email": None, "handle": None})
        p["names"].append(name)
        if p["email"] is None:
            p["email"] = email
        if p["handle"] is None:
            p["handle"] = handle

    def add_pair(cid, pid):
        if (cid, pid) not in pair_seen:
            pair_seen.add((cid, pid))
            pairs.append([cid, pid])

    for c in conversations:
        cid = c.conversation_id
        conv_rows.append([_cell(cid), _cell(c.source_id), _cell(c.medium), _cell(c.title),
                          _cell(c.started_at)])
        own = set()
        for p in c.participants:
            meet(p.participant_id, p.display_name, p.email, p.handle)
            own.add(p.participant_id)
            add_pair(cid, p.participant_id)
        for m in c.messages:
            msg_rows.append([_cell(m.message_id), _cell(cid), _cell(m.sender), _cell(m.sent_at),
                             _cell(m.start_seconds), _cell(m.end_seconds), _cell(m.reply_to),
                             _cell(m.location), _cell(m.text)])
            msg_index.setdefault(m.message_id, (m, c))
            if m.sender not in own:
                if m.sender not in parts:
                    meet(m.sender, m.sender, None, None)
                add_pair(cid, m.sender)

    part_rows = []
    by_display = {}
    for pid, p in parts.items():
        display = next((n for n in p["names"] if n != pid and n != p["email"]), p["names"][0])
        part_rows.append([_cell(pid), _cell(display), _cell(p["email"]), _cell(p["handle"])])
        by_display.setdefault(display.casefold(), []).append(pid)

    # Facts.
    fact_rows = []
    fact_seen = set()
    entities = {}  # (type, casefolded name) -> [key, type, name, first fact index]
    entity_order = []
    links = []
    link_seen = set()
    cells = {}  # (entity key, attribute) -> [fact indices]
    type_attrs = {}  # entity type -> [attributes]

    def entity(etype, name, i):
        k = (etype, name.casefold())
        if k not in entities:
            entities[k] = [len(entities) + 1, etype, name, i]
            entity_order.append(entities[k])
        return entities[k][0]

    for i, (f, mid) in enumerate(facts):
        ev = _get(f, "evidence")
        fid = fp.fact_id(f)
        if fid not in fact_seen:
            fact_seen.add(fid)
            fact_rows.append([
                _cell(fid), _cell(_get(f, "kind")), _cell(_get(f, "entity_type")),
                _cell(_get(f, "entity_name")), _cell(_get(f, "attribute")), _cell(_get(f, "value")),
                _cell(_get(f, "value_type")), _cell(_get(f, "relation")), _cell(_get(f, "target_type")),
                _cell(_get(f, "target_name")), _cell(_get(ev, "source_id")), _cell(mid),
                _cell(_get(ev, "quote")), _cell(_get(ev, "confidence")),
            ])
        etype = _get(f, "entity_type")
        key = entity(etype, _get(f, "entity_name"), i)
        if _get(f, "kind") == "relationship":
            tkey = entity(_get(f, "target_type"), _get(f, "target_name"), i)
            link = (key, _get(f, "relation"), tkey)
            if link not in link_seen:
                link_seen.add(link)
                links.append([str(key), _cell(link[1]), str(tkey)])
        attr = _get(f, "attribute")
        if attr is not None:
            attrs = type_attrs.setdefault(etype, [])
            if attr not in attrs:
                attrs.append(attr)
            cells.setdefault((key, attr), []).append(i)

    entity_rows = []
    for key, etype, name, _first in entity_order:
        pid = None
        if etype == "person":
            match = by_display.get(name.casefold(), [])
            if len(match) == 1:
                pid = match[0]
        entity_rows.append([str(key), _cell(etype), _cell(name), pid])

    # Fact helpers.
    def said_time(i):
        hit = msg_index.get(facts[i][1])
        if hit is None:
            return None
        m, c = hit
        return m.sent_at if m.sent_at is not None else c.started_at

    def start_of(i):
        loc = _get(_get(facts[i][0], "evidence"), "location")
        s = _get(loc, "start")
        return -1 if s is None else s

    def said_key(i):
        t = said_time(i)
        return (t is not None, t if t is not None else "", start_of(i), i)

    def said_last(indices):
        return max(indices, key=said_key)

    def own_value(i):
        return _cell(_get(facts[i][0], "value"))

    def prov(table, key, field, i):
        f, mid = facts[i]
        ev = _get(f, "evidence")
        hit = msg_index.get(mid)
        if hit is not None:
            location = hit[0].location
        else:
            loc = _get(ev, "location")
            location = "chars %s-%s" % (_get(loc, "start"), _get(loc, "end"))
        return ProvenanceRow(entity=table, entity_key=str(key), field=field,
                             source_id=_get(ev, "source_id"), location=location,
                             quote=_get(ev, "quote"), confidence=_get(ev, "confidence"))

    claim_facts = {}
    if current is not None:
        for j, entry in enumerate(current):
            if entry is not None:
                claim_facts.setdefault(entry[0], []).append(j)

    def fill(table, key, field, indices):
        last = said_last(indices)
        if current is None:
            value = own_value(last)
            return value, (prov(table, key, field, last) if value is not None else None)
        entry = current[last]
        if entry is None or entry[1] is None:
            quote = "no claim" if entry is None else "no current value for claim %s" % entry[0]
            return None, ProvenanceRow(entity=table, entity_key=str(key), field=field, source_id="",
                                       location="", quote=quote, confidence=0.0)
        claim_key, current_value, resolution = entry[0], entry[1], entry[2]
        if resolution is not None:
            actor = _get(resolution, "actor")
            note = _get(resolution, "note")
            quote = actor if note is None else "%s: %s" % (actor, note)
            return current_value, ProvenanceRow(entity=table, entity_key=str(key), field=field,
                                                source_id="factpull resolve",
                                                location=_get(resolution, "at"), quote=quote,
                                                confidence=1.0)
        matching = [j for j in claim_facts[claim_key]
                    if dd.canonical(fl.normalize(own_value(j))) == current_value]
        if matching:
            j = said_last(matching)
            return own_value(j), prov(table, key, field, j)
        return current_value, prov(table, key, field, last)

    # Typed tables.
    typed_order = []
    for _key, etype, _name, _first in entity_order:
        if etype not in typed_order:
            typed_order.append(etype)

    taken = set()
    typed_types = []
    typed_batches = []
    typed_rels = []
    for etype in typed_order:
        base = table_name(etype)
        tname = base
        n = 2
        while tname in FIXED or tname in reserved or tname in taken:
            tname = "%s_%d" % (base, n)
            n += 1
        taken.add(tname)
        fields = [F("entity_key", "bigint"), F("name", "string")]
        names = {"entity_key", "name"}
        attr_fields = []
        for attr in type_attrs.get(etype, []):
            fbase = table_name(attr)
            fname = fbase
            n = 2
            while fname in names:
                fname = "%s_%d" % (fbase, n)
                n += 1
            names.add(fname)
            fields.append(F(fname, "string", True))
            attr_fields.append((attr, fname))
        typed_types.append(ET(tname, ["entity_key"], fields))
        typed_rels.append(R(tname, "entity_key", "entity", "entity_key", False))

        rows = []
        provenance = []
        for key, et, name, first in entity_order:
            if et != etype:
                continue
            row = [str(key), _cell(name)]
            provenance.append(prov(tname, key, "name", first))
            for attr, fname in attr_fields:
                indices = cells.get((key, attr))
                if indices is None:
                    row.append(None)
                    continue
                value, p = fill(tname, key, fname, indices)
                row.append(value)
                if p is not None:
                    provenance.append(p)
            rows.append(row)
        typed_batches.append((tname, fields, rows, provenance))

    model = fp.LogicalModel(entity_types=entity_types + typed_types,
                            relationships=relationships + typed_rels)

    fixed_rows = [conv_rows, part_rows, pairs, msg_rows, fact_rows, entity_rows, links]
    batches = []
    for et, rows in zip(entity_types, fixed_rows):
        batches.append(RowBatch(entity=et.name, columns=[f.name for f in et.fields],
                                types=[f.type for f in et.fields], rows=rows, provenance=[]))
    for tname, fields, rows, provenance in typed_batches:
        batches.append(RowBatch(entity=tname, columns=[f.name for f in fields],
                                types=[f.type for f in fields], rows=rows, provenance=provenance))
    return model, batches
