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
    "inc", "incorporated", "corp", "corporation", "co", "company",
    "llc", "ltd", "limited", "plc", "gmbh", "sa", "ag",
}
_NAME_COLUMNS = ("name", "full_name", "person", "person_name", "contact", "contact_name", "employee")
_ORG_COLUMNS = (
    "company", "company_name", "organization", "organisation", "org", "employer",
    "account", "account_name", "counterparty", "vendor",
)


@dataclasses.dataclass(eq=True)
class PartyBuild:
    model: object
    batches: list
    parties: list


# ---------------------------------------------------------------- loading

def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, module_name + ".py"))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- keys

def person_key(name):
    if name is None:
        return ""
    text = name.casefold()
    if text.count(",") == 1:
        last, first = text.split(",")
        text = first + " " + last
    text = "".join(
        c if (c.isalpha() or c.isdigit() or c in " -'") else " " for c in text
    )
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


# ---------------------------------------------------------------- columns

def _norm_column(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def column_roles(columns, rows):
    names = [_norm_column(c) for c in columns]
    roles = {"email": None, "name": None, "first": None, "last": None, "org": None}
    for i, n in enumerate(names):
        if "email" in n and all("@" in row[i] for row in rows if row[i]):
            roles["email"] = i
            break
    for i, n in enumerate(names):
        if n in _NAME_COLUMNS:
            roles["name"] = i
            break
    first = names.index("first_name") if "first_name" in names else None
    last = names.index("last_name") if "last_name" in names else None
    if first is not None and last is not None:
        roles["first"] = first
        roles["last"] = last
    for i, n in enumerate(names):
        if n in _ORG_COLUMNS:
            roles["org"] = i
            break
    return roles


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


def _cell(row, index):
    if index is None:
        return None
    value = row[index]
    return value if value else None


def _members(participants, entities, tables):
    members = []
    participant_index = {}
    entity_links = []  # (member index, participant_id)
    name_link_skip = set()
    for p in participants:
        idx = len(members)
        members.append(_member("person", "participant", p["participant_id"], None,
                               p["display_name"], p["email"]))
        participant_index.setdefault(p["participant_id"], idx)
        if p["display_name"] == p["email"]:
            name_link_skip.add(idx)
    for e in entities:
        etype = e["entity_type"].casefold()
        if etype == "person":
            kind = "person"
        elif etype in ("organization", "organisation", "company"):
            kind = "organization"
        else:
            continue
        idx = len(members)
        members.append(_member(kind, "entity", e["entity_key"], None, e["name"], None))
        entity_links.append((idx, e.get("participant_id")))
    for t in tables:
        roles = column_roles(t["columns"], t["rows"])
        for n, row in enumerate(t["rows"], start=1):
            email = _cell(row, roles["email"])
            name = _cell(row, roles["name"])
            first = _cell(row, roles["first"])
            last = _cell(row, roles["last"])
            if email is not None or name is not None or (first is not None and last is not None):
                if name is None and first is not None and last is not None:
                    name = first + " " + last
                members.append(_member("person", "table_row", "%s:%d" % (t["entity"], n),
                                       t["source_id"], name, email))
            org = _cell(row, roles["org"])
            if org is not None:
                members.append(_member("organization", "table_row", "%s:%d:org" % (t["entity"], n),
                                       t["source_id"], org, None))
    return members, participant_index, entity_links, name_link_skip


# ---------------------------------------------------------------- linking

class _Union:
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
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def _link(members, participant_index, entity_links, name_link_skip):
    uf = _Union(len(members))
    by_email = {}
    by_person_name = {}
    by_org = {}
    for i, m in enumerate(members):
        if m["kind"] == "person":
            if m["email"]:
                key = m["email"].casefold()
                if key in by_email:
                    uf.union(by_email[key], i)
                else:
                    by_email[key] = i
            if i not in name_link_skip:
                key = person_key(m["name"])
                if len(key.split()) >= 2:
                    if key in by_person_name:
                        uf.union(by_person_name[key], i)
                    else:
                        by_person_name[key] = i
        else:
            key = org_key(m["name"])
            if key:
                if key in by_org:
                    uf.union(by_org[key], i)
                else:
                    by_org[key] = i
    for idx, pid in entity_links:
        if members[idx]["kind"] == "person" and pid in participant_index:
            uf.union(idx, participant_index[pid])
    return uf


def _groups(uf, n):
    groups = {}
    for i in range(n):
        groups.setdefault(uf.find(i), []).append(i)
    return sorted(groups.values(), key=lambda g: g[0])


# ---------------------------------------------------------------- parties

def _party_name(ms):
    names = [m["name"] for m in ms if m["name"] is not None]
    if not names:
        emails = [m["email"] for m in ms if m["email"] is not None]
        return emails[0] if emails else None
    counts = {}
    for n in names:
        counts[n] = counts.get(n, 0) + 1
    best = None
    for n in names:
        if best is None or (counts[n], len(n.split())) > (counts[best], len(best.split())):
            best = n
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
            key = person_key(m["name"]) if kind == "person" else org_key(m["name"])
        elif m["email"] is not None:
            key = m["email"].casefold()
        else:
            key = ""
        if key:
            keys.append(key)
    k = min(keys) if keys else ms[0]["member_ref"]
    return "p" + hashlib.sha256((kind + "|" + k).encode("utf-8")).hexdigest()[:12]


def _distinct(values):
    out = []
    for v in values:
        if v is not None and v not in out:
            out.append(v)
    return out


def _model_merge(members, uf, model, call, cache_dir):
    groups = _groups(uf, len(members))
    for start in range(0, len(groups), BATCH):
        batch = groups[start:start + BATCH]
        lines = []
        for n, g in enumerate(batch, start=1):
            ms = [members[i] for i in g]
            lines.append("%d. %s: %s | names: %s | emails: %s" % (
                n, ms[0]["kind"], _party_name(ms),
                "; ".join(_distinct(m["name"] for m in ms)),
                "; ".join(_distinct(m["email"] for m in ms)),
            ))
        result = call(MERGE_PROMPT, "\n".join(lines), MERGE_SCHEMA, model=model, cache_dir=cache_dir)
        used = set()
        for group in _get(result, "groups") or []:
            if _get(group, "confidence") < MIN_CONFIDENCE:
                continue
            valid = [x for x in _get(group, "members") if 1 <= x <= len(batch)]
            if not valid:
                continue
            kind = members[batch[valid[0] - 1][0]]["kind"]
            chosen = []
            for x in valid:
                if x in chosen or x in used:
                    continue
                if members[batch[x - 1][0]]["kind"] != kind:
                    continue
                chosen.append(x)
            used.update(chosen)
            if len(chosen) >= 2:
                first = batch[chosen[0] - 1][0]
                for x in chosen[1:]:
                    uf.union(first, batch[x - 1][0])


# ---------------------------------------------------------------- tables

def _table_names(reserved):
    used = set(reserved)
    names = []
    for base in FIXED:
        name = base
        k = 2
        while name in used:
            name = "%s_%d" % (base, k)
            k += 1
        used.add(name)
        names.append(name)
    return names


def resolve_parties(participants, entities, tables, *, model=None, call=None, cache_dir=None,
                    reserved=(), repo_root="."):
    fp_records = _load("fp-records", repo_root)
    record_loader = _load("record-loader", repo_root)

    members, participant_index, entity_links, name_link_skip = _members(participants, entities, tables)
    uf = _link(members, participant_index, entity_links, name_link_skip)

    if model is not None and len(_groups(uf, len(members))) >= 2:
        if call is None:
            call = _get(_load("llm-client", repo_root), "call")
        _model_merge(members, uf, model, call, cache_dir)

    parties = []
    for g in _groups(uf, len(members)):
        ms = [members[i] for i in g]
        kind = ms[0]["kind"]
        parties.append({
            "party_id": _party_id(kind, ms),
            "kind": kind,
            "name": _party_name(ms),
            "email": _party_email(ms),
            "members": ms,
        })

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
    batches = [
        record_loader.RowBatch(entity=party_name, columns=[f.name for f in party_fields],
                               types=[f.type for f in party_fields], rows=party_rows, provenance=[]),
        record_loader.RowBatch(entity=member_name, columns=[f.name for f in member_fields],
                               types=[f.type for f in member_fields], rows=member_rows, provenance=[]),
    ]
    return PartyBuild(model=logical, batches=batches, parties=parties)
