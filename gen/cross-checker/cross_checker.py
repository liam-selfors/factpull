"""Cross Checker: checks conversation claims against table rows with a model."""

import importlib.util
import re
import sys
from pathlib import Path

CHECK_TYPES = ("decision", "action_item", "commitment", "risk", "answer")
BATCH = 100
MAX_ROWS = 5
MIN_CONFIDENCE = 0.7

CHECK_PROMPT = (
    "Each numbered line pairs a claim taken from a company's conversations with a row from one of "
    "its tables. For each line decide whether the row is about the same thing as the claim and, if "
    "so, whether it agrees or disagrees with the claim, allowing for different wording, units and "
    "formats. Use the quoted words as well as the claim: a claim that says the row's value is wrong, "
    "was a mistake or must change disagrees with the row. Answer \"unrelated\" when the row is about "
    "something else or has nothing to say about the claim. For \"agrees\" and \"disagrees\", name "
    "the column that decides it. Return every line number with your verdict, the column (empty for "
    "\"unrelated\") and your confidence from 0 to 1."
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


def _norm(t):
    return re.sub(r"\s+", " ", (t or "").casefold()).strip()


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _load_dependency(repo_root, slug, module_name):
    directory = Path(repo_root) / "gen" / slug
    if not directory.is_dir():
        here = Path(__file__).resolve()
        gen_dir = next(p for p in here.parents if p.name == "gen")
        directory = gen_dir.parent / "gen" / slug
    path = (directory / (module_name + ".py")).resolve()
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def label_columns(rows, width):
    result = []
    for i in range(width):
        cells = [c for row in rows for c in row[i:i + 1] if c]
        if not cells:
            continue
        if not all(any(ch.isalpha() for ch in c) for c in cells):
            continue
        normed = [_norm(c) for c in cells]
        if len(set(normed)) != len(normed):
            continue
        result.append(i)
    return result


def _is_checked(claim):
    kind = claim.kind
    if kind == "attribute":
        return True
    return kind == "entity" and (claim.entity_type in CHECK_TYPES or claim.entity_type in _PARTY_TYPES)


def _party_refs(claim, parties):
    refs = []
    if claim.entity_type not in _PARTY_TYPES:
        return refs
    name = _norm(claim.entity_name)
    for party in parties:
        if party["kind"] != claim.entity_type:
            continue
        members = party["members"]
        if not any(_norm(m["name"]) == name for m in members):
            continue
        for m in members:
            if m["member_kind"] == "table_row":
                refs.append(m["member_ref"])
    return refs


def _label_match(row, label_cols, name):
    for i in label_cols:
        for cell in row[i:i + 1]:
            text = _norm(cell)
            if len(text) < 6:
                continue
            if re.search(r"(?<![^\W_])" + re.escape(text) + r"(?![^\W_])", name):
                return True
    return False


def _claim_rows(claim, tables, labels, parties):
    name = _norm(claim.entity_name)
    refs = _party_refs(claim, parties)
    found = []
    for t_index, table in enumerate(tables):
        entity = table["entity"]
        for r_index, row in enumerate(table["rows"]):
            n = r_index + 1
            by_label = _label_match(row, labels[t_index], name)
            by_party = any(
                ref == "%s:%d" % (entity, n) or ref.startswith("%s:%d:" % (entity, n)) for ref in refs
            )
            if by_label or by_party:
                found.append((t_index, r_index))
                if len(found) >= MAX_ROWS:
                    return found
    return found


def _line(n, claim, table, r_index, quotes):
    text = '%d. Claim: %s "%s"' % (n, claim.entity_type, claim.entity_name)
    if claim.kind == "attribute":
        text += ": %s = %s" % (claim.subject, claim.current_value)
    if quotes and claim.claim_key in quotes:
        text += ' (said: "%s")' % quotes[claim.claim_key]
    row = table["rows"][r_index]
    cells = "; ".join("%s=%s" % (col, cell) for col, cell in zip(table["columns"], row) if cell)
    text += " | Row %d of %s (%s): %s" % (r_index + 1, table["entity"], table["source_id"], cells)
    return text


def find_cross_source(claims, tables, parties, *, model, call=None, cache_dir=None, quotes=None,
                      repo_root="."):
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
        call = getattr(_load_dependency(repo_root, "llm-client", "llm_client"), "call")
    findings = []
    seen = set()
    for start in range(0, len(candidates), BATCH):
        batch = candidates[start:start + BATCH]
        lines = "\n".join(
            _line(i + 1, claim, tables[t_index], r_index, quotes)
            for i, (claim, t_index, r_index) in enumerate(batch)
        )
        result = call(CHECK_PROMPT, lines, CHECK_SCHEMA, model=model, cache_dir=cache_dir)
        for check in _get(result, "checks"):
            if _get(check, "verdict") != "disagrees":
                continue
            confidence = _get(check, "confidence")
            if confidence < MIN_CONFIDENCE:
                continue
            n = _get(check, "n")
            if not 1 <= n <= len(batch):
                continue
            claim, t_index, r_index = batch[n - 1]
            table = tables[t_index]
            row = table["rows"][r_index]
            column = _get(check, "column")
            value = next((cell for col, cell in zip(table["columns"], row) if col == column and cell), None)
            if value is None:
                continue
            key = (claim.claim_key, table["source_id"], table["entity"], r_index + 1)
            if key in seen:
                continue
            seen.add(key)
            findings.append({
                "claim_key": claim.claim_key,
                "source_id": table["source_id"],
                "entity": table["entity"],
                "row": r_index + 1,
                "column": column,
                "value": value,
                "confidence": confidence,
            })
    return findings
