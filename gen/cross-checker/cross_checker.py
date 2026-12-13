"""Cross Checker: checks conversation claims against table rows with a model."""

import importlib.util
import os
import re
import sys

CHECK_TYPES = ("decision", "action_item", "commitment", "risk", "answer")
BATCH = 100
MAX_ROWS = 5
MIN_CONFIDENCE = 0.7

CHECK_PROMPT = (
    "Each numbered line pairs a claim taken from a company's conversations with a row from one of its "
    "tables. For each line decide whether the row is about the same thing as the claim and, if so, whether "
    "it agrees or disagrees with the claim, allowing for different wording, units and formats. Use the "
    "quoted words as well as the claim: a claim that says the row's value is wrong, was a mistake or must "
    "change disagrees with the row, even when its words repeat that value (for example \"it was incorrectly "
    "allocated to X\" disagrees with a row that says X). Answer \"unrelated\" when the row is about something "
    "else or has nothing to say about the claim. For \"agrees\" and \"disagrees\", name the column that "
    "decides it. Return every line number with your verdict, the column (empty for \"unrelated\") and your "
    "confidence from 0 to 1."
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
_DEP_NAME = "llm_client"
_DEP_SLUG = "llm-client"


def _norm(t):
    return re.sub(r"\s+", " ", t.casefold()).strip()


def _nonempty(cell):
    return cell is not None and cell.strip() != ""


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def label_columns(rows, width):
    result = []
    for i in range(width):
        cells = [row[i] for row in rows if i < len(row) and _nonempty(row[i])]
        if not cells:
            continue
        if not all(any(c.isalpha() for c in cell) for cell in cells):
            continue
        normed = [_norm(cell) for cell in cells]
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


def _party_refs(claim, parties):
    name = _norm(claim.entity_name)
    refs = []
    for party in parties:
        if party["kind"] != claim.entity_type:
            continue
        members = party["members"]
        if not any(_norm(m["name"] or "") == name for m in members):
            continue
        for m in members:
            if m["member_kind"] == "table_row":
                refs.append(m["member_ref"])
    return refs


def _is_checked(claim):
    if claim.kind == "attribute":
        return True
    return claim.kind == "entity" and (
        claim.entity_type in CHECK_TYPES or claim.entity_type in _PARTY_TYPES
    )


def _claim_rows(claim, tables, labels, parties):
    name = _norm(claim.entity_name)
    refs = _party_refs(claim, parties) if claim.entity_type in _PARTY_TYPES else []
    found = []
    for t_idx, table in enumerate(tables):
        for r_idx, row in enumerate(table["rows"]):
            matched = False
            for i in labels[t_idx]:
                if i < len(row) and _nonempty(row[i]):
                    text = _norm(row[i])
                    if len(text) >= 6 and _bounded_in(text, name):
                        matched = True
                        break
            if not matched and refs:
                prefix = "%s:%d" % (table["entity"], r_idx + 1)
                matched = any(ref == prefix or ref.startswith(prefix + ":") for ref in refs)
            if matched:
                found.append((t_idx, r_idx))
                if len(found) == MAX_ROWS:
                    return found
    return found


def _line(n, claim, table, r_idx, quotes):
    text = '%d. Claim: %s "%s"' % (n, claim.entity_type, claim.entity_name)
    if claim.kind == "attribute":
        text += ": %s = %s" % (claim.subject, claim.current_value)
    if quotes and claim.claim_key in quotes:
        text += ' (said: "%s")' % quotes[claim.claim_key]
    row = table["rows"][r_idx]
    cells = [
        "%s=%s" % (col, row[i])
        for i, col in enumerate(table["columns"])
        if i < len(row) and _nonempty(row[i])
    ]
    text += " | Row %d of %s (%s): %s" % (r_idx + 1, table["entity"], table["source_id"], "; ".join(cells))
    return text


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_llm_client(repo_root):
    base = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    path = os.path.realpath(os.path.join(base, _DEP_NAME + ".py"))
    existing = sys.modules.get(_DEP_NAME)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_NAME, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_NAME] = module
    spec.loader.exec_module(module)
    return module


def find_cross_source(claims, tables, parties, *, model, call=None, cache_dir=None, quotes=None, repo_root="."):
    labels = [label_columns(t["rows"], len(t["columns"])) for t in tables]
    candidates = []
    for claim in claims:
        if not _is_checked(claim):
            continue
        for t_idx, r_idx in _claim_rows(claim, tables, labels, parties):
            candidates.append((claim, t_idx, r_idx))
    if model is None or not candidates:
        return []
    if call is None:
        call = _get(_load_llm_client(repo_root), "call")
    findings = []
    seen = set()
    for start in range(0, len(candidates), BATCH):
        batch = candidates[start:start + BATCH]
        lines = "\n".join(
            _line(n, claim, tables[t_idx], r_idx, quotes)
            for n, (claim, t_idx, r_idx) in enumerate(batch, 1)
        )
        result = call(CHECK_PROMPT, lines, CHECK_SCHEMA, model=model, cache_dir=cache_dir)
        for check in _get(result, "checks") or []:
            n = _get(check, "n")
            if _get(check, "verdict") != "disagrees":
                continue
            if not _get(check, "confidence") >= MIN_CONFIDENCE:
                continue
            if not 1 <= n <= len(batch):
                continue
            claim, t_idx, r_idx = batch[n - 1]
            table = tables[t_idx]
            column = _get(check, "column")
            if column not in table["columns"]:
                continue
            c_idx = table["columns"].index(column)
            row = table["rows"][r_idx]
            if not (c_idx < len(row) and _nonempty(row[c_idx])):
                continue
            key = (claim.claim_key, table["source_id"], table["entity"], r_idx + 1)
            if key in seen:
                continue
            seen.add(key)
            findings.append({
                "claim_key": claim.claim_key,
                "source_id": table["source_id"],
                "entity": table["entity"],
                "row": r_idx + 1,
                "column": column,
                "value": row[c_idx],
                "confidence": _get(check, "confidence"),
            })
    return findings
