"""Log reader: reads a log file into one record per log entry."""

import datetime
import itertools
import json
import re
from dataclasses import dataclass


@dataclass(eq=True)
class LogRead:
    format: str
    records: list
    written: list


class LogReadError(Exception):
    pass


_SAMPLE_SIZE = 200

_ACCESS_RE = re.compile(
    r'(?P<host>\S+) (?P<ident>\S+) (?P<user>\S+) \[(?P<time>[^\]]+)\] '
    r'"(?P<method>[A-Z]+) (?P<path>\S+)(?: (?P<protocol>[^"]*))?" '
    r'(?P<status>\d{3}) (?P<size>\d+|-)'
    r'(?: "(?P<referer>[^"]*)" "(?P<agent>[^"]*)")?'
)

_SYSLOG_RE = re.compile(
    r"(?P<time>[A-Z][a-z]{2} [ 0-9][0-9] [0-9]{2}:[0-9]{2}:[0-9]{2}) "
    r"(?P<host>\S+) (?P<program>[^\s\[:]+)(?:\[(?P<pid>[0-9]+)\])?: "
    r"(?P<message>.*)"
)

_LEVELED_RE = re.compile(
    r"(?P<time>[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:[.,][0-9]+)?(?:Z|[+-][0-9]{2}:?[0-9]{2})?)\s+"
    r"\[?(?P<level>TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|SEVERE|FATAL|CRITICAL)\]?\s+"
    r"(?P<message>.*)"
)

_LOGFMT_PAIR = (
    r'([A-Za-z_][A-Za-z0-9_.-]*)=("(?:[^"\\]|\\.)*"(?=\s|$)|\S*)'
)
_LOGFMT_LINE_RE = re.compile(_LOGFMT_PAIR + r"(?:\s+" + _LOGFMT_PAIR + r")+")
_LOGFMT_PAIR_RE = re.compile(_LOGFMT_PAIR)
_LOGFMT_ESCAPE_RE = re.compile(r'\\(["\\])')

_MONTHS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}

_ACCESS_TIME_RE = re.compile(
    r"([0-9]{2})/(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)/([0-9]{4}):"
    r"([0-9]{2}):([0-9]{2}):([0-9]{2}) ([+-])([0-9]{2})([0-9]{2})"
)

_LEVELED_TIME_RE = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})([T ])([0-9]{2}):([0-9]{2}):([0-9]{2})"
    r"(?:[.,]([0-9]+))?(Z|([+-])([0-9]{2}):?([0-9]{2}))?"
)


def _match_json(line):
    if not line.startswith("{"):
        return None
    try:
        obj = json.loads(line, parse_int=str, parse_float=str, parse_constant=str)
    except ValueError:
        return None
    return {key: value for key, value in obj.items() if key != "log_line"}


def _match_access(line):
    m = _ACCESS_RE.fullmatch(line)
    if m is None:
        return None
    return {key: (None if value == "-" else value) for key, value in m.groupdict().items()}


def _match_syslog(line):
    m = _SYSLOG_RE.fullmatch(line)
    if m is None:
        return None
    return m.groupdict()


def _match_leveled(line):
    m = _LEVELED_RE.fullmatch(line)
    if m is None:
        return None
    return m.groupdict()


def _match_logfmt(line):
    if _LOGFMT_LINE_RE.fullmatch(line) is None:
        return None
    fields = {}
    for m in _LOGFMT_PAIR_RE.finditer(line):
        value = m.group(2)
        if value.startswith('"') and len(value) >= 2 and value.endswith('"') and _is_quoted(value):
            value = _LOGFMT_ESCAPE_RE.sub(r"\1", value[1:-1])
        fields[m.group(1)] = value
    return fields


_QUOTED_RE = re.compile(r'"(?:[^"\\]|\\.)*"')


def _is_quoted(value):
    return _QUOTED_RE.fullmatch(value) is not None


def _match_lines(line):
    return {"message": line}


_ORDER = ("json", "access", "syslog", "leveled", "logfmt")

_MATCHERS = {
    "json": _match_json,
    "access": _match_access,
    "syslog": _match_syslog,
    "leveled": _match_leveled,
    "logfmt": _match_logfmt,
    "lines": _match_lines,
}


def _valid(year, month, day, hour, minute, second, offset_hour, offset_minute):
    try:
        datetime.date(int(year), month, int(day))
    except ValueError:
        return False
    return (
        int(hour) <= 23
        and int(minute) <= 59
        and int(second) <= 59
        and int(offset_hour) <= 23
        and int(offset_minute) <= 59
    )


def _access_time(time):
    m = _ACCESS_TIME_RE.fullmatch(time)
    if m is None:
        return time
    day, mon, year, hh, mm, ss, sign, oh, om = m.groups()
    month = _MONTHS[mon]
    if not _valid(year, month, day, hh, mm, ss, oh, om):
        return time
    return f"{year}-{month:02d}-{day}T{hh}:{mm}:{ss}{sign}{oh}:{om}"


def _leveled_time(time):
    m = _LEVELED_TIME_RE.fullmatch(time)
    year, mon, day, sep, hh, mm, ss, frac, zone, sign, oh, om = m.groups()
    if not _valid(year, int(mon), day, hh, mm, ss, oh or "0", om or "0"):
        return time
    out = f"{year}-{mon}-{day}{sep}{hh}:{mm}:{ss}"
    if frac is not None:
        out += "." + frac
    if sign is not None:
        out += f"{sign}{oh}:{om}"
    elif zone is not None:
        out += zone
    return out


_TIME_CONVERTERS = {
    "access": _access_time,
    "leveled": _leveled_time,
}


def _rewrite_time(fmt, record):
    convert = _TIME_CONVERTERS.get(fmt)
    if convert is None:
        return {}
    time = record["time"]
    if time is None:
        return {}
    new = convert(time)
    if new == time:
        return {}
    record["time"] = new
    return {"time": time}


def _lines(f):
    for number, raw in enumerate(f, 1):
        text = raw.decode("utf-8", "surrogateescape")
        if number == 1 and text.startswith("\ufeff"):
            text = text[1:]
        if text.endswith("\n"):
            text = text[:-1]
        if text.endswith("\r"):
            text = text[:-1]
        yield number, text


def _detect(sample):
    best, best_count = "lines", 0
    for name in _ORDER:
        matcher = _MATCHERS[name]
        count = sum(1 for line in sample if matcher(line) is not None)
        if count > best_count:
            best, best_count = name, count
    if best_count * 2 >= len(sample):
        return best
    return "lines"


def read_log(path: str) -> LogRead:
    try:
        f = open(path, "rb")
    except OSError as exc:
        raise LogReadError(str(exc)) from exc
    records = []
    written = []
    with f:
        lines = _lines(f)
        head = []
        sample = []
        for number, text in lines:
            head.append((number, text))
            if text.strip():
                sample.append(text.rstrip())
                if len(sample) == _SAMPLE_SIZE:
                    break
        fmt = _detect(sample)
        matcher = _MATCHERS[fmt]
        key = "message" if fmt in ("syslog", "leveled") else "unparsed"
        for number, text in itertools.chain(head, lines):
            if not text.strip():
                continue
            line = text.rstrip()
            fields = matcher(line)
            if fields is not None:
                record = {"log_line": str(number), **fields}
                records.append(record)
                written.append(_rewrite_time(fmt, record))
            elif records:
                previous = records[-1]
                if key in previous:
                    previous[key] += "\n" + line
                else:
                    previous[key] = line
            else:
                records.append({"log_line": str(number), key: line})
                written.append({})
    return LogRead(format=fmt, records=records, written=written)
