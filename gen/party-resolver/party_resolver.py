"""Party resolver: joins the people and companies seen across sources."""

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
    "inc", "incorporated", "corp", "corporation", "co", "company",
    "llc", "ltd", "limited", "plc", "gmbh", "sa", "ag",
}
_NAME_COLUMNS = {"name", "full_name", "person", "person_name", "contact", "contact_name", "employee"}
_ORG_COLUMNS = {
    "company", "company_name", "organization", "organisation", "org", "employer",
    "account", "account_name", "counterparty", "vendor",
}
_PEOPLE_COLUMNS = {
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
            return d
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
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
    text = "".join(
        ch if (ch.isalpha() or ch.isdigit() or ch in " -'") else " " for ch in text
    )
    tokens = [t for t in text.split() if len(t) > 1 and t not in _PERSON_DROP]
    return " ".join(tokens)


def org_key(name):
    if name is None:
        return ""
    text = name.casefold()
    text = "".join(ch if (ch.isalpha() or ch.isdigit()) else " " for ch in text)
    tokens = text.split()
    if tokens and tokens[0] == "the":
        tokens = tokens[1:]
    while tokens and tokens[-1] in _ORG_SUFFIXES:
        tokens = tokens[:-1]
    return " ".join(tokens)


# ---------------------------------------------------------------- table columns

def _normalize_column(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def column_roles(columns, rows):
    norm = [_normalize_column(c) for c in columns]

    def first(pred):
        for i, n in enumerate(norm):
            if pred(i, n):
                return i
        return None

    email = first(lambda i, n: "email" in n and all("@" in row[i] for row in rows if row[i]))
    name = first(lambda i, n: n in _NAME_COLUMNS)
    first_i = first(lambda i, n: n == "first_name")
    last_i = first(lambda i, n: n == "last_name")
    if first_i is None or last_i is None:
        first_i = last_i = None
    org = first(lambda i, n: n in _ORG_COLUMNS)
    taken = {email, name, first_i, last_i, org}
    people = [
        i for i, n in enumerate(norm)
        if (n in _PEOPLE_COLUMNS or n.endswith("_by")) and i not in taken
    ]
    return {"email": email, "name": name, "first": first_i, "last": last_i, "org": org, "people": people}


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
    return row[i] or None


def _form_members(participants, entities, tables):
    # each entry: (member dict, participant_id for an entity or None, name linkable, participant_id of a participant)
    members = []
    for p in participants:
        m = _member("person", "participant", p["participant_id"], None, p["display_name"], p["email"])
        members.append((m, None, p["display_name"] != p["email"], p["participant_id"]))
    for e in entities:
        etype = e["entity_type"].casefold()
        if etype == "person":
            kind = "person"
        elif etype in _ORG_ENTITY_TYPES:
            kind = "organization"
        else:
            continue
        m = _member(kind, "entity", e["entity_key"], None, e["name"], None)
        members.append((m, e["participant_id"], True, None))
    for t in tables:
        roles = column_roles(t["columns"], t["rows"])
        entity = t["entity"]
        source_id = t["source_id"]
        for n, row in enumerate(t["rows"], 1):
            email = _cell(row, roles["email"])
            name = _cell(row, roles["name"])
            first = _cell(row, roles["first"])
            last = _cell(row, roles["last"])
            if email or name or (first and last):
                if name is None and first and last:
                    name = first + " " + last
                m = _member("person", "table_row", f"{entity}:{n}", source_id, name, email)
                members.append((m, None, True, None))
            org = _cell(row, roles["org"])
            if org:
                m = _member("organization", "table_row", f"{entity}:{n}:org", source_id, org, None)
                members.append((m, None, True, None))
            for i in roles["people"]:
                value = _cell(row, i)
                if not value:
                    continue
                ref = f"{entity}:{n}:{t['columns'][i]}"
                if "@" in value:
                    m = _member("person", "table_row", ref, source_id, None, value)
                else:
                    m = _member("person", "table_row", ref, source_id, value, None)
                members.append((m, None, True, None))
    return members


# ---------------------------------------------------------------- linking

class _UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, a):
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            lo, hi = min(ra, rb), max(ra, rb)
            self.parent[hi] = lo


def _groups(uf, n):
    groups = {}
    for i in range(n):
        groups.setdefault(uf.find(i), []).append(i)
    return list(groups.values())


def _link(members, uf):
    by_email = {}
    by_person = {}
    by_org = {}
    by_pid = {}
    for i, (m, _, _, pid) in enumerate(members):
        if m["member_kind"] == "participant":
            by_pid.setdefault(pid, i)
    for i, (m, entity_pid, name_linkable, _) in enumerate(members):
        if m["kind"] == "person":
            if m["email"] is not None:
                uf.union(i, by_email.setdefault(m["email"].casefold(), i))
            if name_linkable:
                key = person_key(m["name"])
                if len(key.split()) >= 2:
                    uf.union(i, by_person.setdefault(key, i))
            if m["member_kind"] == "entity":
                j = by_pid.get(entity_pid)
                if j is not None:
                    uf.union(i, j)
        else:
            key = org_key(m["name"])
            if key:
                uf.union(i, by_org.setdefault(key, i))


# ---------------------------------------------------------------- parties

def _party_name(group_members):
    counts = {}
    for m in group_members:
        if m["name"] is not None:
            counts[m["name"]] = counts.get(m["name"], 0) + 1
    if not counts:
        return next((m["email"] for m in group_members if m["email"] is not None), None)
    return max(counts, key=lambda n: (counts[n], len(n.split())))


def _party_email(group_members):
    return next((m["email"] for m in group_members if m["email"] is not None), None)


def _party_id(kind, group_members):
    keys = []
    for m in group_members:
        if m["name"] is not None:
            key = person_key(m["name"]) if m["kind"] == "person" else org_key(m["name"])
        else:
            key = (m["email"] or "").casefold()
        if key:
            keys.append(key)
    k = min(keys) if keys else group_members[0]["member_ref"]
    return "p" + hashlib.sha256((kind + "|" + k).encode("utf-8")).hexdigest()[:12]


def _distinct(values):
    out = []
    for v in values:
        if v is not None and v not in out:
            out.append(v)
    return out


def _merge_with_model(groups, member_dicts, uf, call, model, cache_dir):
    for start in range(0, len(groups), BATCH):
        batch = groups[start:start + BATCH]
        lines = []
        for n, group in enumerate(batch, 1):
            gm = [member_dicts[i] for i in group]
            names = _distinct(m["name"] for m in gm)
            emails = _distinct(m["email"] for m in gm)
            lines.append(
                f"{n}. {gm[0]['kind']}: {_party_name(gm)} | names: {'; '.join(names)}"
                f" | emails: {'; '.join(emails)}"
            )
        result = call(MERGE_PROMPT, "\n".join(lines), MERGE_SCHEMA, model=model, cache_dir=cache_dir)
        used = set()
        for g in _get(result, "groups"):
            if not _get(g, "confidence") >= MIN_CONFIDENCE:
                continue
            valid = []
            for n in _get(g, "members"):
                if 1 <= n <= len(batch) and n not in valid:
                    valid.append(n)
            if not valid:
                continue
            kind = member_dicts[batch[valid[0] - 1][0]]["kind"]
            chosen = [
                n for n in valid
                if member_dicts[batch[n - 1][0]]["kind"] == kind and n not in used
            ]
            used.update(chosen)
            if len(chosen) >= 2:
                for n in chosen[1:]:
                    uf.union(batch[chosen[0] - 1][0], batch[n - 1][0])


# ---------------------------------------------------------------- tables

def _table_names(reserved):
    used = set(reserved)
    names = []
    for base in FIXED:
        name, i = base, 1
        while name in used:
            i += 1
            name = f"{base}_{i}"
        used.add(name)
        names.append(name)
    return names


# ---------------------------------------------------------------- entry point

def resolve_parties(participants, entities, tables, *, model=None, call=None, cache_dir=None,
                    reserved=(), repo_root="."):
    fp_records = _load("fp-records", repo_root)
    record_loader = _load("record-loader", repo_root)

    members = _form_members(participants, entities, tables)
    member_dicts = [m for m, _, _, _ in members]
    uf = _UnionFind(len(members))
    _link(members, uf)
    groups = _groups(uf, len(members))

    if model is not None and len(groups) >= 2:
        if call is None:
            call = _load("llm-client", repo_root).call
        _merge_with_model(groups, member_dicts, uf, call, model, cache_dir)
        groups = _groups(uf, len(members))

    parties = []
    for group in groups:
        gm = [member_dicts[i] for i in group]
        kind = gm[0]["kind"]
        parties.append({
            "party_id": _party_id(kind, gm),
            "kind": kind,
            "name": _party_name(gm),
            "email": _party_email(gm),
            "members": gm,
        })

    party_table, member_table = _table_names(reserved)
    source_ids = sorted({m["source_id"] for m in member_dicts if m["source_id"] is not None})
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
    logical_model = fp_records.LogicalModel(
        entity_types=[
            fp_records.EntityType(
                name=party_table, description=None, primary_key=["party_id"],
                fields=party_fields, source_ids=list(source_ids),
            ),
            fp_records.EntityType(
                name=member_table, description=None, primary_key=["member_kind", "member_ref"],
                fields=member_fields, source_ids=list(source_ids),
            ),
        ],
        relationships=[
            fp_records.Relationship(
                name="party_member_party_id", from_entity=member_table, from_fields=["party_id"],
                to_entity=party_table, to_fields=["party_id"], nullable=False,
            )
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
        record_loader.RowBatch(
            entity=party_table,
            columns=[f.name for f in party_fields],
            types=[f.type for f in party_fields],
            rows=party_rows,
            provenance=[],
        ),
        record_loader.RowBatch(
            entity=member_table,
            columns=[f.name for f in member_fields],
            types=[f.type for f in member_fields],
            rows=member_rows,
            provenance=[],
        ),
    ]
    return PartyBuild(model=logical_model, batches=batches, parties=parties)
