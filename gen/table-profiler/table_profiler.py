"""Table Profiler: column names, logical types, keys and inclusion dependencies."""

import datetime
import re
import unicodedata
from dataclasses import dataclass, field

__all__ = [
    "ColumnProfile",
    "TableProfile",
    "Inclusion",
    "normalize_name",
    "infer_type",
    "profile_table",
    "find_relationships",
]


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
    columns: list = field(default_factory=list)
    primary_key: list = field(default_factory=list)


@dataclass(eq=True)
class Inclusion:
    from_table: str
    from_column: str
    to_table: str
    to_column: str


# ---------------------------------------------------------------- names

_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _normalize(text):
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii")
    split = _CAMEL_RE.sub(r"\1_\2", ascii_text)
    lowered = split.lower()
    replaced = _NON_ALNUM_RE.sub("_", lowered)
    stripped = replaced.strip("_")
    if stripped and stripped[0].isdigit():
        stripped = "c_" + stripped
    return stripped


def normalize_name(text, position):
    result = _normalize(text)
    if not result:
        return "column_%d" % position
    return result


def _normalize_table_name(text):
    result = _normalize(text)
    if not result:
        return "table"
    return result


# ---------------------------------------------------------------- types

_BOOL_WORDS = frozenset(["true", "false", "yes", "no"])
_INT_RE = re.compile(r"[+-]?[0-9]+")
_DEC_RE = re.compile(r"[+-]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)")
_DATE_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_TS_RE = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]([0-9]{2}):([0-9]{2})"
    r"(?::([0-9]{2})(?:\.[0-9]+)?)?"
    r"(Z|[+-][0-9]{2}:[0-9]{2})?"
)

_INT32_MIN, _INT32_MAX = -2147483648, 2147483647
_INT64_MIN, _INT64_MAX = -9223372036854775808, 9223372036854775807
_STRING_SIZES = (16, 64, 256, 1024, 4096)


def _valid_date(y, m, d):
    try:
        datetime.date(int(y), int(m), int(d))
    except ValueError:
        return False
    return True


def _is_date(v):
    m = _DATE_RE.fullmatch(v)
    return m is not None and _valid_date(*m.groups())


def _timestamp_kind(v):
    """Return 'tz', 'naive', or None when v is not a valid timestamp."""
    m = _TS_RE.fullmatch(v)
    if m is None:
        return None
    y, mo, d, hh, mm, ss, off = m.groups()
    try:
        datetime.datetime(int(y), int(mo), int(d), int(hh), int(mm),
                          int(ss) if ss is not None else 0)
    except ValueError:
        return None
    if off is None:
        return "naive"
    if off != "Z" and (int(off[1:3]) > 23 or int(off[4:6]) > 59):
        return None
    return "tz"


def infer_type(values):
    vals = [v for v in values if v is not None]

    # Rule 1
    if not vals:
        return "string(16)"

    # Rule 2
    if all(v.lower() in _BOOL_WORDS for v in vals):
        return "boolean"

    # Rule 3
    if all(_INT_RE.fullmatch(v) for v in vals):
        nums = [int(v) for v in vals]
        lo, hi = min(nums), max(nums)
        if lo >= _INT32_MIN and hi <= _INT32_MAX:
            return "integer"
        if lo >= _INT64_MIN and hi <= _INT64_MAX:
            return "bigint"
        return "decimal(38,0)"

    # Rule 4
    if all(_DEC_RE.fullmatch(v) for v in vals):
        max_before = 0
        max_after = 0
        for v in vals:
            body = v.lstrip("+-")
            before, _, after = body.partition(".")
            if len(before) > max_before:
                max_before = len(before)
            if len(after) > max_after:
                max_after = len(after)
        p = max(max_before, 1) + max_after
        if p > 38:
            return "float64"
        return "decimal(%d,%d)" % (p, max_after)

    # Rule 5
    if all(_is_date(v) for v in vals):
        return "date"

    # Rule 6
    kinds = set()
    for v in vals:
        kind = _timestamp_kind(v)
        if kind is None:
            kinds = None
            break
        kinds.add(kind)
    if kinds is not None:
        if kinds == {"tz"}:
            return "timestamp_tz"
        if kinds == {"naive"}:
            return "timestamp"

    # Rule 7
    longest = max(len(v) for v in vals)
    for n in _STRING_SIZES:
        if n >= longest:
            return "string(%d)" % n
    return "string"


# ---------------------------------------------------------------- profiles

def _is_string_n(t):
    return t.startswith("string(")


def _key_type(t):
    return t in ("integer", "bigint") or _is_string_n(t)


def _dedupe(names):
    seen = {}
    result = []
    for n in names:
        count = seen.get(n, 0) + 1
        seen[n] = count
        result.append(n if count == 1 else "%s_%d" % (n, count))
    return result


def _strip_s(name):
    return name[:-1] if name.endswith("s") else name


def profile_table(name, source_id, columns, rows):
    table_name = _normalize_table_name(name)
    col_names = _dedupe(
        [normalize_name(c, i + 1) for i, c in enumerate(columns)]
    )
    row_count = len(rows)

    profiles = []
    for i, (col_name, source_name) in enumerate(zip(col_names, columns)):
        values = [row[i] for row in rows]
        non_null = [v for v in values if v is not None]
        null_count = row_count - len(non_null)
        distinct_count = len(set(non_null))
        max_length = max((len(v) for v in non_null), default=0)
        col_type = infer_type(values)
        unique = (
            null_count == 0
            and row_count >= 1
            and distinct_count == row_count
            and _key_type(col_type)
        )
        profiles.append(
            ColumnProfile(
                name=col_name,
                source_name=source_name,
                type=col_type,
                nullable=null_count > 0,
                null_count=null_count,
                distinct_count=distinct_count,
                max_length=max_length,
                unique=unique,
            )
        )

    candidates = [c.name for c in profiles if c.unique]
    primary_key = []
    if "id" in candidates:
        primary_key = ["id"]
    else:
        table_keys = (table_name + "_id", _strip_s(table_name) + "_id")
        named = [c for c in candidates if c in table_keys]
        if named:
            primary_key = [named[0]]
        else:
            generic = [
                c for c in candidates
                if c.endswith("_id") or c in ("code", "key")
            ]
            if generic:
                primary_key = [generic[0]]

    return TableProfile(
        name=table_name,
        source_id=source_id,
        row_count=row_count,
        columns=profiles,
        primary_key=primary_key,
    )


# ---------------------------------------------------------------- relationships

def _types_compatible(a, b):
    ints = ("integer", "bigint")
    if a in ints and b in ints:
        return True
    return _is_string_n(a) and _is_string_n(b)


def find_relationships(profiles, rows_by_table):
    # Value sets of every single-column primary key.
    targets = []
    for p in profiles:
        if len(p.primary_key) != 1:
            continue
        key = p.primary_key[0]
        idx = [c.name for c in p.columns].index(key)
        key_type = p.columns[idx].type
        key_values = {
            row[idx] for row in rows_by_table[p.name] if row[idx] is not None
        }
        targets.append((p.name, key, key_type, key_values))

    results = []
    for t in profiles:
        rows = rows_by_table[t.name]
        for i, col in enumerate(t.columns):
            if col.name in t.primary_key:
                continue
            candidates = [
                tg for tg in targets
                if tg[0] != t.name and _types_compatible(col.type, tg[2])
            ]
            if not candidates:
                continue
            col_values = {row[i] for row in rows if row[i] is not None}
            if not col_values:
                continue
            passing = [tg for tg in candidates if col_values <= tg[3]]
            chosen = None
            for tg in passing:
                if col.name in (tg[0] + "_id", _strip_s(tg[0]) + "_id"):
                    chosen = tg
                    break
            if chosen is None and len(passing) == 1:
                chosen = passing[0]
            if chosen is not None:
                results.append(
                    Inclusion(
                        from_table=t.name,
                        from_column=col.name,
                        to_table=chosen[0],
                        to_column=chosen[1],
                    )
                )

    results.sort(key=lambda inc: (inc.from_table, inc.from_column))
    return results
