"""Party resolver: links people and companies seen across sources into parties."""

import hashlib
import importlib.util
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass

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


@dataclass(eq=True)
class PartyBuild:
    model: object
    batches: list
    parties: list


# ---------------------------------------------------------------- dependency loading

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
    modname = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, modname + ".py")
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(modname, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


# ---------------------------------------------------------------- keys

_PERSON_DROP = {"jr", "sr", "ii", "iii"}
_ORG_SUFFIXES = {"inc", "incorporated", "corp", "corporation", "co", "company", "llc", "ltd",
                 "limited", "plc", "gmbh", "sa", "ag"}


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
        tokens = tokens[:-1]
    return " ".join(tokens)


# ---------------------------------------------------------------- table columns

_NAME_COLS = {"name", "full_name", "person", "person_name", "contact", "contact_name", "employee"}
_ORG_COLS = {"company", "company_name", "organization", "organisation", "org", "employer", "account",
             "account_name", "counterparty", "vendor"}
_PEOPLE_COLS = {"originator", "owner", "manager", "assignee", "assigned_to", "rep", "sales_rep",
                "account_manager", "author", "approver", "reviewer", "lead", "sponsor"}


def _norm(col):
    return re.sub(r"[^a-z0-9]+", "_", col.lower()).strip("_")


def _first(names, pred):
    for i, n in enumerate(names):
        if pred(i, n):
            return i
    return None


def column_roles(columns, rows):
    names = [_norm(c) for c in columns]

    def is_email(i, n):
        return "email" in n and all("@" in row[i] for row in rows if row[i])

    email = _first(names, is_email)
    name = _first(names, lambda i, n: n in _NAME_COLS)
    first = _first(names, lambda i, n: n == "first_name")
    last = _first(names, lambda i, n: n == "last_name")
    if first is None or last is None:
        first = last = None
    org = _first(names, lambda i, n: n in _ORG_COLS)
    taken = {email, name, first, last, org}
    people = [i for i, n in enumerate(names)
              if (n in _PEOPLE_COLS or n.endswith("_by")) and i not in taken]
    return {"email": email, "name": name, "first": first, "last": last, "org": org, "people": people}


# ---------------------------------------------------------------- members

def _member(kind, member_kind, member_ref, source_id, name, email):
    return {"kind": kind, "member_kind": member_kind, "member_ref": member_ref,
            "source_id": source_id, "name": name, "email": email}


def _cell(row, i):
    if i is None:
        return None
    v = row[i]
    return v if v else None


def _members(participants, entities, tables):
    members = []
    for p in participants:
        pid = p["participant_id"]
        if pid.startswith("document:") or pid.startswith("audio:"):
            continue
        members.append(_member("person", "participant", pid, None, p["display_name"], p["email"]))
    for e in entities:
        t = e["entity_type"].casefold()
        if t == "person":
            members.append(_member("person", "entity", e["entity_key"], None, e["name"], None))
        elif t in ("organization", "organisation", "company"):
            members.append(_member("organization", "entity", e["entity_key"], None, e["name"], None))
    for table in tables:
        entity = table["entity"]
        source_id = table["source_id"]
        columns = table["columns"]
        roles = column_roles(columns, table["rows"])
        for n, row in enumerate(table["rows"], 1):
            email = _cell(row, roles["email"])
            name = _cell(row, roles["name"])
            first = _cell(row, roles["first"])
            last = _cell(row, roles["last"])
            if email or name or (first and last):
                if name is None and first and last:
                    name = first + " " + last
                members.append(_member("person", "table_row", f"{entity}:{n}", source_id, name, email))
            org = _cell(row, roles["org"])
            if org:
                members.append(_member("organization", "table_row", f"{entity}:{n}:org", source_id, org, None))
            for i in roles["people"]:
                v = _cell(row, i)
                if v:
                    ref = f"{entity}:{n}:{columns[i]}"
                    if "@" in v:
                        members.append(_member("person", "table_row", ref, source_id, None, v))
                    else:
                        members.append(_member("person", "table_row", ref, source_id, v, None))
    return members


# ---------------------------------------------------------------- linking

class _UF:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def _groups(uf, n):
    out = {}
    for i in range(n):
        out.setdefault(uf.find(i), []).append(i)
    return sorted(out.values(), key=lambda g: g[0])


def _link(members):
    uf = _UF(len(members))
    seen = {}

    def join(key, i):
        if key in seen:
            uf.union(seen[key], i)
        else:
            seen[key] = i

    participants = {}
    for i, m in enumerate(members):
        if m["member_kind"] == "participant":
            participants[m["member_ref"]] = i
    for i, m in enumerate(members):
        if m["kind"] == "person":
            if m["email"]:
                join(("email", m["email"].casefold()), i)
            if not (m["member_kind"] == "participant" and m["name"] == m["email"]):
                k = person_key(m["name"])
                if len(k.split()) >= 2:
                    join(("pname", k), i)
        else:
            k = org_key(m["name"])
            if k:
                join(("oname", k), i)
    return uf, participants


# ---------------------------------------------------------------- parties

def _party_name(ms):
    names = [m["name"] for m in ms if m["name"] is not None]
    if not names:
        emails = [m["email"] for m in ms if m["email"] is not None]
        return emails[0] if emails else None
    counts = Counter(names)
    best = None
    best_key = None
    for n in names:
        key = (counts[n], len(n.split()))
        if best_key is None or key > best_key:
            best, best_key = n, key
    return best


def _party_email(ms):
    for m in ms:
        if m["email"] is not None:
            return m["email"]
    return None


def _party_id(kind, ms):
    keys = []
    for m in ms:
        if m["name"] is not None:
            k = person_key(m["name"]) if kind == "person" else org_key(m["name"])
        elif m["email"] is not None:
            k = m["email"].casefold()
        else:
            k = ""
        if k:
            keys.append(k)
    k = min(keys) if keys else ms[0]["member_ref"]
    return "p" + hashlib.sha256((kind + "|" + k).encode("utf-8")).hexdigest()[:12]


def _distinct(values):
    out = []
    for v in values:
        if v is not None and v not in out:
            out.append(v)
    return out


def _line(n, ms):
    kind = ms[0]["kind"]
    names = "; ".join(_distinct(m["name"] for m in ms))
    emails = "; ".join(_distinct(m["email"] for m in ms))
    return f"{n}. {kind}: {_party_name(ms)} | names: {names} | emails: {emails}"


def _unique_name(base, used):
    name = base
    i = 2
    while name in used:
        name = f"{base}_{i}"
        i += 1
    used.add(name)
    return name


def resolve_parties(participants, entities, tables, *, model=None, call=None, cache_dir=None,
                    reserved=(), repo_root="."):
    fp_records = _load("fp-records", repo_root)
    record_loader = _load("record-loader", repo_root)

    members = _members(participants, entities, tables)
    uf, part_index = _link(members)
    for i, m in enumerate(members):
        if m["member_kind"] == "entity":
            pid = entities_pid(entities, m)
            j = part_index.get(pid) if pid is not None else None
            if j is not None and members[j]["kind"] == m["kind"]:
                uf.union(i, j)

    groups = _groups(uf, len(members))

    if model is not None and len(groups) >= 2:
        if call is None:
            call = _get(_load("llm-client", repo_root), "call")
        puf = _UF(len(groups))
        for start in range(0, len(groups), BATCH):
            batch = groups[start:start + BATCH]
            lines = "\n".join(_line(n, [members[i] for i in g]) for n, g in enumerate(batch, 1))
            result = call(MERGE_PROMPT, lines, MERGE_SCHEMA, model=model, cache_dir=cache_dir)
            used = set()
            for group in _get(result, "groups"):
                if _get(group, "confidence") < MIN_CONFIDENCE:
                    continue
                chosen = []
                kind = None
                for x in _get(group, "members"):
                    if not (1 <= x <= len(batch)) or x in used or x in chosen:
                        continue
                    k = members[batch[x - 1][0]]["kind"]
                    if kind is None:
                        kind = k
                    if k == kind:
                        chosen.append(x)
                if len(chosen) >= 2:
                    used.update(chosen)
                    for x in chosen[1:]:
                        puf.union(start + chosen[0] - 1, start + x - 1)
        merged = []
        for pg in _groups(puf, len(groups)):
            merged.append(sorted(i for gi in pg for i in groups[gi]))
        groups = sorted(merged, key=lambda g: g[0])

    parties = []
    for g in groups:
        ms = [members[i] for i in g]
        kind = ms[0]["kind"]
        parties.append({"party_id": _party_id(kind, ms), "kind": kind, "name": _party_name(ms),
                        "email": _party_email(ms), "members": ms})

    used_names = set(reserved)
    party_name = _unique_name(FIXED[0], used_names)
    member_name = _unique_name(FIXED[1], used_names)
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
            fp_records.EntityType(name=member_name, description=None,
                                  primary_key=["member_kind", "member_ref"],
                                  fields=member_fields, source_ids=list(source_ids)),
        ],
        relationships=[
            fp_records.Relationship(name="party_member_party_id", from_entity=member_name,
                                    from_fields=["party_id"], to_entity=party_name,
                                    to_fields=["party_id"], nullable=False),
        ],
    )

    party_rows = [[p["party_id"], p["kind"], p["name"], p["email"], str(len(p["members"]))]
                  for p in parties]
    member_rows = [[m["member_kind"], m["member_ref"], p["party_id"], m["source_id"], m["name"], m["email"]]
                   for p in parties for m in p["members"]]
    RowBatch = record_loader.RowBatch
    batches = [
        RowBatch(entity=party_name, columns=[f.name for f in party_fields],
                 types=[f.type for f in party_fields], rows=party_rows, provenance=[]),
        RowBatch(entity=member_name, columns=[f.name for f in member_fields],
                 types=[f.type for f in member_fields], rows=member_rows, provenance=[]),
    ]
    return PartyBuild(model=logical, batches=batches, parties=parties)


def entities_pid(entities, member):
    for e in entities:
        if e["entity_key"] == member["member_ref"]:
            return e["participant_id"]
    return None
