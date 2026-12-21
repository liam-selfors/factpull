"""Party Resolver: finds the same people and companies across sources."""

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


@dataclasses.dataclass(eq=True)
class PartyBuild:
    model: object
    batches: list
    parties: list


# ---------------------------------------------------------------- loading

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    f = getattr(mod, "__file__", None)
    if f and os.path.realpath(f) == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


# ---------------------------------------------------------------- keys

_PERSON_DROP = {"jr", "sr", "ii", "iii"}
_ORG_SUFFIX = {"inc", "incorporated", "corp", "corporation", "co", "company", "llc",
               "ltd", "limited", "plc", "gmbh", "sa", "ag"}


def _letter_or_digit(c):
    return c.isalpha() or c.isdigit()


def person_key(name):
    if name is None:
        return ""
    t = name.casefold()
    if t.count(",") == 1:
        before, after = t.split(",")
        t = after + " " + before
    t = "".join(c if (_letter_or_digit(c) or c in " -'") else " " for c in t)
    tokens = [tok for tok in t.split() if len(tok) > 1 and tok not in _PERSON_DROP]
    return " ".join(tokens)


def org_key(name):
    if name is None:
        return ""
    t = name.casefold()
    t = "".join(c if _letter_or_digit(c) else " " for c in t)
    tokens = t.split()
    if tokens and tokens[0] == "the":
        tokens = tokens[1:]
    while tokens and tokens[-1] in _ORG_SUFFIX:
        tokens.pop()
    return " ".join(tokens)


# ---------------------------------------------------------------- columns

_NAME_COLS = {"name", "full_name", "person", "person_name", "contact", "contact_name", "employee"}
_ORG_COLS = {"company", "company_name", "organization", "organisation", "org", "employer",
             "account", "account_name", "counterparty", "vendor"}
_PEOPLE_COLS = {"originator", "owner", "manager", "assignee", "assigned_to", "rep", "sales_rep",
                "account_manager", "author", "approver", "reviewer", "lead", "sponsor"}


def _norm(col):
    return re.sub(r"[^a-z0-9]+", "_", col.lower()).strip("_")


def _first(norms, pred):
    for i, n in enumerate(norms):
        if pred(i, n):
            return i
    return None


def _nonempty(v):
    return v is not None and v != ""


def column_roles(columns, rows):
    norms = [_norm(c) for c in columns]
    email = _first(norms, lambda i, n: "email" in n and all(
        "@" in r[i] for r in rows if _nonempty(r[i])))
    name = _first(norms, lambda i, n: n in _NAME_COLS)
    first = _first(norms, lambda i, n: n == "first_name")
    last = _first(norms, lambda i, n: n == "last_name")
    if first is None or last is None:
        first = last = None
    org = _first(norms, lambda i, n: n in _ORG_COLS)
    taken = {email, name, first, last, org}
    people = [i for i, n in enumerate(norms)
              if (n in _PEOPLE_COLS or n.endswith("_by")) and i not in taken]
    return {"email": email, "name": name, "first": first, "last": last, "org": org, "people": people}


# ---------------------------------------------------------------- members

def _member(kind, member_kind, member_ref, source_id, name, email):
    return {"kind": kind, "member_kind": member_kind, "member_ref": member_ref,
            "source_id": source_id, "name": name, "email": email}


def _members(participants, entities, tables):
    out = []
    for p in participants:
        pid = p["participant_id"]
        if pid.startswith("document:") or pid.startswith("audio:"):
            continue
        out.append(_member("person", "participant", pid, None, p["display_name"], p["email"]))
    for e in entities:
        et = e["entity_type"].casefold()
        if et == "person":
            out.append(_member("person", "entity", e["entity_key"], None, e["name"], None))
        elif et in ("organization", "organisation", "company"):
            out.append(_member("organization", "entity", e["entity_key"], None, e["name"], None))
    for t in tables:
        columns = t["columns"]
        roles = column_roles(columns, t["rows"])
        entity = t["entity"]
        sid = t["source_id"]

        for n, row in enumerate(t["rows"], 1):
            def cell(i):
                v = row[i] if i is not None else None
                return v if _nonempty(v) else None

            email = cell(roles["email"])
            name = cell(roles["name"])
            first = cell(roles["first"])
            last = cell(roles["last"])
            if email is not None or name is not None or (first is not None and last is not None):
                if name is None and first is not None and last is not None:
                    name = first + " " + last
                out.append(_member("person", "table_row", f"{entity}:{n}", sid, name, email))
            org = cell(roles["org"])
            if org is not None:
                out.append(_member("organization", "table_row", f"{entity}:{n}:org", sid, org, None))
            for i in roles["people"]:
                v = cell(i)
                if v is None:
                    continue
                ref = f"{entity}:{n}:{columns[i]}"
                if "@" in v:
                    out.append(_member("person", "table_row", ref, sid, None, v))
                else:
                    out.append(_member("person", "table_row", ref, sid, v, None))
    return out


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


def _link(members):
    uf = _UF(len(members))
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
    return uf, participant_index


def _groups(members, uf):
    order = []
    by_root = {}
    for i in range(len(members)):
        r = uf.find(i)
        if r not in by_root:
            by_root[r] = []
            order.append(r)
        by_root[r].append(i)
    return [by_root[r] for r in order]


def _party_name(ms):
    names = [m["name"] for m in ms if m["name"] is not None]
    if not names:
        for m in ms:
            if m["email"] is not None:
                return m["email"]
        return None
    best = None
    best_score = None
    for n in names:
        score = (names.count(n), len(n.split()))
        if best_score is None or score > best_score:
            best, best_score = n, score
    return best


def _distinct(values):
    out = []
    for v in values:
        if v is not None and v not in out:
            out.append(v)
    return out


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


# ---------------------------------------------------------------- main

def _table_names(reserved):
    used = set()
    names = []
    for base in FIXED:
        nm = base
        i = 2
        while nm in reserved or nm in used:
            nm = f"{base}_{i}"
            i += 1
        used.add(nm)
        names.append(nm)
    return names


def resolve_parties(participants, entities, tables, *, model=None, call=None, cache_dir=None,
                    reserved=(), repo_root="."):
    fp = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)

    members = _members(participants, entities, tables)
    uf, participant_index = _link(members)
    for i, m in enumerate(members):
        if m["member_kind"] == "entity":
            pass
    # entity -> participant links (need original entity participant_id)
    ent_iter = iter([e for e in entities if e["entity_type"].casefold() in
                     ("person", "organization", "organisation", "company")])
    for i, m in enumerate(members):
        if m["member_kind"] == "entity":
            e = next(ent_iter)
            j = participant_index.get(e["participant_id"])
            if j is not None and members[j]["kind"] == m["kind"]:
                uf.union(i, j)

    groups = _groups(members, uf)

    if model is not None and len(groups) >= 2:
        if call is None:
            call = _load("llm-client", repo_root).call
        for start in range(0, len(groups), BATCH):
            batch = groups[start:start + BATCH]
            lines = []
            for n, g in enumerate(batch, 1):
                ms = [members[i] for i in g]
                lines.append(
                    f"{n}. {ms[0]['kind']}: {_party_name(ms)} | names: "
                    f"{'; '.join(_distinct(m['name'] for m in ms))} | emails: "
                    f"{'; '.join(_distinct(m['email'] for m in ms))}")
            result = call(MERGE_PROMPT, "\n".join(lines), MERGE_SCHEMA, model=model, cache_dir=cache_dir)
            used = set()
            for grp in _get(result, "groups"):
                if _get(grp, "confidence") < MIN_CONFIDENCE:
                    continue
                kind = None
                chosen = []
                for n in _get(grp, "members"):
                    if not 1 <= n <= len(batch):
                        continue
                    k = members[batch[n - 1][0]]["kind"]
                    if kind is None:
                        kind = k
                    if k != kind or n in used or n in chosen:
                        continue
                    chosen.append(n)
                used.update(chosen)
                if len(chosen) >= 2:
                    for n in chosen[1:]:
                        uf.union(batch[chosen[0] - 1][0], batch[n - 1][0])
        groups = _groups(members, uf)

    parties = []
    for g in groups:
        ms = [members[i] for i in g]
        kind = ms[0]["kind"]
        email = None
        for m in ms:
            if m["email"] is not None:
                email = m["email"]
                break
        parties.append({"party_id": _party_id(kind, ms), "kind": kind, "name": _party_name(ms),
                        "email": email, "members": ms})

    party_name, member_name = _table_names(reserved)
    source_ids = sorted({m["source_id"] for m in members if m["source_id"] is not None})

    party_et = fp.EntityType(
        name=party_name, description=None, primary_key=["party_id"],
        fields=[
            fp.Field(name="party_id", type="string", nullable=False),
            fp.Field(name="kind", type="string", nullable=False,
                     accepted_values=["person", "organization"]),
            fp.Field(name="name", type="string", nullable=False),
            fp.Field(name="email", type="string", nullable=True),
            fp.Field(name="members", type="bigint", nullable=False),
        ],
        source_ids=list(source_ids))
    member_et = fp.EntityType(
        name=member_name, description=None, primary_key=["member_kind", "member_ref"],
        fields=[
            fp.Field(name="member_kind", type="string", nullable=False),
            fp.Field(name="member_ref", type="string", nullable=False),
            fp.Field(name="party_id", type="string", nullable=False),
            fp.Field(name="source_id", type="string", nullable=True),
            fp.Field(name="name", type="string", nullable=True),
            fp.Field(name="email", type="string", nullable=True),
        ],
        source_ids=list(source_ids))
    rel = fp.Relationship(name="party_member_party_id", from_entity=member_name, from_fields=["party_id"],
                          to_entity=party_name, to_fields=["party_id"], nullable=False)
    logical = fp.LogicalModel(entity_types=[party_et, member_et], relationships=[rel])

    party_rows = [[p["party_id"], p["kind"], p["name"], p["email"], str(len(p["members"]))]
                  for p in parties]
    member_rows = [[m["member_kind"], m["member_ref"], p["party_id"], m["source_id"], m["name"], m["email"]]
                   for p in parties for m in p["members"]]

    batches = []
    for et, rows in ((party_et, party_rows), (member_et, member_rows)):
        batches.append(rl.RowBatch(entity=et.name, columns=[f.name for f in et.fields],
                                   types=[f.type for f in et.fields], rows=rows, provenance=[]))

    return PartyBuild(model=logical, batches=batches, parties=parties)
