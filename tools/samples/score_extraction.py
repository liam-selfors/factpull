#!/usr/bin/env python3
"""score_extraction.py: score a built Factpull database against an answer key.

HAND-AUTHORED SAMPLE TOOL, not a spec-driven component. Opens the DuckDB
file a `factpull build` wrote (read-only), reads its `entity`, `fact`,
`entity_link` and `message`/`conversation` tables, and checks the
expected and noise items of an answer key (see
examples/conversations/answer-key.json for the matching rules; an item
whose types are ["*"] matches entities of any type).

Usage: score_extraction.py DATABASE.duckdb ANSWER_KEY.json [--verbose]
Prints one line per item, then
`recall <found>/<expected> (<pct>%), noise <n>, facts <f> (<by type>)`.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict

import duckdb


def _groups_match(text: str, groups: list[list[str]]) -> bool:
    t = text.lower()
    return all(any(alt.lower() in t for alt in group) for group in groups)


def load(db: str):
    con = duckdb.connect(db, read_only=True)
    entities = {}
    for key, etype, name, pid in con.execute(
            "select entity_key, entity_type, name, participant_id from main.entity").fetchall():
        entities[key] = {"type": etype, "name": name, "participant": pid, "text": name, "sources": set()}
    rows = con.execute(
        "select f.entity_type, f.entity_name, f.kind, f.attribute, f.value, f.source_id "
        "from main.fact f").fetchall()
    by_name = {(e["type"], e["name"].casefold()): k for k, e in entities.items()}
    for etype, ename, kind, attr, value, source in rows:
        key = by_name.get((etype, ename.casefold()))
        if key is None:
            continue
        entities[key]["sources"].add(source)
        if kind == "attribute":
            entities[key]["text"] += f" | {attr} {value}"
    links = defaultdict(list)
    for a, rel, b in con.execute(
            "select from_entity_key, relation, to_entity_key from main.entity_link").fetchall():
        links[a].append((rel, b))
    return entities, links, len(rows), Counter(e["type"] for e in entities.values())


def main(argv: list[str]) -> int:
    db, key_path = argv[0], argv[1]
    verbose = "--verbose" in argv
    key = json.loads(open(key_path, encoding="utf-8").read())
    entities, links, nfacts, types = load(db)
    found = 0
    for item in key["expected"]:
        hits = []
        for k, e in entities.items():
            if item["types"] != ["*"] and e["type"] not in item["types"]:
                continue
            if item.get("source") and e["sources"] and item["source"] not in e["sources"]:
                continue
            if not _groups_match(e["text"], item["all"]):
                continue
            link = item.get("link")
            if link and not any(rel == link["relation"] and _groups_match(entities[b]["text"], link["all"])
                                for rel, b in links.get(k, [])):
                continue
            hits.append(e["name"])
        found += bool(hits)
        print(f"{'FOUND' if hits else 'MISS '} {item['id']}" + (f"  <- {hits[0]}" if hits and verbose else ""))
    noise = 0
    for item in key["noise"]:
        hits = [e["name"] for e in entities.values()
                if (item["types"] == ["*"] or e["type"] in item["types"])
                and any(re.search(r"(?<!\w)" + re.escape(a.lower()) + r"(?!\w)", e["name"].lower()) if a else True
                        for a in item["any"])
                and (not item.get("no_participant") or e["participant"] is None)
                and (not item.get("single_word") or " " not in e["name"].strip())]
        noise += len(hits)
        print(f"NOISE {item['id']}: {len(hits)}" + (f"  {hits}" if hits and verbose else ""))
    n = len(key["expected"])
    summary = ", ".join(f"{t} {c}" for t, c in types.most_common())
    print(f"recall {found}/{n} ({100 * found // n}%), noise {noise}, facts {nfacts} (entities: {summary})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
