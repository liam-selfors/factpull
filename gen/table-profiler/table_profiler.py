"""Table profiler: names, types, keys and relationships for tables of text cells."""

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


_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_INT_RE = re.compile(r"[+-]?[0-9]+")
_DEC_RE = re.compile(r"[+-]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)")
_DATE_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_TS_RE = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]([0-9]{2}):([0-9]{2})"
    r"(?::([0-9]{2})(?:\.[0-9]+)?)?"
    r"(Z|[+-]([0-9]{2}):([0-9]{2}))?"
)

_BOOL_WORDS = {"true", "false", "yes", "no"}
_STRING_SIZES = (16, 64, 256, 1024, 4096)
_INTEGER_TYPES = {"integer", "bigint"}


def shorten_name(name: str) -> str:
    if len(name) <= 63:
        return name
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return name[:54] + "_" + digest


def _normalize_raw(text: str) -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    s = _CAMEL_RE.sub(r"\1_\2", s)
    s = s.lower()
    s = _NON_ALNUM_RE.sub("_", s)
    s = s.strip("_")
    if s and s[0].isdigit():
        s = "c_" + s
    return s


def normalize_name(text: str, position: int) -> str:
    s = _normalize_raw(text)
    if not s:
        s = "column_%d" % position
    return shorten_name(s)


def _valid_date(y: str, m: str, d: str) -> bool:
    try:
        datetime.date(int(y), int(m), int(d))
    except ValueError:
        return False
    return True


def _timestamp_kind(value: str):
    """Return True if a valid timestamp with offset, False if valid without, None if invalid."""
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


def _string_type(values: list) -> str:
    longest = max(len(v) for v in values)
    for n in _STRING_SIZES:
        if n >= longest:
            return "string(%d)" % n
    return "string"


def infer_type(values: list) -> str:
    vals = [v for v in values if v is not None]
    if not vals:
        return "string(16)"
    if all(v.lower() in _BOOL_WORDS for v in vals):
        return "boolean"
    if all(_INT_RE.fullmatch(v) for v in vals):
        nums = [int(v) for v in vals]
        if all(-2147483648 <= n <= 2147483647 for n in nums):
            return "integer"
        if all(-9223372036854775808 <= n <= 9223372036854775807 for n in nums):
            return "bigint"
        return "decimal(38,0)"
    if all(_DEC_RE.fullmatch(v) for v in vals):
        before_max = 1
        scale = 0
        for v in vals:
            body = v.lstrip("+-")
            if "." in body:
                before, after = body.split(".", 1)
            else:
                before, after = body, ""
            before_max = max(before_max, len(before))
            scale = max(scale, len(after))
        precision = before_max + scale
        if precision > 38:
            return "float64"
        return "decimal(%d,%d)" % (precision, scale)
    if all(
        (m := _DATE_RE.fullmatch(v)) is not None and _valid_date(*m.groups())
        for v in vals
    ):
        return "date"
    kinds = [_timestamp_kind(v) for v in vals]
    if all(k is not None for k in kinds):
        if all(kinds):
            return "timestamp_tz"
        if not any(kinds):
            return "timestamp"
    return _string_type(vals)


def _is_key_type(type_name: str) -> bool:
    return type_name in _INTEGER_TYPES or type_name.startswith("string(")


def _full(profile: TableProfile) -> str:
    return profile.full_name or profile.name


def _id_names(full: str) -> set:
    names = {shorten_name(full + "_id")}
    if full.endswith("s"):
        names.add(shorten_name(full[:-1] + "_id"))
    else:
        names.add(shorten_name(full + "_id"))
    return names


def profile_table(name: str, source_id: str, columns: list, rows: list) -> TableProfile:
    full = _normalize_raw(name) or "table"
    table_name = shorten_name(full)

    seen = set()
    col_names = []
    for i, header in enumerate(columns):
        base = normalize_name(header, i + 1)
        candidate = base
        k = 2
        while candidate in seen:
            candidate = shorten_name("%s_%d" % (base, k))
            k += 1
        seen.add(candidate)
        col_names.append(candidate)

    row_count = len(rows)
    profiles = []
    for i, header in enumerate(columns):
        values = [row[i] for row in rows]
        non_null = [v for v in values if v is not None]
        null_count = len(values) - len(non_null)
        distinct = len(set(non_null))
        type_name = infer_type(values)
        unique = (
            null_count == 0
            and row_count > 0
            and distinct == row_count
            and _is_key_type(type_name)
        )
        profiles.append(
            ColumnProfile(
                name=col_names[i],
                source_name=header,
                type=type_name,
                nullable=null_count > 0,
                null_count=null_count,
                distinct_count=distinct,
                max_length=max((len(v) for v in non_null), default=0),
                unique=unique,
            )
        )

    candidates = [c.name for c in profiles if c.unique]
    primary_key = []
    if "id" in candidates:
        primary_key = ["id"]
    else:
        id_names = _id_names(full)
        named = [c for c in candidates if c in id_names]
        if named:
            primary_key = [named[0]]
        else:
            for c in candidates:
                if c.endswith("_id") or c in ("code", "key"):
                    primary_key = [c]
                    break

    return TableProfile(
        name=table_name,
        source_id=source_id,
        row_count=row_count,
        columns=profiles,
        primary_key=primary_key,
        full_name=full,
    )


def find_relationships(profiles: list, rows_by_table: dict) -> list:
    cache = {}

    def value_set(table: TableProfile, index: int) -> set:
        key = (table.name, index)
        if key not in cache:
            cache[key] = {
                row[index] for row in rows_by_table[table.name] if row[index] is not None
            }
        return cache[key]

    results = []
    for t in profiles:
        for ci, col in enumerate(t.columns):
            if col.name in t.primary_key:
                continue
            passing = []
            for p in profiles:
                if p is t or len(p.primary_key) != 1:
                    continue
                k_name = p.primary_key[0]
                ki = next(i for i, c in enumerate(p.columns) if c.name == k_name)
                k_type = p.columns[ki].type
                if not (
                    (col.type in _INTEGER_TYPES and k_type in _INTEGER_TYPES)
                    or (col.type.startswith("string(") and k_type.startswith("string("))
                ):
                    continue
                c_values = value_set(t, ci)
                if c_values and c_values <= value_set(p, ki):
                    passing.append((p, k_name))
            chosen = None
            for p, k_name in passing:
                if col.name in _id_names(_full(p)):
                    chosen = (p, k_name)
                    break
            if chosen is None and len(passing) == 1:
                chosen = passing[0]
            if chosen is not None:
                results.append(
                    Inclusion(
                        from_table=t.name,
                        from_column=col.name,
                        to_table=chosen[0].name,
                        to_column=chosen[1],
                    )
                )
    results.sort(key=lambda inc: (inc.from_table, inc.from_column))
    return results
