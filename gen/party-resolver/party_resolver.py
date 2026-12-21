"""Party Resolver: finds the people and companies that are the same across sources."""

import dataclasses
import hashlib
import importlib.util
import os
import re
import sys

FIXED = ("party", "party_member")
BATCH = 300
MIN_CONFIDENCE = 0.8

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

MERGE_PROMPT = (
    "Each numbered line is a person or an organization seen in a company's emails, chats, meetings or tables, "
    "with the names and email addresses it was seen under. Group the lines that are the same real-world person, "
    "or the same real-world organization: for example a nickname, a shortened name or a name with a title. "
    "Never group a person with an organization. Leave a line out unless you are sure. Return each group as its "
    "line numbers with your confidence from 0 to 1."
)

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


@dataclasses.dataclass(eq=True)
class PartyBuild:
    model: object
    batches: list
    parties: list


# ---------------------------------------------------------------- dependency loading

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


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


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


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
        tokens = tokens[:-1]
    return " ".join(tokens)


# ---------------------------------------------------------------- table columns

def _norm(col):
    return re.sub(r"[^a-z0-9]+", "_", col.lower()).strip("_")


def _nonempty(cell):
    return cell is not None and cell != ""


def column_roles(columns, rows):
    names = [_norm(c) for c in columns]
    email = None
    for i, n in enumerate(names):
        if "email" in n and all("@" in r[i] for r in rows if _nonempty(r[i])):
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
    return {"kind": kind, "member_kind": member_kind, "member_ref": member_ref,
            "source_id": source_id, "name": name, "email": email}


def _members(participants, entities, tables):
    members = []
    entity_pids = {}
    for p in participants:
        pid = p["participant_id"]
        if pid.startswith("document:") or pid.startswith("audio:"):
            continue
        members.append(_member("person", "participant", pid, None, p["display_name"], p["email"]))
    for e in entities:
        t = e["entity_type"].casefold()
        if t == "person":
            kind = "person"
        elif t in ("organization", "organisation", "company"):
            kind = "organization"
        else:
            continue
        entity_pids[len(members)] = e["participant_id"]
        members.append(_member(kind, "entity", e["entity_key"], None, e["name"], None))
    for t in tables:
        columns = t["columns"]
        roles = column_roles(columns, t["rows"])
        entity = t["entity"]
        sid = t["source_id"]

        def cell(row, role):
            i = roles[role]
            return row[i] if i is not None and _nonempty(row[i]) else None

        for n, row in enumerate(t["rows"], 1):
            email = cell(row, "email")
            name = cell(row, "name")
            first = cell(row, "first")
            last = cell(row, "last")
            if email is not None or name is not None or (first is not None and last is not None):
                if name is None and first is not None and last is not None:
                    name = first + " " + last
                members.append(_member("person", "table_row", f"{entity}:{n}", sid, name, email))
            org = cell(row, "org")
            if org is not None:
                members.append(_member("organization", "table_row", f"{entity}:{n}:org", sid, org, None))
            for i in roles["people"]:
                c = row[i]
                if not _nonempty(c):
                    continue
                ref = f"{entity}:{n}:{columns[i]}"
                if "@" in c:
                    members.append(_member("person", "table_row", ref, sid, None, c))
                else:
                    members.append(_member("person", "table_row", ref, sid, c, None))
    return members, entity_pids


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


def _link(members, entity_pids):
    uf = _UF(len(members))
    seen = {}

    def join(key, i):
        if key in seen:
            uf.union(seen[key], i)
        else:
            seen[key] = i

    participant_index = {}
    for i, m in enumerate(members):
        if m["kind"] == "person":
            if m["email"]:
                join(("email", m["email"].casefold()), i)
            if not (m["member_kind"] == "participant" and m["name"] == m["email"]):
                k = person_key(m["name"])
                if len(k.split()) >= 2:
                    join(("pname", k), i)
            if m["member_kind"] == "participant":
                participant_index[m["member_ref"]] = i
        else:
            k = org_key(m["name"])
            if k:
                join(("org", k), i)
    for i, pid in entity_pids.items():
        j = participant_index.get(pid)
        if j is not None and members[i]["kind"] == members[j]["kind"]:
            uf.union(i, j)
    return _groups(uf, len(members))


# ---------------------------------------------------------------- parties

def _party_name(ms):
    names = [m["name"] for m in ms if m["name"] is not None]
    if names:
        counts = {}
        for n in names:
            counts[n] = counts.get(n, 0) + 1
        best = None
        for n in counts:
            score = (counts[n], len(n.split()))
            if best is None or score > best[0]:
                best = (score, n)
        return best[1]
    return next((m["email"] for m in ms if m["email"] is not None), None)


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


def _model_merge(groups, members, model, call, cache_dir):
    uf = _UF(len(groups))
    for start in range(0, len(groups), BATCH):
        batch = list(range(start, min(start + BATCH, len(groups))))
        lines = []
        for n, gi in enumerate(batch, 1):
            ms = [members[i] for i in groups[gi]]
            lines.append(
                f"{n}. {ms[0]['kind']}: {_party_name(ms)} | names: "
                f"{'; '.join(_distinct(m['name'] for m in ms))} | emails: "
                f"{'; '.join(_distinct(m['email'] for m in ms))}"
            )
        result = call(MERGE_PROMPT, "\n".join(lines), MERGE_SCHEMA, model=model, cache_dir=cache_dir)
        used = set()
        for g in _get(result, "groups") or []:
            if _get(g, "confidence") < MIN_CONFIDENCE:
                continue
            chosen = []
            kind = None
            for x in _get(g, "members"):
                if not (1 <= x <= len(batch)) or x in used or x in chosen:
                    continue
                k = members[groups[batch[x - 1]][0]]["kind"]
                if kind is None:
                    kind = k
                elif k != kind:
                    continue
                chosen.append(x)
            used.update(chosen)
            if len(chosen) >= 2:
                for x in chosen[1:]:
                    uf.union(batch[chosen[0] - 1], batch[x - 1])
    merged = []
    for gs in _groups(uf, len(groups)):
        merged.append(sorted(i for gi in gs for i in groups[gi]))
    return sorted(merged, key=lambda g: g[0])


# ---------------------------------------------------------------- tables

def _table_names(reserved):
    used = set(reserved)
    out = []
    for base in FIXED:
        name = base
        n = 2
        while name in used:
            name = f"{base}_{n}"
            n += 1
        used.add(name)
        out.append(name)
    return out


def resolve_parties(participants, entities, tables, *, model=None, call=None, cache_dir=None,
                    reserved=(), repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)

    members, entity_pids = _members(participants, entities, tables)
    groups = _link(members, entity_pids)

    if model is not None and len(groups) >= 2:
        if call is None:
            call = _load("llm-client", repo_root).call
        groups = _model_merge(groups, members, model, call, cache_dir)

    parties = []
    for g in groups:
        ms = [members[i] for i in g]
        kind = ms[0]["kind"]
        parties.append({
            "party_id": _party_id(kind, ms),
            "kind": kind,
            "name": _party_name(ms),
            "email": next((m["email"] for m in ms if m["email"] is not None), None),
            "members": [dict(m) for m in ms],
        })

    party_name, member_name = _table_names(reserved)
    source_ids = sorted({m["source_id"] for m in members if m["source_id"] is not None})

    party_fields = [
        fp.Field(name="party_id", type="string", nullable=False),
        fp.Field(name="kind", type="string", nullable=False, accepted_values=["person", "organization"]),
        fp.Field(name="name", type="string", nullable=False),
        fp.Field(name="email", type="string", nullable=True),
        fp.Field(name="members", type="bigint", nullable=False),
    ]
    member_fields = [
        fp.Field(name="member_kind", type="string", nullable=False),
        fp.Field(name="member_ref", type="string", nullable=False),
        fp.Field(name="party_id", type="string", nullable=False),
        fp.Field(name="source_id", type="string", nullable=True),
        fp.Field(name="name", type="string", nullable=True),
        fp.Field(name="email", type="string", nullable=True),
    ]
    logical = fp.LogicalModel(
        entity_types=[
            fp.EntityType(name=party_name, description=None, primary_key=["party_id"],
                          fields=party_fields, source_ids=list(source_ids)),
            fp.EntityType(name=member_name, description=None, primary_key=["member_kind", "member_ref"],
                          fields=member_fields, source_ids=list(source_ids)),
        ],
        relationships=[
            fp.Relationship(name="party_member_party_id", from_entity=member_name, from_fields=["party_id"],
                            to_entity=party_name, to_fields=["party_id"], nullable=False),
        ],
    )

    party_rows = [[p["party_id"], p["kind"], p["name"], p["email"], str(len(p["members"]))] for p in parties]
    member_rows = [
        [m["member_kind"], m["member_ref"], p["party_id"], m["source_id"], m["name"], m["email"]]
        for p in parties for m in p["members"]
    ]
    batches = [
        rl.RowBatch(entity=party_name, columns=[f.name for f in party_fields],
                    types=[f.type for f in party_fields], rows=party_rows, provenance=[]),
        rl.RowBatch(entity=member_name, columns=[f.name for f in member_fields],
                    types=[f.type for f in member_fields], rows=member_rows, provenance=[]),
    ]
    return PartyBuild(model=logical, batches=batches, parties=parties)
