"""Party Resolver: joins people and companies seen across sources into parties."""

import hashlib
import importlib.util
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

FIXED = ("party", "party_member")
BATCH = 300
MIN_CONFIDENCE = 0.8

MERGE_PROMPT = (
    "Each numbered line is a person or an organization seen in a company's emails, chats, meetings or tables, "
    "with the names and email addresses it was seen under. Group the lines that are the same real-world person, "
    "or the same real-world organization: for example a nickname, a shortened name or a name with a title. "
    "Never group a person with an organization. Leave a line out unless you are sure. "
    "Return each group as its line numbers with your confidence from 0 to 1."
)

MERGE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["groups"],
    "properties": {
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["members", "confidence"],
                "properties": {
                    "members": {"type": "array", "items": {"type": "integer"}},
                    "confidence": {"type": "number"},
                },
            },
        }
    },
}

_PERSON_DROP = {"jr", "sr", "ii", "iii"}
_ORG_SUFFIXES = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "llc",
    "ltd", "limited", "plc", "gmbh", "sa", "ag",
}
_NAME_COLS = ("name", "full_name", "person", "person_name", "contact", "contact_name", "employee")
_ORG_COLS = (
    "company", "company_name", "organization", "organisation", "org", "employer",
    "account", "account_name", "counterparty", "vendor",
)
_PEOPLE_COLS = (
    "originator", "owner", "manager", "assignee", "assigned_to", "rep", "sales_rep",
    "account_manager", "author", "approver", "reviewer", "lead", "sponsor",
)
_ORG_ENTITY_TYPES = ("organization", "organisation", "company")


@dataclass(eq=True)
class PartyBuild:
    model: object
    batches: list
    parties: list


# ---------------------------------------------------------------- loading

def _tool_root():
    return next(d.parent for d in Path(__file__).resolve().parents if d.name == "gen")


def _load(slug, repo_root):
    mod_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(str(_tool_root()), "gen", slug)
    path = os.path.realpath(os.path.join(directory, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


# ---------------------------------------------------------------- keys

def person_key(name):
    if name is None:
        return ""
    text = name.casefold()
    if text.count(",") == 1:
        before, after = text.split(",")
        text = after + " " + before
    text = "".join(c if (c.isalpha() or c.isdigit() or c in " -'") else " " for c in text)
    tokens = [t for t in text.split() if len(t) > 1 and t not in _PERSON_DROP]
    return " ".join(tokens)


def org_key(name):
    if name is None:
        return ""
    text = name.casefold()
    text = "".join(c if (c.isalpha() or c.isdigit()) else " " for c in text)
    tokens = text.split()
    if tokens and tokens[0] == "the":
        tokens = tokens[1:]
    while tokens and tokens[-1] in _ORG_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


# ---------------------------------------------------------------- columns

def _norm_col(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _filled(cell):
    return cell is not None and cell != ""


def column_roles(columns, rows):
    names = [_norm_col(c) for c in columns]

    email = None
    for i, n in enumerate(names):
        if "email" in n and all("@" in r[i] for r in rows if _filled(r[i])):
            email = i
            break

    name = next((i for i, n in enumerate(names) if n in _NAME_COLS), None)
    first = next((i for i, n in enumerate(names) if n == "first_name"), None)
    last = next((i for i, n in enumerate(names) if n == "last_name"), None)
    if first is None or last is None:
        first = last = None
    org = next((i for i, n in enumerate(names) if n in _ORG_COLS), None)

    others = {email, name, first, last, org}
    people = [
        i for i, n in enumerate(names)
        if (n in _PEOPLE_COLS or n.endswith("_by")) and i not in others
    ]
    return {"email": email, "name": name, "first": first, "last": last, "org": org, "people": people}


# ---------------------------------------------------------------- members

def _member(kind, member_kind, member_ref, source_id, name, email):
    return {
        "kind": kind,
        "member_kind": member_kind,
        "member_ref": member_ref,
        "source_id": source_id,
        "name": name,
        "email": email,
    }


def _cell(row, i):
    if i is None:
        return None
    value = row[i]
    return value if _filled(value) else None


def _form_members(participants, entities, tables):
    members = []
    entity_pids = {}
    for p in participants:
        pid = p["participant_id"]
        if pid.startswith("document:") or pid.startswith("audio:"):
            continue
        members.append(_member("person", "participant", pid, None, p["display_name"], p["email"]))
    for e in entities:
        etype = e["entity_type"].casefold()
        if etype == "person":
            kind = "person"
        elif etype in _ORG_ENTITY_TYPES:
            kind = "organization"
        else:
            continue
        entity_pids[len(members)] = e["participant_id"]
        members.append(_member(kind, "entity", e["entity_key"], None, e["name"], None))
    for t in tables:
        entity = t["entity"]
        source_id = t["source_id"]
        columns = t["columns"]
        roles = column_roles(columns, t["rows"])
        for n, row in enumerate(t["rows"], 1):
            email = _cell(row, roles["email"])
            name = _cell(row, roles["name"])
            first = _cell(row, roles["first"])
            last = _cell(row, roles["last"])
            if email is not None or name is not None or (first is not None and last is not None):
                if name is None and first is not None and last is not None:
                    name = first + " " + last
                members.append(_member("person", "table_row", f"{entity}:{n}", source_id, name, email))
            org = _cell(row, roles["org"])
            if org is not None:
                members.append(_member("organization", "table_row", f"{entity}:{n}:org", source_id, org, None))
            for i in roles["people"]:
                value = _cell(row, i)
                if value is None:
                    continue
                ref = f"{entity}:{n}:{columns[i]}"
                if "@" in value:
                    members.append(_member("person", "table_row", ref, source_id, None, value))
                else:
                    members.append(_member("person", "table_row", ref, source_id, value, None))
    return members, entity_pids


# ---------------------------------------------------------------- linking

def _find(parent, i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def _union(parent, a, b):
    ra, rb = _find(parent, a), _find(parent, b)
    if ra != rb:
        parent[max(ra, rb)] = min(ra, rb)


def _groups(parent):
    groups = {}
    for i in range(len(parent)):
        groups.setdefault(_find(parent, i), []).append(i)
    return sorted(groups.values(), key=lambda g: g[0])


def _link(members, entity_pids):
    parent = list(range(len(members)))
    by_email = {}
    by_pkey = {}
    by_okey = {}
    by_pid = {}
    for i, m in enumerate(members):
        if m["member_kind"] == "participant":
            by_pid[m["member_ref"]] = i
        if m["kind"] == "person":
            if m["email"] is not None:
                e = m["email"].casefold()
                if e in by_email:
                    _union(parent, by_email[e], i)
                else:
                    by_email[e] = i
            if not (m["member_kind"] == "participant" and m["name"] == m["email"]):
                k = person_key(m["name"])
                if len(k.split()) >= 2:
                    if k in by_pkey:
                        _union(parent, by_pkey[k], i)
                    else:
                        by_pkey[k] = i
        else:
            k = org_key(m["name"])
            if k:
                if k in by_okey:
                    _union(parent, by_okey[k], i)
                else:
                    by_okey[k] = i
    for i, pid in entity_pids.items():
        j = by_pid.get(pid)
        if j is not None and members[j]["kind"] == members[i]["kind"]:
            _union(parent, i, j)
    return _groups(parent)


# ---------------------------------------------------------------- parties

def _party_name(ms):
    names = [m["name"] for m in ms if m["name"] is not None]
    if not names:
        return next((m["email"] for m in ms if m["email"] is not None), None)
    counts = Counter(names)
    best = names[0]
    for n in names:
        if (counts[n], len(n.split())) > (counts[best], len(best.split())):
            best = n
    return best


def _party_email(ms):
    return next((m["email"] for m in ms if m["email"] is not None), None)


def _member_key(m):
    if m["name"] is None:
        return m["email"].casefold() if m["email"] is not None else ""
    if m["kind"] == "person":
        return person_key(m["name"])
    return org_key(m["name"])


def _hash_id(text):
    return "p" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _merge_with_model(members, groups, model, call, cache_dir):
    parent = list(range(len(groups)))
    for start in range(0, len(groups), BATCH):
        batch = groups[start:start + BATCH]
        lines = []
        for n, g in enumerate(batch, 1):
            ms = [members[i] for i in g]
            names = list(dict.fromkeys(m["name"] for m in ms if m["name"] is not None))
            emails = list(dict.fromkeys(m["email"] for m in ms if m["email"] is not None))
            lines.append(
                f"{n}. {ms[0]['kind']}: {_party_name(ms)} | names: {'; '.join(names)} | emails: {'; '.join(emails)}"
            )
        reply = call(MERGE_PROMPT, "\n".join(lines), MERGE_SCHEMA, model=model, cache_dir=cache_dir)
        used = set()
        for group in _get(reply, "groups"):
            if _get(group, "confidence") < MIN_CONFIDENCE:
                continue
            valid = [x for x in _get(group, "members") if 1 <= x <= len(batch)]
            if not valid:
                continue
            kind = members[batch[valid[0] - 1][0]]["kind"]
            chosen = []
            for x in valid:
                if x in chosen or x in used or members[batch[x - 1][0]]["kind"] != kind:
                    continue
                chosen.append(x)
            if len(chosen) >= 2:
                used.update(chosen)
                for x in chosen[1:]:
                    _union(parent, start + chosen[0] - 1, start + x - 1)
    merged = [sorted(i for gi in pg for i in groups[gi]) for pg in _groups(parent)]
    return sorted(merged, key=lambda g: g[0])


def _build_parties(members, groups):
    infos = []
    for g in groups:
        ms = [members[i] for i in g]
        kind = ms[0]["kind"]
        keys = [k for k in (_member_key(m) for m in ms) if k]
        k = min(keys) if keys else ms[0]["member_ref"]
        infos.append((ms, kind, k, _hash_id(kind + "|" + k)))
    counts = Counter(info[3] for info in infos)
    parties = []
    for ms, kind, k, pid in infos:
        if counts[pid] > 1:
            emails = [m["email"].casefold() for m in ms if m["email"] is not None]
            d = min(emails) if emails else min(m["member_ref"] for m in ms)
            pid = _hash_id(kind + "|" + k + "|" + d)
        parties.append({
            "party_id": pid,
            "kind": kind,
            "name": _party_name(ms),
            "email": _party_email(ms),
            "members": ms,
        })
    return parties


# ---------------------------------------------------------------- tables

def _table_names(reserved):
    used = []
    for base in FIXED:
        name = base
        i = 2
        while name in reserved or name in used:
            name = f"{base}_{i}"
            i += 1
        used.append(name)
    return used


def resolve_parties(participants, entities, tables, *, model=None, call=None, cache_dir=None,
                    reserved=(), repo_root="."):
    fp_records = _load("fp-records", repo_root)
    record_loader = _load("record-loader", repo_root)

    members, entity_pids = _form_members(participants, entities, tables)
    groups = _link(members, entity_pids)

    if model is not None and len(groups) >= 2:
        if call is None:
            call = _load("llm-client", repo_root).call
        groups = _merge_with_model(members, groups, model, call, cache_dir)

    parties = _build_parties(members, groups)

    party_name, member_name = _table_names(reserved)
    source_ids = sorted({m["source_id"] for m in members if m["source_id"] is not None})
    Field = fp_records.Field

    party_fields = [
        Field(name="party_id", type="string", nullable=False),
        Field(name="kind", type="string", nullable=False, accepted_values=["person", "organization"]),
        Field(name="name", type="string", nullable=False),
        Field(name="email", type="string", nullable=True),
        Field(name="members", type="bigint", nullable=False),
    ]
    member_fields = [
        Field(name="member_kind", type="string", nullable=False),
        Field(name="member_ref", type="string", nullable=False),
        Field(name="party_id", type="string", nullable=False),
        Field(name="source_id", type="string", nullable=True),
        Field(name="name", type="string", nullable=True),
        Field(name="email", type="string", nullable=True),
    ]
    logical = fp_records.LogicalModel(
        entity_types=[
            fp_records.EntityType(name=party_name, description=None, primary_key=["party_id"],
                                  fields=party_fields, source_ids=list(source_ids)),
            fp_records.EntityType(name=member_name, description=None, primary_key=["member_kind", "member_ref"],
                                  fields=member_fields, source_ids=list(source_ids)),
        ],
        relationships=[
            fp_records.Relationship(name="party_member_party_id", from_entity=member_name,
                                    from_fields=["party_id"], to_entity=party_name,
                                    to_fields=["party_id"], nullable=False),
        ],
    )

    party_rows = [
        [p["party_id"], p["kind"], p["name"], p["email"], str(len(p["members"]))] for p in parties
    ]
    member_rows = [
        [m["member_kind"], m["member_ref"], p["party_id"], m["source_id"], m["name"], m["email"]]
        for p in parties for m in p["members"]
    ]
    batches = [
        record_loader.RowBatch(entity=party_name, columns=[f.name for f in party_fields],
                               types=[f.type for f in party_fields], rows=party_rows, provenance=[]),
        record_loader.RowBatch(entity=member_name, columns=[f.name for f in member_fields],
                               types=[f.type for f in member_fields], rows=member_rows, provenance=[]),
    ]
    return PartyBuild(model=logical, batches=batches, parties=parties)
