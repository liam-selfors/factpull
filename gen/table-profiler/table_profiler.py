"""Table profiler: names, types, keys and inclusion dependencies for tables of text cells."""

import datetime
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field


@dataclass(eq=True)
class ColumnProfile:
    name: str
    source_name: str
    type: str
    nullable: bool
    null_count: int
    distinct_count: int
    max_length: int
    unique: bool


@dataclass(eq=True)
class TableProfile:
    name: str
    source_id: str
    row_count: int
    columns: list
    primary_key: list
    full_name: str = field(default="", compare=False)


@dataclass(eq=True)
class Inclusion:
    from_table: str
    from_column: str
    to_table: str
    to_column: str


_CAMEL = re.compile(r"([a-z0-9])([A-Z])")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_INT_RE = re.compile(r"[+-]?[0-9]+")
_DEC_RE = re.compile(r"[+-]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)")
_DATE_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_TS_RE = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]([0-9]{2}):([0-9]{2})"
    r"(?::([0-9]{2}))?(?:\.[0-9]+)?"
    r"(Z|[+-]([0-9]{2}):([0-9]{2}))?"
)
_INT_TYPES = ("integer", "bigint")
_STRING_SIZES = (16, 64, 256, 1024, 4096)


def _normalize_core(text):
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = _CAMEL.sub(r"\1_\2", text)
    text = text.lower()
    text = _NON_ALNUM.sub("_", text)
    text = text.strip("_")
    if text[:1].isdigit():
        text = "c_" + text
    return text


def shorten_name(name: str) -> str:
    if len(name) <= 63:
        return name
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return name[:54] + "_" + digest


def normalize_name(text: str, position: int) -> str:
    result = _normalize_core(text)
    if not result:
        result = "column_%d" % position
    return shorten_name(result)


def _valid_date(y, m, d):
    try:
        datetime.date(int(y), int(m), int(d))
    except ValueError:
        return False
    return True


def _is_date(value):
    m = _DATE_RE.fullmatch(value)
    return m is not None and _valid_date(*m.groups())


def _timestamp_kind(value):
    """Return None if not a valid timestamp, else True if it has an offset."""
    m = _TS_RE.fullmatch(value)
    if m is None:
        return None
    y, mo, d, hh, mi, ss, tz, oh, om = m.groups()
    if not _valid_date(y, mo, d):
        return None
    if int(hh) > 23 or int(mi) > 59:
        return None
    if ss is not None and int(ss) > 59:
        return None
    if oh is not None and (int(oh) > 23 or int(om) > 59):
        return None
    return tz is not None


def infer_type(values: list) -> str:
    vals = [v for v in values if v is not None]
    if not vals:
        return "string(16)"
    if all(v.lower() in ("true", "false", "yes", "no") for v in vals):
        return "boolean"
    if all(_INT_RE.fullmatch(v) for v in vals):
        nums = [int(v) for v in vals]
        if all(-2147483648 <= n <= 2147483647 for n in nums):
            return "integer"
        if all(-9223372036854775808 <= n <= 9223372036854775807 for n in nums):
            return "bigint"
        return "decimal(38,0)"
    if all(_DEC_RE.fullmatch(v) for v in vals):
        before = 0
        after = 0
        for v in vals:
            body = v.lstrip("+-")
            if "." in body:
                b, a = body.split(".", 1)
            else:
                b, a = body, ""
            before = max(before, len(b))
            after = max(after, len(a))
        p = max(before, 1) + after
        if p > 38:
            return "float64"
        return "decimal(%d,%d)" % (p, after)
    if all(_is_date(v) for v in vals):
        return "date"
    kinds = [_timestamp_kind(v) for v in vals]
    if all(k is not None for k in kinds):
        if all(kinds):
            return "timestamp_tz"
        if not any(kinds):
            return "timestamp"
    longest = max(len(v) for v in vals)
    for n in _STRING_SIZES:
        if n >= longest:
            return "string(%d)" % n
    return "string"


def _full(profile):
    return profile.full_name or profile.name


def _id_names(full):
    stem = full[:-1] if full.endswith("s") else full
    return {shorten_name(full + "_id"), shorten_name(stem + "_id")}


def _is_key_type(type_name):
    return type_name in _INT_TYPES or type_name.startswith("string(")


def profile_table(name: str, source_id: str, columns: list, rows: list) -> TableProfile:
    full = _normalize_core(name) or "table"
    table_name = shorten_name(full)

    names = []
    seen = set()
    for i, header in enumerate(columns):
        base = normalize_name(header, i + 1)
        candidate = base
        k = 2
        while candidate in seen:
            candidate = shorten_name("%s_%d" % (base, k))
            k += 1
        seen.add(candidate)
        names.append(candidate)

    row_count = len(rows)
    col_profiles = []
    for i, col_name in enumerate(names):
        values = [row[i] for row in rows]
        non_null = [v for v in values if v is not None]
        null_count = row_count - len(non_null)
        distinct = len(set(non_null))
        type_name = infer_type(values)
        unique = (
            null_count == 0
            and row_count >= 1
            and distinct == row_count
            and _is_key_type(type_name)
        )
        col_profiles.append(
            ColumnProfile(
                name=col_name,
                source_name=columns[i],
                type=type_name,
                nullable=null_count > 0,
                null_count=null_count,
                distinct_count=distinct,
                max_length=max((len(v) for v in non_null), default=0),
                unique=unique,
            )
        )

    candidates = [c.name for c in col_profiles if c.unique]
    id_names = _id_names(full)
    primary_key = []
    if "id" in candidates:
        primary_key = ["id"]
    else:
        named = [c for c in candidates if c in id_names]
        if named:
            primary_key = [named[0]]
        else:
            generic = [
                c for c in candidates if c.endswith("_id") or c in ("code", "key")
            ]
            if generic:
                primary_key = [generic[0]]

    return TableProfile(
        name=table_name,
        source_id=source_id,
        row_count=row_count,
        columns=col_profiles,
        primary_key=primary_key,
        full_name=full,
    )


def _is_row_count(values, row_count):
    if not all(_INT_RE.fullmatch(v) for v in values):
        return False
    return {int(v) for v in values} == set(range(1, row_count + 1))


def find_relationships(profiles: list, rows_by_table: dict) -> list:
    parents = []
    for idx, p in enumerate(profiles):
        if len(p.primary_key) != 1:
            continue
        key = p.primary_key[0]
        pos = [c.name for c in p.columns].index(key)
        key_col = p.columns[pos]
        rows = rows_by_table[p.name]
        values = [row[pos] for row in rows]
        parents.append(
            (
                idx,
                p,
                key_col,
                set(values),
                _is_row_count(values, p.row_count),
                _id_names(_full(p)),
            )
        )

    results = []
    for t_idx, t in enumerate(profiles):
        rows = rows_by_table[t.name]
        for pos, col in enumerate(t.columns):
            if col.name in t.primary_key:
                continue
            col_int = col.type in _INT_TYPES
            col_str = col.type.startswith("string(")
            col_values = None
            passing = []
            for p_idx, p, key_col, key_values, row_count_key, id_names in parents:
                if p_idx == t_idx:
                    continue
                key_int = key_col.type in _INT_TYPES
                key_str = key_col.type.startswith("string(")
                if not ((col_int and key_int) or (col_str and key_str)):
                    continue
                if col_values is None:
                    col_values = {row[pos] for row in rows if row[pos] is not None}
                if col_values and col_values <= key_values:
                    passing.append((p, key_col, row_count_key, id_names))

            name_matches = [x for x in passing if col.name in x[3]]
            chosen = None
            if len(name_matches) == 1:
                chosen = name_matches[0]
            elif name_matches:
                same_source = [x for x in name_matches if x[0].source_id == t.source_id]
                if len(same_source) == 1:
                    chosen = same_source[0]
            else:
                left = [x for x in passing if not x[2]]
                if len(left) == 1:
                    chosen = left[0]
            if chosen is not None:
                results.append(
                    Inclusion(
                        from_table=t.name,
                        from_column=col.name,
                        to_table=chosen[0].name,
                        to_column=chosen[1].name,
                    )
                )

    results.sort(key=lambda inc: (inc.from_table, inc.from_column))
    return results
