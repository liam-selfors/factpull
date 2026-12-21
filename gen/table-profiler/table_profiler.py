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
    columns: list = field(default_factory=list)
    primary_key: list = field(default_factory=list)


@dataclass(eq=True)
class Inclusion:
    from_table: str
    from_column: str
    to_table: str
    to_column: str


_CAMEL = re.compile(r"([a-z0-9])([A-Z])")
_NON_IDENT = re.compile(r"[^a-z0-9]+")
_INT = re.compile(r"[+-]?[0-9]+")
_DEC = re.compile(r"[+-]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)")
_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_TS = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]([0-9]{2}):([0-9]{2})"
    r"(?::([0-9]{2}))?(\.[0-9]+)?(Z|[+-]([0-9]{2}):([0-9]{2}))?"
)

_INT32_MIN, _INT32_MAX = -2147483648, 2147483647
_INT64_MIN, _INT64_MAX = -9223372036854775808, 9223372036854775807
_BOOLS = frozenset(("true", "false", "yes", "no"))
_STRING_SIZES = (16, 64, 256, 1024, 4096)


def _normalize(text):
    s = unicodedata.normalize("NFKD", text)
    s = s.encode("ascii", "ignore").decode("ascii")
    s = _CAMEL.sub(r"\1_\2", s)
    s = s.lower()
    s = _NON_IDENT.sub("_", s)
    s = s.strip("_")
    if s and s[0].isdigit():
        s = "c_" + s
    return s


def _limit(s):
    if len(s) > 63:
        digest = hashlib.sha256(s.encode("utf-8")).hexdigest()[:8]
        s = s[:54] + "_" + digest
    return s


def normalize_name(text, position):
    s = _normalize(text)
    if not s:
        return "column_%d" % position
    return _limit(s)


def _table_name(text):
    s = _normalize(text)
    if not s:
        return "table"
    return _limit(s)


def _valid_date(y, m, d):
    try:
        datetime.date(int(y), int(m), int(d))
    except ValueError:
        return False
    return True


def _is_date(v):
    m = _DATE.fullmatch(v)
    return m is not None and _valid_date(m.group(1), m.group(2), m.group(3))


def _timestamp_kind(v):
    """Return True if tz-aware, False if naive, None if not a valid timestamp."""
    m = _TS.fullmatch(v)
    if m is None:
        return None
    y, mo, d, hh, mi, ss, _frac, tz, oh, om = m.groups()
    if not _valid_date(y, mo, d):
        return None
    if int(hh) > 23 or int(mi) > 59:
        return None
    if ss is not None and int(ss) > 59:
        return None
    if oh is not None and (int(oh) > 23 or int(om) > 59):
        return None
    return tz is not None


def _string_type(values):
    longest = max(len(v) for v in values)
    for n in _STRING_SIZES:
        if n >= longest:
            return "string(%d)" % n
    return "string"


def infer_type(values):
    vals = [v for v in values if v is not None]
    if not vals:
        return "string(16)"
    if all(v.lower() in _BOOLS for v in vals):
        return "boolean"
    if all(_INT.fullmatch(v) for v in vals):
        nums = [int(v) for v in vals]
        lo, hi = min(nums), max(nums)
        if lo >= _INT32_MIN and hi <= _INT32_MAX:
            return "integer"
        if lo >= _INT64_MIN and hi <= _INT64_MAX:
            return "bigint"
        return "decimal(38,0)"
    if all(_DEC.fullmatch(v) for v in vals):
        before = 1
        scale = 0
        for v in vals:
            body = v.lstrip("+-")
            if "." in body:
                ip, fp = body.split(".", 1)
            else:
                ip, fp = body, ""
            if len(ip) > before:
                before = len(ip)
            if len(fp) > scale:
                scale = len(fp)
        precision = before + scale
        if precision > 38:
            return "float64"
        return "decimal(%d,%d)" % (precision, scale)
    if all(_is_date(v) for v in vals):
        return "date"
    kinds = []
    for v in vals:
        k = _timestamp_kind(v)
        if k is None:
            break
        kinds.append(k)
    else:
        if all(kinds):
            return "timestamp_tz"
        if not any(kinds):
            return "timestamp"
    return _string_type(vals)


def _is_key_type(t):
    return t in ("integer", "bigint") or t.startswith("string(")


def _columns_of(rows, width):
    if not rows:
        return [() for _ in range(width)]
    return list(zip(*rows))


def profile_table(name, source_id, columns, rows):
    table = _table_name(name)
    seen = {}
    names = []
    for i, header in enumerate(columns, start=1):
        base = normalize_name(header, i)
        count = seen.get(base, 0) + 1
        seen[base] = count
        names.append(base if count == 1 else "%s_%d" % (base, count))

    row_count = len(rows)
    cells = _columns_of(rows, len(columns))
    profiles = []
    for col_name, header, col in zip(names, columns, cells):
        null_count = 0
        distinct = set()
        for v in col:
            if v is None:
                null_count += 1
            else:
                distinct.add(v)
        col_type = infer_type(list(distinct))
        max_length = max((len(v) for v in distinct), default=0)
        unique = (
            null_count == 0
            and row_count >= 1
            and len(distinct) == row_count
            and _is_key_type(col_type)
        )
        profiles.append(
            ColumnProfile(
                name=col_name,
                source_name=header,
                type=col_type,
                nullable=null_count > 0,
                null_count=null_count,
                distinct_count=len(distinct),
                max_length=max_length,
                unique=unique,
            )
        )

    candidates = [c.name for c in profiles if c.unique]
    singular = table[:-1] if table.endswith("s") else table
    own_ids = (table + "_id", singular + "_id")
    primary_key = []
    if "id" in candidates:
        primary_key = ["id"]
    else:
        for c in candidates:
            if c in own_ids:
                primary_key = [c]
                break
        else:
            for c in candidates:
                if c.endswith("_id") or c in ("code", "key"):
                    primary_key = [c]
                    break

    return TableProfile(
        name=table,
        source_id=source_id,
        row_count=row_count,
        columns=profiles,
        primary_key=primary_key,
    )


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _type_group(t):
    if t in ("integer", "bigint"):
        return "int"
    if t.startswith("string("):
        return "string"
    return None


def find_relationships(profiles, rows_by_table):
    sets_cache = {}

    def column_set(table_name, index, width):
        key = (table_name, index)
        if key not in sets_cache:
            rows = rows_by_table[table_name]
            sets_cache[key] = {r[index] for r in rows if r[index] is not None}
        return sets_cache[key]

    targets = []
    for p in profiles:
        pk = _get(p, "primary_key")
        if len(pk) != 1:
            continue
        cols = _get(p, "columns")
        for idx, c in enumerate(cols):
            if _get(c, "name") == pk[0]:
                targets.append((p, idx, pk[0], _type_group(_get(c, "type")), len(cols)))
                break

    results = []
    for t in profiles:
        t_name = _get(t, "name")
        t_pk = _get(t, "primary_key")
        t_cols = _get(t, "columns")
        for idx, c in enumerate(t_cols):
            c_name = _get(c, "name")
            if len(t_pk) == 1 and c_name == t_pk[0]:
                continue
            group = _type_group(_get(c, "type"))
            if group is None:
                continue
            passing = []
            for p, k_idx, k_name, k_group, k_width in targets:
                p_name = _get(p, "name")
                if p_name == t_name or k_group != group:
                    continue
                c_values = column_set(t_name, idx, len(t_cols))
                if not c_values:
                    break
                if c_values <= column_set(p_name, k_idx, k_width):
                    passing.append((p_name, k_name))
            chosen = None
            for p_name, k_name in passing:
                singular = p_name[:-1] if p_name.endswith("s") else p_name
                if c_name in (p_name + "_id", singular + "_id"):
                    chosen = (p_name, k_name)
                    break
            if chosen is None and len(passing) == 1:
                chosen = passing[0]
            if chosen is not None:
                results.append(
                    Inclusion(
                        from_table=t_name,
                        from_column=c_name,
                        to_table=chosen[0],
                        to_column=chosen[1],
                    )
                )
    results.sort(key=lambda r: (r.from_table, r.from_column))
    return results
