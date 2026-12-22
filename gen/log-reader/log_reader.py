"""Log Reader: reads a log file into one record per log entry."""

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

_ACCESS = re.compile(
    r'(?P<host>\S+) (?P<ident>\S+) (?P<user>\S+) \[(?P<time>[^\]]+)\] '
    r'"(?P<method>[A-Z]+) (?P<path>\S+)(?: (?P<protocol>[^"]*))?" '
    r'(?P<status>\d{3}) (?P<size>\d+|-)(?: "(?P<referer>[^"]*)" "(?P<agent>[^"]*)")?'
)

_SYSLOG = re.compile(
    r'(?P<time>[A-Z][a-z]{2} [ 0-9][0-9] [0-9]{2}:[0-9]{2}:[0-9]{2}) '
    r'(?P<host>\S+) (?P<program>[^\s\[:]+)(?:\[(?P<pid>[0-9]+)\])?: (?P<message>.*)'
)

_LEVELED = re.compile(
    r'(?P<time>[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}'
    r'(?:[.,][0-9]+)?(?:Z|[+-][0-9]{2}:?[0-9]{2})?)\s+'
    r'\[?(?P<level>TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|SEVERE|FATAL|CRITICAL)\]?\s+'
    r'(?P<message>.*)'
)

_LOGFMT_PAIR = re.compile(
    r'([A-Za-z_][A-Za-z0-9_.-]*)=(?:"((?:\\.|[^"\\])*)"|(\S*))(?:\s+|\Z)'
)
_LOGFMT_ESCAPE = re.compile(r'\\(.)')

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

_ACCESS_TIME = re.compile(
    r'([0-9]{2})/(' + "|".join(_MONTHS) + r')/([0-9]{4}):([0-9]{2}):([0-9]{2}):([0-9]{2}) '
    r'([+-])([0-9]{2})([0-9]{2})'
)

_LEVELED_TIME = re.compile(
    r'([0-9]{4})-([0-9]{2})-([0-9]{2})([T ])([0-9]{2}):([0-9]{2}):([0-9]{2})'
    r'((?:[.,][0-9]+)?)((?:Z|([+-])([0-9]{2}):?([0-9]{2}))?)'
)


def _match_json(line):
    text = line.rstrip()
    if not text.startswith("{"):
        return None
    try:
        obj = json.loads(text, parse_int=str, parse_float=str, parse_constant=str)
    except ValueError:
        return None
    obj.pop("log_line", None)
    return obj


def _regex_matcher(pattern):
    def match(line):
        m = pattern.fullmatch(line.rstrip())
        if m is None:
            return None
        return m.groupdict()
    return match


def _unescape(match):
    char = match.group(1)
    if char in '"\\':
        return char
    return match.group(0)


def _match_logfmt(line):
    text = line.rstrip()
    fields = {}
    pairs = 0
    pos = 0
    while pos < len(text):
        m = _LOGFMT_PAIR.match(text, pos)
        if m is None:
            return None
        key, quoted, bare = m.groups()
        if quoted is not None:
            fields[key] = _LOGFMT_ESCAPE.sub(_unescape, quoted)
        else:
            fields[key] = bare
        pairs += 1
        pos = m.end()
    if pairs < 2:
        return None
    return fields


_ORDER = ("json", "access", "syslog", "leveled", "logfmt")

_MATCHERS = {
    "json": _match_json,
    "access": _regex_matcher(_ACCESS),
    "syslog": _regex_matcher(_SYSLOG),
    "leveled": _regex_matcher(_LEVELED),
    "logfmt": _match_logfmt,
}


def _valid(year, month, day, hour, minute, second, off_hour, off_minute):
    try:
        datetime.date(year, month, day)
    except ValueError:
        return False
    return hour < 24 and minute < 60 and second < 60 and off_hour < 24 and off_minute < 60


def _access_time(text):
    m = _ACCESS_TIME.fullmatch(text)
    if m is None:
        return text
    day, mon, year, hour, minute, second, sign, off_hour, off_minute = m.groups()
    month = _MONTHS.index(mon) + 1
    if not _valid(int(year), month, int(day), int(hour), int(minute), int(second),
                  int(off_hour), int(off_minute)):
        return text
    return f"{year}-{month:02d}-{day}T{hour}:{minute}:{second}{sign}{off_hour}:{off_minute}"


def _leveled_time(text):
    m = _LEVELED_TIME.fullmatch(text)
    (year, month, day, sep, hour, minute, second, frac, zone,
     sign, off_hour, off_minute) = m.groups()
    if not _valid(int(year), int(month), int(day), int(hour), int(minute), int(second),
                  int(off_hour or 0), int(off_minute or 0)):
        return text
    if sign:
        zone = f"{sign}{off_hour}:{off_minute}"
    return f"{year}-{month}-{day}{sep}{hour}:{minute}:{second}{frac.replace(',', '.')}{zone}"


_TIME_CONVERTERS = {"access": _access_time, "leveled": _leveled_time}


def _finish(fmt, fields):
    written = {}
    convert = _TIME_CONVERTERS.get(fmt)
    if convert is not None:
        original = fields["time"]
        converted = convert(original)
        if converted != original:
            fields["time"] = converted
            written["time"] = original
    if fmt == "access":
        fields = {key: None if value == "-" else value for key, value in fields.items()}
    return fields, written


def _lines(handle):
    for number, raw in enumerate(handle, 1):
        line = raw.decode("utf-8", "replace")
        if line.endswith("\n"):
            line = line[:-1]
        if line.endswith("\r"):
            line = line[:-1]
        if number == 1:
            line = line.removeprefix("\ufeff")
        yield number, line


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
        handle = open(path, "rb")
    except OSError as exc:
        raise LogReadError(str(exc)) from exc
    records = []
    written = []
    with handle:
        lines = _lines(handle)
        sample = []
        for number, line in lines:
            if line.strip():
                sample.append((number, line))
                if len(sample) == _SAMPLE_SIZE:
                    break
        fmt = _detect([line for _, line in sample])
        matcher = _MATCHERS.get(fmt)
        cont_field = "message" if fmt in ("syslog", "leveled", "lines") else "unparsed"
        for number, line in itertools.chain(sample, lines):
            if not line.strip():
                continue
            fields = matcher(line) if matcher is not None else None
            if fields is not None:
                fields, record_written = _finish(fmt, fields)
                record = {"log_line": str(number)}
                record.update(fields)
                records.append(record)
                written.append(record_written)
                continue
            text = line.rstrip()
            if matcher is None or not records:
                records.append({"log_line": str(number), cont_field: text})
                written.append({})
                continue
            record = records[-1]
            if cont_field in record:
                record[cont_field] = record[cont_field] + "\n" + text
            else:
                record[cont_field] = text
    return LogRead(format=fmt, records=records, written=written)
