"""Table profiler: column names, logical types, keys and inclusion dependencies."""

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


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------

_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def shorten_name(name):
    if len(name) <= 63:
        return name
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return name[:54] + "_" + digest


def _normalize_unshortened(text):
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii")
    ascii_text = _CAMEL_RE.sub(r"\1_\2", ascii_text)
    lowered = ascii_text.lower()
    result = _NON_ALNUM_RE.sub("_", lowered).strip("_")
    if result and result[0].isdigit():
        result = "c_" + result
    return result


def normalize_name(text, position):
    result = _normalize_unshortened(text)
    if not result:
        result = "column_%d" % position
    return shorten_name(result)


def _strip_trailing_s(name):
    return name[:-1] if name.endswith("s") else name


def _id_names(full):
    return (
        shorten_name(full + "_id"),
        shorten_name(_strip_trailing_s(full) + "_id"),
    )


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

_BOOL_WORDS = frozenset(("true", "false", "yes", "no"))
_INT_RE = re.compile(r"^[+-]?[0-9]+$")
_DEC_RE = re.compile(r"^[+-]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)$")
_DATE_RE = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})$")
_TS_RE = re.compile(
    r"^([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]"
    r"([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?(\.[0-9]+)?"
    r"(Z|[+-]([0-9]{2}):([0-9]{2}))?$"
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


def _infer_integer(values):
    nums = [int(v) for v in values]
    if all(_INT32_MIN <= n <= _INT32_MAX for n in nums):
        return "integer"
    if all(_INT64_MIN <= n <= _INT64_MAX for n in nums):
        return "bigint"
    return "decimal(38,0)"


def _infer_decimal(values):
    before = 1
    scale = 0
    for v in values:
        body = v.lstrip("+-")
        if "." in body:
            whole, frac = body.split(".", 1)
        else:
            whole, frac = body, ""
        before = max(before, len(whole))
        scale = max(scale, len(frac))
    precision = before + scale
    if precision > 38:
        return "float64"
    return "decimal(%d,%d)" % (precision, scale)


def _timestamp_kind(values):
    """Return 'tz', 'plain', 'mixed', or None when some value is not a timestamp."""
    with_tz = 0
    for v in values:
        m = _TS_RE.match(v)
        if m is None:
            return None
        if not _valid_date(m.group(1), m.group(2), m.group(3)):
            return None
        if int(m.group(4)) > 23 or int(m.group(5)) > 59:
            return None
        if m.group(6) is not None and int(m.group(6)) > 59:
            return None
        if m.group(8) is not None:
            if m.group(8) != "Z" and (int(m.group(9)) > 23 or int(m.group(10)) > 59):
                return None
            with_tz += 1
    if with_tz == len(values):
        return "tz"
    if with_tz == 0:
        return "plain"
    return "mixed"


def _infer_string(values):
    longest = max(len(v) for v in values)
    for size in _STRING_SIZES:
        if longest <= size:
            return "string(%d)" % size
    return "string"


def infer_type(values):
    present = [v for v in values if v is not None]
    if not present:
        return "string(16)"
    if all(v.lower() in _BOOL_WORDS for v in present):
        return "boolean"
    if all(_INT_RE.match(v) for v in present):
        return _infer_integer(present)
    if all(_DEC_RE.match(v) for v in present):
        return _infer_decimal(present)
    if all(
        (m := _DATE_RE.match(v)) is not None and _valid_date(m.group(1), m.group(2), m.group(3))
        for v in present
    ):
        return "date"
    kind = _timestamp_kind(present)
    if kind == "tz":
        return "timestamp_tz"
    if kind == "plain":
        return "timestamp"
    return _infer_string(present)


# ---------------------------------------------------------------------------
# Profiles and keys
# ---------------------------------------------------------------------------

def _is_string_n(type_name):
    return type_name.startswith("string(")


def _is_key_type(type_name):
    return type_name in ("integer", "bigint") or _is_string_n(type_name)


def _dedupe(names):
    seen = set()
    result = []
    for name in names:
        candidate = name
        if candidate in seen:
            k = 2
            candidate = shorten_name("%s_%d" % (name, k))
            while candidate in seen:
                k += 1
                candidate = shorten_name("%s_%d" % (name, k))
        seen.add(candidate)
        result.append(candidate)
    return result


def _full_of(profile):
    return profile.full_name or profile.name


def profile_table(name, source_id, columns, rows):
    full = _normalize_unshortened(name)
    if not full:
        full = "table"
    table_name = shorten_name(full)

    col_names = _dedupe([normalize_name(c, i + 1) for i, c in enumerate(columns)])
    row_count = len(rows)
    if rows:
        transposed = list(zip(*rows))
    else:
        transposed = [() for _ in columns]

    profiles = []
    for j, source_name in enumerate(columns):
        values = transposed[j]
        null_count = values.count(None)
        distinct = set(values)
        distinct.discard(None)
        type_name = infer_type(list(distinct))
        max_length = max(map(len, distinct)) if distinct else 0
        unique = (
            null_count == 0
            and row_count >= 1
            and len(distinct) == row_count
            and _is_key_type(type_name)
        )
        profiles.append(
            ColumnProfile(
                name=col_names[j],
                source_name=source_name,
                type=type_name,
                nullable=null_count > 0,
                null_count=null_count,
                distinct_count=len(distinct),
                max_length=max_length,
                unique=unique,
            )
        )

    candidates = [c.name for c in profiles if c.unique]
    id_names = _id_names(full)
    primary_key = []
    if "id" in candidates:
        primary_key = ["id"]
    else:
        named = [c for c in candidates if c in id_names]
        if named:
            primary_key = [named[0]]
        else:
            generic = [c for c in candidates if c.endswith("_id") or c in ("code", "key")]
            if generic:
                primary_key = [generic[0]]

    return TableProfile(
        name=table_name,
        source_id=source_id,
        row_count=row_count,
        columns=profiles,
        primary_key=primary_key,
        full_name=full,
    )


# ---------------------------------------------------------------------------
# Relationships
# ---------------------------------------------------------------------------

def _column_sets(rows, width):
    if rows:
        transposed = list(zip(*rows))
    else:
        transposed = [() for _ in range(width)]
    sets = []
    for values in transposed:
        s = set(values)
        s.discard(None)
        sets.append(s)
    return sets


def _types_compatible(a, b):
    ints = ("integer", "bigint")
    if a in ints and b in ints:
        return True
    return _is_string_n(a) and _is_string_n(b)


def find_relationships(profiles, rows_by_table):
    sets_cache = {}

    def sets_for(index):
        if index not in sets_cache:
            p = profiles[index]
            sets_cache[index] = _column_sets(rows_by_table[p.name], len(p.columns))
        return sets_cache[index]

    parents = []
    for pi, p in enumerate(profiles):
        if len(p.primary_key) == 1:
            key = p.primary_key[0]
            k_index = [c.name for c in p.columns].index(key)
            parents.append((pi, p, p.columns[k_index], k_index, _id_names(_full_of(p))))

    results = []
    for ti, t in enumerate(profiles):
        for ci, col in enumerate(t.columns):
            if t.primary_key == [col.name]:
                continue
            passing = []
            for pi, p, k_col, k_index, id_names in parents:
                if pi == ti:
                    continue
                if not _types_compatible(col.type, k_col.type):
                    continue
                c_values = sets_for(ti)[ci]
                k_values = sets_for(pi)[k_index]
                if c_values and len(c_values) <= len(k_values) and c_values <= k_values:
                    passing.append((p, k_col, id_names))
            matches = [entry for entry in passing if col.name in entry[2]]
            chosen = None
            if len(matches) == 1:
                chosen = matches[0]
            elif len(matches) > 1:
                same = [entry for entry in matches if entry[0].source_id == t.source_id]
                if len(same) == 1:
                    chosen = same[0]
            elif len(passing) == 1:
                chosen = passing[0]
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
