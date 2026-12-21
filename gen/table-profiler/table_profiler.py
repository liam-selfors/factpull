"""Table Profiler: column names, logical types, keys and inclusion dependencies."""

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
    r"(?::([0-9]{2}))?(?:\.[0-9]+)?(Z|[+-]([0-9]{2}):([0-9]{2}))?"
)

_INT32_MIN, _INT32_MAX = -2147483648, 2147483647
_INT64_MIN, _INT64_MAX = -9223372036854775808, 9223372036854775807
_STRING_SIZES = (16, 64, 256, 1024, 4096)


def shorten_name(name: str) -> str:
    if len(name) <= 63:
        return name
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return name[:54] + "_" + digest


def _normalize_full(text: str, empty: str) -> str:
    s = unicodedata.normalize("NFKD", text)
    s = s.encode("ascii", "ignore").decode("ascii")
    s = _CAMEL_RE.sub(r"\1_\2", s)
    s = s.lower()
    s = _NON_ALNUM_RE.sub("_", s)
    s = s.strip("_")
    if s[:1].isdigit():
        s = "c_" + s
    if not s:
        return empty
    return s


def normalize_name(text: str, position: int) -> str:
    return shorten_name(_normalize_full(text, "column_%d" % position))


def _valid_date(y: str, m: str, d: str) -> bool:
    try:
        datetime.date(int(y), int(m), int(d))
    except ValueError:
        return False
    return True


def _timestamp_kind(value: str):
    """Return True if offset present, False if not, None if not a timestamp."""
    m = _TS_RE.fullmatch(value)
    if m is None:
        return None
    y, mo, d, hh, mi, ss, off, oh, om = m.groups()
    if not _valid_date(y, mo, d):
        return None
    if int(hh) > 23 or int(mi) > 59:
        return None
    if ss is not None and int(ss) > 59:
        return None
    if oh is not None and (int(oh) > 23 or int(om) > 59):
        return None
    return off is not None


def infer_type(values: list) -> str:
    vals = [v for v in values if v is not None]
    if not vals:
        return "string(16)"
    if all(v.lower() in ("true", "false", "yes", "no") for v in vals):
        return "boolean"
    if all(_INT_RE.fullmatch(v) for v in vals):
        nums = [int(v) for v in vals]
        if all(_INT32_MIN <= n <= _INT32_MAX for n in nums):
            return "integer"
        if all(_INT64_MIN <= n <= _INT64_MAX for n in nums):
            return "bigint"
        return "decimal(38,0)"
    if all(_DEC_RE.fullmatch(v) for v in vals):
        before = 1
        scale = 0
        for v in vals:
            body = v.lstrip("+-")
            if "." in body:
                ipart, fpart = body.split(".", 1)
            else:
                ipart, fpart = body, ""
            before = max(before, len(ipart))
            scale = max(scale, len(fpart))
        precision = before + scale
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
    longest = max(len(v) for v in vals)
    for size in _STRING_SIZES:
        if size >= longest:
            return "string(%d)" % size
    return "string"


def _is_key_type(type_name: str) -> bool:
    return type_name in ("integer", "bigint") or type_name.startswith("string(")


def _id_names(full: str) -> set:
    stem = full[:-1] if full.endswith("s") else full
    return {shorten_name(full + "_id"), shorten_name(stem + "_id")}


def _full_name(profile: TableProfile) -> str:
    return profile.full_name or profile.name


def profile_table(name: str, source_id: str, columns: list, rows: list) -> TableProfile:
    full = _normalize_full(name, "table")
    table_name = shorten_name(full)

    used = set()
    col_names = []
    for position, header in enumerate(columns, start=1):
        base = normalize_name(header, position)
        candidate = base
        k = 2
        while candidate in used:
            candidate = shorten_name("%s_%d" % (base, k))
            k += 1
        used.add(candidate)
        col_names.append(candidate)

    row_count = len(rows)
    profiles = []
    for i, (cname, header) in enumerate(zip(col_names, columns)):
        values = [row[i] for row in rows]
        non_null = [v for v in values if v is not None]
        null_count = row_count - len(non_null)
        distinct = len(set(non_null))
        type_name = infer_type(values)
        max_length = max((len(v) for v in non_null), default=0)
        unique = (
            null_count == 0
            and row_count >= 1
            and distinct == row_count
            and _is_key_type(type_name)
        )
        profiles.append(
            ColumnProfile(
                name=cname,
                source_name=header,
                type=type_name,
                nullable=null_count > 0,
                null_count=null_count,
                distinct_count=distinct,
                max_length=max_length,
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
            other = [
                c for c in candidates
                if c.endswith("_id") or c in ("code", "key")
            ]
            if other:
                primary_key = [other[0]]

    return TableProfile(
        name=table_name,
        source_id=source_id,
        row_count=row_count,
        columns=profiles,
        primary_key=primary_key,
        full_name=full,
    )


def _is_row_count(values: set, row_count: int) -> bool:
    ints = set()
    for v in values:
        if not _INT_RE.fullmatch(v):
            return False
        ints.add(int(v))
    return ints == set(range(1, row_count + 1))


def find_relationships(profiles: list, rows_by_table: dict) -> list:
    value_cache = {}

    def column_values(t_index: int, c_index: int) -> set:
        key = (t_index, c_index)
        if key not in value_cache:
            rows = rows_by_table[profiles[t_index].name]
            value_cache[key] = {
                row[c_index] for row in rows if row[c_index] is not None
            }
        return value_cache[key]

    parents = []
    for p_index, p in enumerate(profiles):
        if len(p.primary_key) != 1:
            continue
        k_name = p.primary_key[0]
        for k_index, col in enumerate(p.columns):
            if col.name == k_name:
                parents.append((p_index, p, k_index, col))
                break

    row_count_cache = {}
    results = []
    for t_index, t in enumerate(profiles):
        for c_index, col in enumerate(t.columns):
            if col.name in t.primary_key:
                continue
            c_int = col.type in ("integer", "bigint")
            c_str = col.type.startswith("string(")
            if not (c_int or c_str):
                continue
            passing = []
            for p_index, p, k_index, kcol in parents:
                if p_index == t_index:
                    continue
                k_int = kcol.type in ("integer", "bigint")
                k_str = kcol.type.startswith("string(")
                if not ((c_int and k_int) or (c_str and k_str)):
                    continue
                c_vals = column_values(t_index, c_index)
                if not c_vals:
                    continue
                if c_vals <= column_values(p_index, k_index):
                    passing.append((p_index, p, k_index, kcol))
            if not passing:
                continue
            matches = [x for x in passing if col.name in _id_names(_full_name(x[1]))]
            chosen = None
            if len(matches) == 1:
                chosen = matches[0]
            elif len(matches) > 1:
                same = [x for x in matches if x[1].source_id == t.source_id]
                if len(same) == 1:
                    chosen = same[0]
            elif len(passing) == 1:
                p_index, p, k_index, kcol = passing[0]
                if p_index not in row_count_cache:
                    row_count_cache[p_index] = _is_row_count(
                        column_values(p_index, k_index), p.row_count
                    )
                if not row_count_cache[p_index]:
                    chosen = passing[0]
            if chosen is not None:
                results.append(
                    Inclusion(
                        from_table=t.name,
                        from_column=col.name,
                        to_table=chosen[1].name,
                        to_column=chosen[3].name,
                    )
                )

    results.sort(key=lambda inc: (inc.from_table, inc.from_column))
    return results
