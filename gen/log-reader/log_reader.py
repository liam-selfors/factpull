"""Log Reader: reads a log file into one record per log entry."""

import dataclasses
import datetime
import importlib.util
import json
import os
import re
import sys


@dataclasses.dataclass(eq=True)
class LogRead:
    format: str
    records: list
    written: list


class LogReadError(Exception):
    pass


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    cur = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return cur
        cur = parent


def _load_dependency(repo_root, slug):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == real:
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Formats
# ---------------------------------------------------------------------------

_ACCESS = re.compile(
    r'(?P<host>\S+) (?P<ident>\S+) (?P<user>\S+) \[(?P<time>[^\]]+)\] '
    r'"(?P<method>[A-Z]+) (?P<path>\S+)(?: (?P<protocol>[^"]*))?" '
    r'(?P<status>\d{3}) (?P<size>\d+|-)'
    r'(?: "(?P<referer>[^"]*)" "(?P<agent>[^"]*)")?'
)

_SYSLOG = re.compile(
    r'(?P<time>[A-Z][a-z]{2} [ 0-9][0-9] [0-9]{2}:[0-9]{2}:[0-9]{2}) '
    r'(?P<host>\S+) (?P<program>[^\s\[:]+)(?:\[(?P<pid>[0-9]+)\])?: '
    r'(?P<message>.*)'
)

_LEVELED = re.compile(
    r'(?P<time>[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}'
    r'(?:[.,][0-9]+)?(?:Z|[+-][0-9]{2}:?[0-9]{2})?)\s+'
    r'\[?(?P<level>TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|SEVERE|FATAL|CRITICAL)\]?'
    r'\s+(?P<message>.*)'
)

_LOGFMT_PAIR_SRC = (
    r'([A-Za-z_][A-Za-z0-9_.-]*)=("(?:[^"\\]|\\.)*"(?=\s|$)|\S*)'
)
_LOGFMT_PAIR = re.compile(_LOGFMT_PAIR_SRC)
_LOGFMT_LINE = re.compile(
    _LOGFMT_PAIR_SRC.replace("(", "(?:").replace("(?:?=", "(?=").replace("(?:?:", "(?:")
    + r'(?:\s+'
    + _LOGFMT_PAIR_SRC.replace("(", "(?:").replace("(?:?=", "(?=").replace("(?:?:", "(?:")
    + r')+'
)
_WS = re.compile(r'\s+')
_UNESCAPE = re.compile(r'\\(["\\])')


def _literal(text):
    return text


def _match_json(line):
    if not line.startswith("{"):
        return None
    try:
        obj = json.loads(
            line,
            parse_int=_literal,
            parse_float=_literal,
            parse_constant=_literal,
        )
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    obj.pop("log_line", None)
    return obj


def _match_access(line):
    m = _ACCESS.fullmatch(line)
    if m is None:
        return None
    return {k: (None if v == "-" else v) for k, v in m.groupdict().items()}


def _match_syslog(line):
    m = _SYSLOG.fullmatch(line)
    if m is None:
        return None
    return m.groupdict()


def _match_leveled(line):
    m = _LEVELED.fullmatch(line)
    if m is None:
        return None
    return m.groupdict()


def _match_logfmt(line):
    if _LOGFMT_LINE.fullmatch(line) is None:
        return None
    fields = {}
    pos = 0
    end = len(line)
    while pos < end:
        m = _LOGFMT_PAIR.match(line, pos)
        key, value = m.group(1), m.group(2)
        if len(value) >= 2 and value.startswith('"') and value.endswith('"') \
                and m.end() - m.start(2) == len(value) and _is_quoted(value):
            value = _UNESCAPE.sub(r"\1", value[1:-1])
        fields[key] = value
        pos = m.end()
        ws = _WS.match(line, pos)
        if ws is not None:
            pos = ws.end()
    return fields


_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')


def _is_quoted(value):
    return _QUOTED.fullmatch(value) is not None


_MATCHERS = (
    ("json", _match_json),
    ("access", _match_access),
    ("syslog", _match_syslog),
    ("leveled", _match_leveled),
    ("logfmt", _match_logfmt),
)


# ---------------------------------------------------------------------------
# Times
# ---------------------------------------------------------------------------

_MONTHS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}

_ACCESS_TIME = re.compile(
    r'([0-9]{2})/(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)/([0-9]{4}):'
    r'([0-9]{2}):([0-9]{2}):([0-9]{2}) ([+-])([0-9]{2})([0-9]{2})'
)

_LEVELED_TIME = re.compile(
    r'([0-9]{4}-[0-9]{2}-[0-9]{2})([T ])([0-9]{2}:[0-9]{2}:[0-9]{2})'
    r'(?:[.,]([0-9]+))?(?:(Z)|([+-])([0-9]{2}):?([0-9]{2}))?'
)


def _valid(year, month, day, hour, minute, second, off_hour, off_minute):
    if off_hour > 23 or off_minute > 59:
        return False
    try:
        datetime.datetime(year, month, day, hour, minute, second)
    except ValueError:
        return False
    return True


def _access_time(text):
    m = _ACCESS_TIME.fullmatch(text)
    if m is None:
        return text
    dd, mon, yyyy, hh, mi, ss, sign, oh, om = m.groups()
    month = _MONTHS[mon]
    if not _valid(int(yyyy), month, int(dd), int(hh), int(mi), int(ss),
                  int(oh), int(om)):
        return text
    return f"{yyyy}-{month:02d}-{dd}T{hh}:{mi}:{ss}{sign}{oh}:{om}"


def _leveled_time(text):
    m = _LEVELED_TIME.fullmatch(text)
    if m is None:
        return text
    date, sep, clock, frac, zulu, sign, oh, om = m.groups()
    year, month, day = (int(p) for p in date.split("-"))
    hour, minute, second = (int(p) for p in clock.split(":"))
    off_hour = int(oh) if sign else 0
    off_minute = int(om) if sign else 0
    if not _valid(year, month, day, hour, minute, second, off_hour, off_minute):
        return text
    out = date + sep + clock
    if frac is not None:
        out += "." + frac
    if zulu:
        out += zulu
    elif sign:
        out += f"{sign}{oh}:{om}"
    return out


_TIME_REWRITERS = {"access": _access_time, "leveled": _leveled_time}


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _lines(text):
    start = 0
    number = 0
    length = len(text)
    while start <= length:
        idx = text.find("\n", start)
        if idx < 0:
            idx = length
        line = text[start:idx]
        if line.endswith("\r"):
            line = line[:-1]
        number += 1
        yield number, line
        start = idx + 1


def _detect(text):
    sample = []
    for _, line in _lines(text):
        if not line.strip():
            continue
        sample.append(line.rstrip())
        if len(sample) == 200:
            break
    best_name = "lines"
    best_count = 0
    for name, matcher in _MATCHERS:
        count = sum(1 for line in sample if matcher(line) is not None)
        if count > best_count:
            best_name, best_count = name, count
    if best_count * 2 >= len(sample) and best_count > 0:
        return best_name
    return "lines"


def read_log(path, *, repo_root="."):
    text_decoder = _load_dependency(repo_root, "text-decoder")
    try:
        text = text_decoder.read_text(path)
    except OSError as exc:
        raise LogReadError(str(exc)) from exc

    fmt = _detect(text)
    records = []
    written = []

    if fmt == "lines":
        for number, line in _lines(text):
            if not line.strip():
                continue
            records.append({"log_line": str(number), "message": line.rstrip()})
            written.append({})
        return LogRead(format=fmt, records=records, written=written)

    matcher = dict(_MATCHERS)[fmt]
    rewrite = _TIME_REWRITERS.get(fmt)
    cont_field = "message" if fmt in ("syslog", "leveled") else "unparsed"

    for number, raw in _lines(text):
        if not raw.strip():
            continue
        line = raw.rstrip()
        fields = matcher(line)
        if fields is None:
            if not records:
                records.append({"log_line": str(number), cont_field: line})
                written.append({})
                continue
            record = records[-1]
            if cont_field in record:
                record[cont_field] = record[cont_field] + "\n" + line
            else:
                record[cont_field] = line
            continue
        record = {"log_line": str(number)}
        record.update(fields)
        note = {}
        if rewrite is not None and record["time"] is not None:
            original = record["time"]
            new = rewrite(original)
            if new != original:
                record["time"] = new
                note["time"] = original
        records.append(record)
        written.append(note)

    return LogRead(format=fmt, records=records, written=written)
