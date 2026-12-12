"""Cross Checker: checks conversation claims against table rows with a model."""

import importlib.util
import os
import sys

CHECK_TYPES = ("decision", "action_item", "commitment", "risk", "answer")
BATCH = 100
MAX_ROWS = 5
MIN_CONFIDENCE = 0.7

CHECK_PROMPT = (
    "Each numbered line pairs a claim taken from a company's conversations with a row from one of its "
    "tables. For each line decide whether the row is about the same thing as the claim and, if so, "
    "whether it agrees or disagrees with the claim, allowing for different wording, units and formats. "
    "Answer \"unrelated\" when the row is about something else or has nothing to say about the claim. "
    "For \"agrees\" and \"disagrees\", name the column that decides it. Return every line number with "
    "your verdict, the column (empty for \"unrelated\") and your confidence from 0 to 1."
)

CHECK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["checks"],
    "properties": {
        "checks": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["n", "verdict", "column", "confidence"],
                "properties": {
                    "n": {"type": "integer"},
                    "verdict": {"type": "string", "enum": ["agrees", "disagrees", "unrelated"]},
                    "column": {"type": "string"},
                    "confidence": {"type": "number"},
                },
            },
        }
    },
}

_PARTY_TYPES = ("person", "organization")


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _norm(t):
    return " ".join((t or "").casefold().split())


def _filled(cell):
    return cell is not None and cell != ""


def _cell(row, i):
    return row[i] if i < len(row) else None


def label_columns(rows, width):
    result = []
    for i in range(width):
        cells = [_cell(row, i) for row in rows]
        cells = [c for c in cells if _filled(c)]
        if not cells:
            continue
        if not all(any(ch.isalpha() for ch in c) for c in cells):
            continue
        normed = [_norm(c) for c in cells]
        if len(set(normed)) != len(normed):
            continue
        result.append(i)
    return result


def _bounded_in(needle, hay):
    start = hay.find(needle)
    while start != -1:
        end = start + len(needle)
        before_ok = start == 0 or not hay[start - 1].isalnum()
        after_ok = end == len(hay) or not hay[end].isalnum()
        if before_ok and after_ok:
            return True
        start = hay.find(needle, start + 1)
    return False


def _is_checked(claim):
    kind = _get(claim, "kind")
    if kind == "attribute":
        return True
    if kind == "entity":
        et = _get(claim, "entity_type")
        return et in CHECK_TYPES or et in _PARTY_TYPES
    return False


def _party_refs(claim, parties):
    entity_type = _get(claim, "entity_type")
    if entity_type not in _PARTY_TYPES:
        return set()
    name = _norm(_get(claim, "entity_name"))
    refs = set()
    for party in parties:
        if party.get("kind") != entity_type:
            continue
        members = party.get("members") or []
        if not any(_norm(m.get("name")) == name for m in members):
            continue
        for m in members:
            if m.get("member_kind") == "table_row":
                refs.add(m.get("member_ref"))
    return refs


def _claim_rows(claim, tables, labels, parties):
    name = _norm(_get(claim, "entity_name"))
    refs = _party_refs(claim, parties)
    found = []
    for t_index, table in enumerate(tables):
        entity = table["entity"]
        for r_index, row in enumerate(table["rows"]):
            n = r_index + 1
            match = False
            for i in labels[t_index]:
                cell = _cell(row, i)
                if _filled(cell):
                    text = _norm(cell)
                    if len(text) >= 6 and _bounded_in(text, name):
                        match = True
                        break
            if not match and refs:
                if f"{entity}:{n}" in refs or f"{entity}:{n}:org" in refs:
                    match = True
            if match:
                found.append((t_index, r_index))
                if len(found) >= MAX_ROWS:
                    return found
    return found


def _line(n, claim, table, r_index):
    text = f'{n}. Claim: {_get(claim, "entity_type")} "{_get(claim, "entity_name")}"'
    if _get(claim, "kind") == "attribute":
        text += f': {_get(claim, "subject")} = {_get(claim, "current_value")}'
    row = table["rows"][r_index]
    cells = []
    for i, column in enumerate(table["columns"]):
        cell = _cell(row, i)
        if _filled(cell):
            cells.append(f"{column}={cell}")
    text += f' | Row {r_index + 1} of {table["entity"]} ({table["source_id"]}): ' + "; ".join(cells)
    return text


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load_llm_client(repo_root):
    directory = os.path.join(repo_root, "gen", "llm-client")
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", "llm-client")
    path = os.path.realpath(os.path.join(directory, "llm_client.py"))
    existing = sys.modules.get("llm_client")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location("llm_client", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["llm_client"] = module
    spec.loader.exec_module(module)
    return module


def find_cross_source(claims, tables, parties, *, model, call=None, cache_dir=None, repo_root="."):
    labels = [label_columns(t["rows"], len(t["columns"])) for t in tables]
    candidates = []
    for claim in claims:
        if not _is_checked(claim):
            continue
        for t_index, r_index in _claim_rows(claim, tables, labels, parties):
            candidates.append((claim, t_index, r_index))
    if model is None or not candidates:
        return []
    if call is None:
        call = _get(_load_llm_client(repo_root), "call")
    findings = []
    seen = set()
    for start in range(0, len(candidates), BATCH):
        batch = candidates[start:start + BATCH]
        lines = "\n".join(
            _line(n, claim, tables[t_index], r_index)
            for n, (claim, t_index, r_index) in enumerate(batch, 1)
        )
        reply = call(CHECK_PROMPT, lines, CHECK_SCHEMA, model=model, cache_dir=cache_dir)
        for check in _get(reply, "checks") or []:
            if _get(check, "verdict") != "disagrees":
                continue
            confidence = _get(check, "confidence")
            if not confidence >= MIN_CONFIDENCE:
                continue
            n = _get(check, "n")
            if not 1 <= n <= len(batch):
                continue
            claim, t_index, r_index = batch[n - 1]
            table = tables[t_index]
            row = table["rows"][r_index]
            column = _get(check, "column")
            value = None
            for i, name in enumerate(table["columns"]):
                if name == column and _filled(_cell(row, i)):
                    value = row[i]
                    break
            if value is None:
                continue
            key = (_get(claim, "claim_key"), table["source_id"], table["entity"], r_index + 1)
            if key in seen:
                continue
            seen.add(key)
            findings.append({
                "claim_key": key[0],
                "source_id": key[1],
                "entity": key[2],
                "row": key[3],
                "column": column,
                "value": value,
                "confidence": confidence,
            })
    return findings
