"""Cross Checker: checks conversation claims against table rows with a model."""

import importlib.util
import os
import re
import sys
from pathlib import Path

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
_WS = re.compile(r"\s+")


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def norm(t):
    return _WS.sub(" ", t.casefold()).strip()


def _empty(cell):
    return cell is None or cell == ""


def _cell(row, i):
    return row[i] if i < len(row) else None


def label_columns(rows, width):
    result = []
    for i in range(width):
        cells = [_cell(row, i) for row in rows]
        cells = [c for c in cells if not _empty(c)]
        if not cells:
            continue
        if not all(any(ch.isalpha() for ch in c) for c in cells):
            continue
        normed = [norm(c) for c in cells]
        if len(set(normed)) != len(normed):
            continue
        result.append(i)
    return result


def _bounded_in(needle, hay):
    start = hay.find(needle)
    while start != -1:
        end = start + len(needle)
        left_ok = start == 0 or not hay[start - 1].isalnum()
        right_ok = end == len(hay) or not hay[end].isalnum()
        if left_ok and right_ok:
            return True
        start = hay.find(needle, start + 1)
    return False


def _is_checked(claim):
    kind = _get(claim, "kind")
    if kind == "attribute":
        return True
    if kind == "entity":
        etype = _get(claim, "entity_type")
        return etype in CHECK_TYPES or etype in _PARTY_TYPES
    return False


def _party_refs(claim, parties):
    etype = _get(claim, "entity_type")
    if etype not in _PARTY_TYPES:
        return []
    name = norm(_get(claim, "entity_name"))
    refs = []
    for party in parties:
        if _get(party, "kind") != etype:
            continue
        members = _get(party, "members")
        if not any(norm(_get(m, "name")) == name for m in members):
            continue
        for m in members:
            if _get(m, "member_kind") == "table_row":
                refs.append(_get(m, "member_ref"))
    return refs


def _claim_rows(claim, tables, label_cols, parties):
    name = norm(_get(claim, "entity_name"))
    refs = _party_refs(claim, parties)
    found = []
    for ti, table in enumerate(tables):
        entity = table["entity"]
        for ri, row in enumerate(table["rows"]):
            n = ri + 1
            by_label = False
            for ci in label_cols[ti]:
                cell = _cell(row, ci)
                if _empty(cell):
                    continue
                text = norm(cell)
                if len(text) >= 6 and _bounded_in(text, name):
                    by_label = True
                    break
            exact = "%s:%d" % (entity, n)
            by_party = any(r == exact or r.startswith(exact + ":") for r in refs)
            if by_label or by_party:
                found.append((ti, ri))
                if len(found) >= MAX_ROWS:
                    return found
    return found


def _line(n, claim, table, ri):
    text = '%d. Claim: %s "%s"' % (n, _get(claim, "entity_type"), _get(claim, "entity_name"))
    if _get(claim, "kind") == "attribute":
        text += ": %s = %s" % (_get(claim, "subject"), _get(claim, "current_value"))
    row = table["rows"][ri]
    cells = []
    for ci, col in enumerate(table["columns"]):
        cell = _cell(row, ci)
        if not _empty(cell):
            cells.append("%s=%s" % (col, cell))
    text += " | Row %d of %s (%s): %s" % (ri + 1, table["entity"], table["source_id"], "; ".join(cells))
    return text


def _tool_root():
    for parent in Path(os.path.abspath(__file__)).parents:
        if parent.name == "gen":
            return parent.parent
    return None


def _load_dependency(slug, repo_root):
    mod_name = slug.replace("-", "_")
    directory = Path(repo_root) / "gen" / slug
    if not directory.is_dir():
        directory = _tool_root() / "gen" / slug
    path = os.path.realpath(directory / (mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def find_cross_source(claims, tables, parties, *, model, call=None, cache_dir=None, repo_root="."):
    label_cols = [label_columns(t["rows"], len(t["columns"])) for t in tables]
    candidates = []
    for claim in claims:
        if not _is_checked(claim):
            continue
        for ti, ri in _claim_rows(claim, tables, label_cols, parties):
            candidates.append((claim, ti, ri))
    if model is None or not candidates:
        return []
    if call is None:
        call = _load_dependency("llm-client", repo_root).call
    findings = []
    seen = set()
    for start in range(0, len(candidates), BATCH):
        batch = candidates[start:start + BATCH]
        lines = [_line(i + 1, c, tables[ti], ri) for i, (c, ti, ri) in enumerate(batch)]
        result = call(CHECK_PROMPT, "\n".join(lines), CHECK_SCHEMA, model=model, cache_dir=cache_dir)
        for check in _get(result, "checks") or []:
            if _get(check, "verdict") != "disagrees":
                continue
            confidence = _get(check, "confidence")
            if confidence < MIN_CONFIDENCE:
                continue
            n = _get(check, "n")
            if not 1 <= n <= len(batch):
                continue
            claim, ti, ri = batch[n - 1]
            table = tables[ti]
            column = _get(check, "column")
            if column not in table["columns"]:
                continue
            value = _cell(table["rows"][ri], table["columns"].index(column))
            if _empty(value):
                continue
            key = (_get(claim, "claim_key"), table["source_id"], table["entity"], ri + 1)
            if key in seen:
                continue
            seen.add(key)
            findings.append({
                "claim_key": key[0],
                "source_id": table["source_id"],
                "entity": table["entity"],
                "row": ri + 1,
                "column": column,
                "value": value,
                "confidence": confidence,
            })
    return findings
