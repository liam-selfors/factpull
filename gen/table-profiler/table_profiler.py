"""Table profiler: names, types, keys and inclusion dependencies for text tables."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

_CAMEL = re.compile(r"([a-z0-9])([A-Z])")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_INT_RE = re.compile(r"[+-]?[0-9]+")
_DEC_RE = re.compile(r"[+-]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)")
_DATE_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_TS_RE = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]([0-9]{2}):([0-9]{2})"
    r"(?::([0-9]{2})(?:\.[0-9]+)?)?"
    r"(Z|[+-]([0-9]{2}):([0-9]{2}))?"
)

_INT32_MIN, _INT32_MAX = -2147483648, 2147483647
_INT64_MIN, _INT64_MAX = -9223372036854775808, 9223372036854775807
_STRING_SIZES = (16, 64, 256, 1024, 4096)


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


def shorten_name(name: str) -> str:
    if len(name) <= 63:
        return name
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return name[:54] + "_" + digest


def _normalize_core(text: str) -> str:
    s = unicodedata.normalize("NFKD", text)
    s = s.encode("ascii", "ignore").decode("ascii")
    s = _CAMEL.sub(r"\1_\2", s)
    s = s.lower()
    s = _NON_ALNUM.sub("_", s)
    s = s.strip("_")
    if s and s[0].isdigit():
        s = "c_" + s
    return s


def normalize_name(text: str, position: int) -> str:
    s = _normalize_core(text)
    if not s:
        s = "column_%d" % position
    return shorten_name(s)


def _normalize_table_name(text: str) -> str:
    s = _normalize_core(text)
    if not s:
        s = "table"
    return shorten_name(s)


# ---------------------------------------------------------------- types


def _days_in_month(year: int, month: int) -> int:
    if month == 2:
        leap = (year % 4 == 0 and year % 100 != 0) or year % 400 == 0
        return 29 if leap else 28
    if month in (4, 6, 9, 11):
        return 30
    return 31


def _valid_date(y: str, m: str, d: str) -> bool:
    year, month, day = int(y), int(m), int(d)
    if month < 1 or month > 12:
        return False
    return 1 <= day <= _days_in_month(year, month)


def _is_date(v: str) -> bool:
    m = _DATE_RE.fullmatch(v)
    return m is not None and _valid_date(m.group(1), m.group(2), m.group(3))


def _timestamp_tz(v: str):
    """Return True/False for valid timestamp with/without zone, None if invalid."""
    m = _TS_RE.fullmatch(v)
    if m is None:
        return None
    if not _valid_date(m.group(1), m.group(2), m.group(3)):
        return None
    if int(m.group(4)) > 23 or int(m.group(5)) > 59:
        return None
    if m.group(6) is not None and int(m.group(6)) > 59:
        return None
    if m.group(8) is not None and (int(m.group(8)) > 23 or int(m.group(9)) > 59):
        return None
    return m.group(7) is not None


def infer_type(values: list) -> str:
    vals = [v for v in values if v is not None]
    if not vals:
        return "string(16)"

    if all(v.lower() in ("true", "false", "yes", "no") for v in vals):
        return "boolean"

    if all(_INT_RE.fullmatch(v) for v in vals):
        nums = [int(v) for v in vals]
        lo, hi = min(nums), max(nums)
        if lo >= _INT32_MIN and hi <= _INT32_MAX:
            return "integer"
        if lo >= _INT64_MIN and hi <= _INT64_MAX:
            return "bigint"
        return "decimal(38,0)"

    if all(_DEC_RE.fullmatch(v) for v in vals):
        before = 0
        after = 0
        for v in vals:
            body = v.lstrip("+-")
            if "." in body:
                ip, fp = body.split(".", 1)
            else:
                ip, fp = body, ""
            before = max(before, len(ip))
            after = max(after, len(fp))
        p = max(before, 1) + after
        if p > 38:
            return "float64"
        return "decimal(%d,%d)" % (p, after)

    if all(_is_date(v) for v in vals):
        return "date"

    zones = [_timestamp_tz(v) for v in vals]
    if all(z is not None for z in zones):
        if all(zones):
            return "timestamp_tz"
        if not any(zones):
            return "timestamp"

    longest = max(len(v) for v in vals)
    for n in _STRING_SIZES:
        if n >= longest:
            return "string(%d)" % n
    return "string"


# ---------------------------------------------------------------- profiles


def _is_string_n(t: str) -> bool:
    return t.startswith("string(")


def _key_type(t: str) -> bool:
    return t in ("integer", "bigint") or _is_string_n(t)


def profile_table(name: str, source_id: str, columns: list, rows: list) -> TableProfile:
    table = _normalize_table_name(name)

    used = set()
    names = []
    for i, header in enumerate(columns):
        base = normalize_name(header, i + 1)
        candidate = base
        k = 2
        while candidate in used:
            candidate = shorten_name("%s_%d" % (base, k))
            k += 1
        used.add(candidate)
        names.append(candidate)

    row_count = len(rows)
    col_profiles = []
    for i, header in enumerate(columns):
        non_null = []
        null_count = 0
        for row in rows:
            v = row[i]
            if v is None:
                null_count += 1
            else:
                non_null.append(v)
        distinct = set(non_null)
        ctype = infer_type(list(distinct))
        max_length = max((len(v) for v in distinct), default=0)
        unique = (
            null_count == 0
            and row_count >= 1
            and len(distinct) == row_count
            and _key_type(ctype)
        )
        col_profiles.append(
            ColumnProfile(
                name=names[i],
                source_name=header,
                type=ctype,
                nullable=null_count > 0,
                null_count=null_count,
                distinct_count=len(distinct),
                max_length=max_length,
                unique=unique,
            )
        )

    candidates = [c.name for c in col_profiles if c.unique]
    primary_key: list = []
    if "id" in candidates:
        primary_key = ["id"]
    else:
        exact = shorten_name(table + "_id")
        singular = shorten_name(table[:-1] + "_id") if table.endswith("s") else None
        if exact in candidates:
            primary_key = [exact]
        elif singular is not None and singular in candidates:
            primary_key = [singular]
        else:
            for c in candidates:
                if c.endswith("_id") or c in ("code", "key"):
                    primary_key = [c]
                    break

    return TableProfile(
        name=table,
        source_id=source_id,
        row_count=row_count,
        columns=col_profiles,
        primary_key=primary_key,
    )


# ---------------------------------------------------------------- relationships


def _fk_names(table: str) -> set:
    out = {shorten_name(table + "_id")}
    if table.endswith("s"):
        out.add(shorten_name(table[:-1] + "_id"))
    return out


def _type_compatible(a: str, b: str) -> bool:
    ints = ("integer", "bigint")
    if a in ints and b in ints:
        return True
    return _is_string_n(a) and _is_string_n(b)


def find_relationships(profiles: list, rows_by_table: dict) -> list:
    # Primary-key value sets of tables with a single-column key.
    targets = []
    for p in profiles:
        if len(p.primary_key) != 1:
            continue
        k = p.primary_key[0]
        idx = [c.name for c in p.columns].index(k)
        kcol = p.columns[idx]
        kvals = {row[idx] for row in rows_by_table[p.name] if row[idx] is not None}
        targets.append((p, kcol, kvals))

    results = []
    for t in profiles:
        pk_col = t.primary_key[0] if len(t.primary_key) == 1 else None
        rows = rows_by_table[t.name]
        for i, c in enumerate(t.columns):
            if c.name == pk_col:
                continue
            compatible = [
                (p, kcol, kvals)
                for (p, kcol, kvals) in targets
                if p.name != t.name and _type_compatible(c.type, kcol.type)
            ]
            if not compatible:
                continue
            cvals = {row[i] for row in rows if row[i] is not None}
            if not cvals:
                continue
            passing = [
                (p, kcol)
                for (p, kcol, kvals) in compatible
                if len(cvals) <= len(kvals) and cvals <= kvals
            ]
            chosen = None
            for p, kcol in passing:
                if c.name in _fk_names(p.name):
                    chosen = (p, kcol)
                    break
            if chosen is None and len(passing) == 1:
                chosen = passing[0]
            if chosen is not None:
                p, kcol = chosen
                results.append(
                    Inclusion(
                        from_table=t.name,
                        from_column=c.name,
                        to_table=p.name,
                        to_column=kcol.name,
                    )
                )

    results.sort(key=lambda r: (r.from_table, r.from_column))
    return results
