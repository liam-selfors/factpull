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
            return p
        p = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == path:
        return mod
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

_PERSON_DROP = {"jr", "sr", "ii", "iii"}
_ORG_SUFFIX = {"inc", "incorporated", "corp", "corporation", "co", "company", "llc", "ltd",
               "limited", "plc", "gmbh", "sa", "ag"}


def person_key(name):
    if name is None:
        return ""
    s = name.casefold()
    if s.count(",") == 1:
        before, after = s.split(",")
        s = after + " " + before
    s = "".join(c if (c.isalpha() or c.isdigit() or c in " -'") else " " for c in s)
    tokens = [t for t in s.split() if len(t) > 1 and t not in _PERSON_DROP]
    return " ".join(tokens)


def org_key(name):
    if name is None:
        return ""
    s = name.casefold()
    s = "".join(c if (c.isalpha() or c.isdigit()) else " " for c in s)
    tokens = s.split()
    if tokens and tokens[0] == "the":
        tokens = tokens[1:]
    while tokens and tokens[-1] in _ORG_SUFFIX:
        tokens.pop()
    return " ".join(tokens)


# ---------------------------------------------------------------- columns

_NAME_COLS = {"name", "full_name", "person", "person_name", "contact", "contact_name", "employee"}
_ORG_COLS = {"company", "company_name", "organization", "organisation", "org", "employer", "account",
             "account_name", "counterparty", "vendor"}
_PEOPLE_COLS = {"originator", "owner", "manager", "assignee", "assigned_to", "rep", "sales_rep",
                "account_manager", "author", "approver", "reviewer", "lead", "sponsor"}


def _norm(col):
    return re.sub(r"[^a-z0-9]+", "_", col.lower()).strip("_")


def column_roles(columns, rows):
    names = [_norm(c) for c in columns]

    def first(pred):
        for i, n in enumerate(names):
            if pred(i, n):
                return i
        return None

    email = first(lambda i, n: "email" in n and all("@" in r[i] for r in rows if r[i]))
    name = first(lambda i, n: n in _NAME_COLS)
    fi = first(lambda i, n: n == "first_name")
    la = first(lambda i, n: n == "last_name")
    if fi is None or la is None:
        fi = la = None
    org = first(lambda i, n: n in _ORG_COLS)
    others = {email, name, fi, la, org}
    people = [i for i, n in enumerate(names)
              if (n in _PEOPLE_COLS or n.endswith("_by")) and i not in others]
    return {"email": email, "name": name, "first": fi, "last": la, "org": org, "people": people}


# ---------------------------------------------------------------- resolve

def _member(kind, member_kind, member_ref, source_id, name, email):
    return {"kind": kind, "member_kind": member_kind, "member_ref": member_ref,
            "source_id": source_id, "name": name, "email": email}


def _party_name(ms):
    names = [m["name"] for m in ms if m["name"] is not None]
    if names:
        best = None
        best_score = None
        for i, n in enumerate(names):
            score = (names.count(n), len(n.split()), -i)
            if best_score is None or score > best_score:
                best, best_score = n, score
        return best
    for m in ms:
        if m["email"] is not None:
            return m["email"]
    return None


def _distinct(values):
    out = []
    for v in values:
        if v is not None and v not in out:
            out.append(v)
    return out


def resolve_parties(participants, entities, tables, *, model=None, call=None, cache_dir=None,
                    reserved=(), repo_root="."):
    fp_records = _load("fp-records", repo_root)
    record_loader = _load("record-loader", repo_root)

    members = []
    link_pid = []  # participant_id an entity member names, else None
    name_linkable = []

    for p in participants:
        pid = p.get("participant_id")
        if pid.startswith("document:"):
            continue
        members.append(_member("person", "participant", pid, None, p.get("display_name"), p.get("email")))
        link_pid.append(None)
        name_linkable.append(p.get("display_name") != p.get("email"))

    for e in entities:
        et = e.get("entity_type").casefold()
        if et == "person":
            kind = "person"
        elif et in ("organization", "organisation", "company"):
            kind = "organization"
        else:
            continue
        members.append(_member(kind, "entity", e.get("entity_key"), None, e.get("name"), None))
        link_pid.append(e.get("participant_id"))
        name_linkable.append(True)

    for t in tables:
        columns = t.get("columns")
        rows = t.get("rows")
        entity = t.get("entity")
        sid = t.get("source_id")
        roles = column_roles(columns, rows)

        def cell(row, i):
            return row[i] if i is not None else None

        for n, row in enumerate(rows, 1):
            em = cell(row, roles["email"])
            nm = cell(row, roles["name"])
            fi = cell(row, roles["first"])
            la = cell(row, roles["last"])
            if em or nm or (fi and la):
                name = nm if nm else (fi + " " + la if (fi and la) else None)
                members.append(_member("person", "table_row", f"{entity}:{n}", sid, name, em if em else None))
                link_pid.append(None)
                name_linkable.append(True)
            og = cell(row, roles["org"])
            if og:
                members.append(_member("organization", "table_row", f"{entity}:{n}:org", sid, og, None))
                link_pid.append(None)
                name_linkable.append(True)
            for i in roles["people"]:
                v = row[i]
                if v:
                    ref = f"{entity}:{n}:{columns[i]}"
                    if "@" in v:
                        members.append(_member("person", "table_row", ref, sid, None, v))
                    else:
                        members.append(_member("person", "table_row", ref, sid, v, None))
                    link_pid.append(None)
                    name_linkable.append(True)

    parent = list(range(len(members)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    by_email = {}
    by_pkey = {}
    by_okey = {}
    by_pid = {}
    for i, m in enumerate(members):
        if m["member_kind"] == "participant":
            by_pid[m["member_ref"]] = i
        if m["kind"] == "person":
            if m["email"] is not None:
                k = m["email"].casefold()
                if k in by_email:
                    union(by_email[k], i)
                else:
                    by_email[k] = i
            if name_linkable[i]:
                k = person_key(m["name"])
                if len(k.split()) >= 2:
                    if k in by_pkey:
                        union(by_pkey[k], i)
                    else:
                        by_pkey[k] = i
        else:
            k = org_key(m["name"])
            if k:
                if k in by_okey:
                    union(by_okey[k], i)
                else:
                    by_okey[k] = i
    for i, pid in enumerate(link_pid):
        if pid is not None and pid in by_pid:
            j = by_pid[pid]
            if members[j]["kind"] == members[i]["kind"]:
                union(i, j)

    def groups():
        order = []
        idx = {}
        for i in range(len(members)):
            r = find(i)
            if r not in idx:
                idx[r] = len(order)
                order.append([])
            order[idx[r]].append(i)
        return order

    parties = groups()

    if model is not None and len(parties) >= 2:
        if call is None:
            call = _load("llm-client", repo_root).call
        for start in range(0, len(parties), BATCH):
            batch = parties[start:start + BATCH]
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
            for grp in _get(result, "groups") or []:
                if _get(grp, "confidence") < MIN_CONFIDENCE:
                    continue
                nums = []
                for x in _get(grp, "members") or []:
                    if 1 <= x <= len(batch) and x not in nums:
                        nums.append(x)
                if not nums:
                    continue
                kind = members[batch[nums[0] - 1][0]]["kind"]
                chosen = [x for x in nums
                          if members[batch[x - 1][0]]["kind"] == kind and x not in used]
                used.update(chosen)
                if len(chosen) >= 2:
                    head = batch[chosen[0] - 1][0]
                    for x in chosen[1:]:
                        union(head, batch[x - 1][0])
        parties = groups()

    party_dicts = []
    for g in parties:
        ms = [members[i] for i in g]
        kind = ms[0]["kind"]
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
        party_id = "p" + hashlib.sha256((kind + "|" + k).encode("utf-8")).hexdigest()[:12]
        email = next((m["email"] for m in ms if m["email"] is not None), None)
        party_dicts.append({"party_id": party_id, "kind": kind, "name": _party_name(ms),
                            "email": email, "members": ms})

    used_names = set(reserved)
    names = []
    for base in FIXED:
        nm = base
        i = 2
        while nm in used_names:
            nm = f"{base}_{i}"
            i += 1
        used_names.add(nm)
        names.append(nm)
    party_t, member_t = names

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
            fp_records.EntityType(name=party_t, description=None, primary_key=["party_id"],
                                  fields=party_fields, source_ids=list(source_ids)),
            fp_records.EntityType(name=member_t, description=None, primary_key=["member_kind", "member_ref"],
                                  fields=member_fields, source_ids=list(source_ids)),
        ],
        relationships=[
            fp_records.Relationship(name="party_member_party_id", from_entity=member_t, from_fields=["party_id"],
                                    to_entity=party_t, to_fields=["party_id"], nullable=False),
        ],
    )

    party_rows = [[p["party_id"], p["kind"], p["name"], p["email"], str(len(p["members"]))]
                  for p in party_dicts]
    member_rows = [[m["member_kind"], m["member_ref"], p["party_id"], m["source_id"], m["name"], m["email"]]
                   for p in party_dicts for m in p["members"]]

    batches = [
        record_loader.RowBatch(entity=party_t, columns=[f.name for f in party_fields],
                               types=[f.type for f in party_fields], rows=party_rows, provenance=[]),
        record_loader.RowBatch(entity=member_t, columns=[f.name for f in member_fields],
                               types=[f.type for f in member_fields], rows=member_rows, provenance=[]),
    ]

    return PartyBuild(model=logical, batches=batches, parties=party_dicts)
