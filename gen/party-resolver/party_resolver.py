"""Party resolver: joins the people and companies seen across sources into parties."""

import dataclasses
import hashlib
import importlib.util
import os
import re
import sys

FIXED = ("party", "party_member")
BATCH = 300
MIN_CONFIDENCE = 0.8

MERGE_PROMPT = (
    "Each numbered line is a person or an organization seen in a company's emails, chats, meetings or tables, "
    "with the names and email addresses it was seen under. Group the lines that are the same real-world person, "
    "or the same real-world organization: for example a nickname, a shortened name or a name with a title. "
    "Never group a person with an organization. Leave a line out unless you are sure. Return each group as its "
    "line numbers with your confidence from 0 to 1."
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
    "inc", "incorporated", "corp", "corporation", "co", "company", "llc", "ltd",
    "limited", "plc", "gmbh", "sa", "ag",
}
_NAME_COLS = {"name", "full_name", "person", "person_name", "contact", "contact_name", "employee"}
_ORG_COLS = {
    "company", "company_name", "organization", "organisation", "org", "employer",
    "account", "account_name", "counterparty", "vendor",
}
_PEOPLE_COLS = {
    "originator", "owner", "manager", "assignee", "assigned_to", "rep", "sales_rep",
    "account_manager", "author", "approver", "reviewer", "lead", "sponsor",
}
_ORG_ENTITY_TYPES = {"organization", "organisation", "company"}


@dataclasses.dataclass(eq=True)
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
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) and \
            os.path.realpath(existing.__file__) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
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
    text = "".join(ch if (ch.isalnum() or ch in " -'") else " " for ch in text)
    tokens = [t for t in text.split() if len(t) > 1 and t not in _PERSON_DROP]
    return " ".join(tokens)


def org_key(name):
    if name is None:
        return ""
    text = "".join(ch if ch.isalnum() else " " for ch in name.casefold())
    tokens = text.split()
    if tokens and tokens[0] == "the":
        tokens = tokens[1:]
    while tokens and tokens[-1] in _ORG_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


# ---------------------------------------------------------------- table columns

def _norm(column):
    return re.sub(r"[^a-z0-9]+", "_", column.lower()).strip("_")


def _first(norm, names):
    return next((i for i, n in enumerate(norm) if n in names), None)


def column_roles(columns, rows):
    norm = [_norm(c) for c in columns]
    email = next(
        (i for i, n in enumerate(norm) if "email" in n and all("@" in r[i] for r in rows if r[i])),
        None,
    )
    name = _first(norm, _NAME_COLS)
    first = _first(norm, {"first_name"})
    last = _first(norm, {"last_name"})
    if first is None or last is None:
        first = last = None
    org = _first(norm, _ORG_COLS)
    taken = {email, name, first, last, org}
    people = [
        i for i, n in enumerate(norm)
        if (n in _PEOPLE_COLS or n.endswith("_by")) and i not in taken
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


def _members(participants, entities, tables):
    members = []
    entity_pids = {}
    for p in participants:
        pid = p.get("participant_id")
        if pid.startswith("document:") or pid.startswith("audio:"):
            continue
        members.append(_member("person", "participant", pid, None, p.get("display_name"), p.get("email")))
    for e in entities:
        etype = e.get("entity_type").casefold()
        if etype == "person":
            kind = "person"
        elif etype in _ORG_ENTITY_TYPES:
            kind = "organization"
        else:
            continue
        entity_pids[len(members)] = e.get("participant_id")
        members.append(_member(kind, "entity", e.get("entity_key"), None, e.get("name"), None))
    for t in tables:
        columns = t["columns"]
        roles = column_roles(columns, t["rows"])
        entity = t["entity"]
        source_id = t["source_id"]
        for n, row in enumerate(t["rows"], 1):
            def cell(i):
                return (row[i] or None) if i is not None else None

            email = cell(roles["email"])
            name = cell(roles["name"])
            first = cell(roles["first"])
            last = cell(roles["last"])
            if email or name or (first and last):
                if not name and first and last:
                    name = first + " " + last
                members.append(_member("person", "table_row", f"{entity}:{n}", source_id, name, email))
            org = cell(roles["org"])
            if org:
                members.append(_member("organization", "table_row", f"{entity}:{n}:org", source_id, org, None))
            for i in roles["people"]:
                value = cell(i)
                if not value:
                    continue
                ref = f"{entity}:{n}:{columns[i]}"
                if "@" in value:
                    members.append(_member("person", "table_row", ref, source_id, None, value))
                else:
                    members.append(_member("person", "table_row", ref, source_id, value, None))
    return members, entity_pids


# ---------------------------------------------------------------- linking

class _UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, i):
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            lo, hi = min(ra, rb), max(ra, rb)
            self.parent[hi] = lo


def _link(members, entity_pids):
    uf = _UnionFind(len(members))
    seen = {}

    def join(key, i):
        if key in seen:
            uf.union(seen[key], i)
        else:
            seen[key] = i

    participant_index = {}
    for i, m in enumerate(members):
        if m["member_kind"] == "participant":
            participant_index.setdefault(m["member_ref"], i)
        if m["kind"] == "person":
            if m["email"] is not None:
                join(("email", m["email"].casefold()), i)
            if not (m["member_kind"] == "participant" and m["name"] == m["email"]):
                key = person_key(m["name"])
                if len(key.split()) >= 2:
                    join(("person", key), i)
        else:
            key = org_key(m["name"])
            if key:
                join(("org", key), i)
    for i, pid in entity_pids.items():
        j = participant_index.get(pid)
        if j is not None and members[j]["kind"] == members[i]["kind"]:
            uf.union(i, j)
    return uf


def _groups(uf, n):
    groups = {}
    for i in range(n):
        groups.setdefault(uf.find(i), []).append(i)
    return list(groups.values())


def _party_name(ms):
    names = [m["name"] for m in ms if m["name"] is not None]
    if not names:
        return next((m["email"] for m in ms if m["email"] is not None), None)
    counts = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    return max(counts, key=lambda s: (counts[s], len(s.split())))


def _distinct(values):
    out = []
    for v in values:
        if v is not None and v not in out:
            out.append(v)
    return out


def _merge_with_model(members, uf, model, call, cache_dir):
    groups = _groups(uf, len(members))
    for start in range(0, len(groups), BATCH):
        batch = groups[start:start + BATCH]
        lines = []
        for n, g in enumerate(batch, 1):
            ms = [members[i] for i in g]
            lines.append(
                f"{n}. {ms[0]['kind']}: {_party_name(ms)} | names: "
                f"{'; '.join(_distinct(m['name'] for m in ms))} | emails: "
                f"{'; '.join(_distinct(m['email'] for m in ms))}"
            )
        result = call(MERGE_PROMPT, "\n".join(lines), MERGE_SCHEMA, model=model, cache_dir=cache_dir)
        used = set()
        for group in _get(result, "groups"):
            if _get(group, "confidence") < MIN_CONFIDENCE:
                continue
            valid = []
            for x in _get(group, "members"):
                if 1 <= x <= len(batch) and x not in used and x not in valid:
                    valid.append(x)
            if not valid:
                continue
            kind = members[batch[valid[0] - 1][0]]["kind"]
            chosen = [x for x in valid if members[batch[x - 1][0]]["kind"] == kind]
            used.update(chosen)
            if len(chosen) >= 2:
                head = batch[chosen[0] - 1][0]
                for x in chosen[1:]:
                    uf.union(head, batch[x - 1][0])


def _party(ms):
    kind = ms[0]["kind"]
    keys = []
    for m in ms:
        if m["name"] is not None:
            key = person_key(m["name"]) if kind == "person" else org_key(m["name"])
        else:
            key = (m["email"] or "").casefold()
        if key:
            keys.append(key)
    k = min(keys) if keys else ms[0]["member_ref"]
    party_id = "p" + hashlib.sha256((kind + "|" + k).encode("utf-8")).hexdigest()[:12]
    return {
        "party_id": party_id,
        "kind": kind,
        "name": _party_name(ms),
        "email": next((m["email"] for m in ms if m["email"] is not None), None),
        "members": ms,
    }


# ---------------------------------------------------------------- build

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

    members, entity_pids = _link_input = _members(participants, entities, tables)
    uf = _link(members, entity_pids)
    if model is not None and len(_groups(uf, len(members))) >= 2:
        if call is None:
            call = _get(_load("llm-client", repo_root), "call")
        _merge_with_model(members, uf, model, call, cache_dir)
    parties = [_party([members[i] for i in g]) for g in _groups(uf, len(members))]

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
            fp_records.Relationship(name="party_member_party_id", from_entity=member_name, from_fields=["party_id"],
                                    to_entity=party_name, to_fields=["party_id"], nullable=False),
        ],
    )
    party_rows = [[p["party_id"], p["kind"], p["name"], p["email"], str(len(p["members"]))] for p in parties]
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
