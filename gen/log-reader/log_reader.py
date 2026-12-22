"""Read a log file into one record per log entry."""

import datetime
import itertools
import json
import re
from dataclasses import dataclass


class LogReadError(Exception):
    """Raised when the log file cannot be opened."""


@dataclass(eq=True)
class LogRead:
    format: str
    records: list


_SAMPLE_SIZE = 200

_ACCESS = re.compile(
    r'(?P<host>\S+) (?P<ident>\S+) (?P<user>\S+) \[(?P<time>[^\]]+)\] '
    r'"(?P<method>[A-Z]+) (?P<path>\S+)(?: (?P<protocol>[^"]*))?" '
    r'(?P<status>\d{3}) (?P<size>\d+|-)'
    r'(?: "(?P<referer>[^"]*)" "(?P<agent>[^"]*)")?'
)
_ACCESS_FIELDS = (
    "host", "ident", "user", "time", "time_text", "method", "path",
    "protocol", "status", "size", "referer", "agent",
)

_SYSLOG = re.compile(
    r'(?P<time>[A-Z][a-z]{2} [ 0-9][0-9] [0-9]{2}:[0-9]{2}:[0-9]{2}) '
    r'(?P<host>\S+) (?P<program>[^\s\[:]+)(?:\[(?P<pid>[0-9]+)\])?: '
    r'(?P<message>.*)'
)

_LEVELED = re.compile(
    r'(?P<time>[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}'
    r'(?:[.,][0-9]+)?(?:Z|[+-][0-9]{2}:?[0-9]{2})?)\s+'
    r'\[?(?P<level>TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|SEVERE|FATAL|CRITICAL)\]?\s+'
    r'(?P<message>.*)'
)

_LOGFMT_PAIR = (
    r'([A-Za-z_][A-Za-z0-9_.-]*)=("((?:[^"\\]|\\.)*)"|\S*)(?=\s|$)'
)
_LOGFMT_LINE = re.compile(
    r'[A-Za-z_][A-Za-z0-9_.-]*=(?:"(?:[^"\\]|\\.)*"|\S*)(?=\s|$)'
    r'(?:\s+[A-Za-z_][A-Za-z0-9_.-]*=(?:"(?:[^"\\]|\\.)*"|\S*)(?=\s|$))+'
)
_LOGFMT_PAIRS = re.compile(_LOGFMT_PAIR)
_LOGFMT_ESCAPE = re.compile(r'\\(["\\])')

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_ACCESS_TIME = re.compile(
    r'(?P<d>[0-9]{2})/(?P<mon>' + "|".join(_MONTHS) + r')/(?P<y>[0-9]{4}):'
    r'(?P<h>[0-9]{2}):(?P<mi>[0-9]{2}):(?P<s>[0-9]{2}) '
    r'(?P<sign>[+-])(?P<oh>[0-9]{2})(?P<om>[0-9]{2})'
)
_LEVELED_TIME = re.compile(
    r'(?P<base>(?P<y>[0-9]{4})-(?P<mo>[0-9]{2})-(?P<d>[0-9]{2})[T ]'
    r'(?P<h>[0-9]{2}):(?P<mi>[0-9]{2}):(?P<s>[0-9]{2}))'
    r'(?P<frac>[.,][0-9]+)?'
    r'(?:(?P<z>Z)|(?P<sign>[+-])(?P<oh>[0-9]{2}):?(?P<om>[0-9]{2}))?'
)


def _valid(y, mo, d, h, mi, s, oh, om):
    try:
        datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s))
    except ValueError:
        return False
    return int(oh) <= 23 and int(om) <= 59


def _access_time(text):
    m = _ACCESS_TIME.fullmatch(text)
    if m is None:
        return text
    mo = _MONTHS.index(m["mon"]) + 1
    if not _valid(m["y"], mo, m["d"], m["h"], m["mi"], m["s"], m["oh"], m["om"]):
        return text
    return (f'{m["y"]}-{mo:02d}-{m["d"]}T{m["h"]}:{m["mi"]}:{m["s"]}'
            f'{m["sign"]}{m["oh"]}:{m["om"]}')


def _leveled_time(text):
    m = _LEVELED_TIME.fullmatch(text)
    if not _valid(m["y"], m["mo"], m["d"], m["h"], m["mi"], m["s"],
                  m["oh"] or "00", m["om"] or "00"):
        return text
    zone = f'{m["sign"]}{m["oh"]}:{m["om"]}' if m["sign"] else (m["z"] or "")
    return m["base"] + (m["frac"] or "").replace(",", ".") + zone


def _parse_json(text):
    if not text.startswith("{"):
        return None
    try:
        return json.loads(text, parse_int=str, parse_float=str, parse_constant=str)
    except ValueError:
        return None


def _parse_access(text):
    m = _ACCESS.fullmatch(text)
    if m is None:
        return None
    values = m.groupdict()
    values["time_text"] = values["time"]
    values["time"] = _access_time(values["time"])
    return {k: (None if values[k] == "-" else values[k]) for k in _ACCESS_FIELDS}


def _parse_syslog(text):
    m = _SYSLOG.fullmatch(text)
    if m is None:
        return None
    return m.groupdict()


def _parse_leveled(text):
    m = _LEVELED.fullmatch(text)
    if m is None:
        return None
    return {
        "time": _leveled_time(m["time"]),
        "time_text": m["time"],
        "level": m["level"],
        "message": m["message"],
    }


def _parse_logfmt(text):
    if _LOGFMT_LINE.fullmatch(text) is None:
        return None
    fields = {}
    for m in _LOGFMT_PAIRS.finditer(text):
        if m.group(3) is None:
            fields[m.group(1)] = m.group(2)
        else:
            fields[m.group(1)] = _LOGFMT_ESCAPE.sub(r"\1", m.group(3))
    return fields


_PARSERS = (
    ("json", _parse_json),
    ("access", _parse_access),
    ("syslog", _parse_syslog),
    ("leveled", _parse_leveled),
    ("logfmt", _parse_logfmt),
)


def _lines(f):
    codec = "utf-8-sig"
    for num, raw in enumerate(f, 1):
        text = raw.decode(codec, errors="replace").rstrip()
        codec = "utf-8"
        if text:
            yield num, text


def _detect(sample):
    best_name, best_parser, best_count = "lines", None, 0
    for name, parser in _PARSERS:
        count = sum(1 for _, text in sample if parser(text) is not None)
        if count > best_count:
            best_name, best_parser, best_count = name, parser, count
    if 0 < len(sample) <= best_count * 2:
        return best_name, best_parser
    return "lines", None


def read_log(path):
    try:
        f = open(path, "rb")
    except OSError as exc:
        raise LogReadError(str(exc)) from exc
    records = []
    with f:
        lines = _lines(f)
        sample = list(itertools.islice(lines, _SAMPLE_SIZE))
        fmt, parser = _detect(sample)
        stream = itertools.chain(sample, lines)
        if parser is None:
            for num, text in stream:
                records.append({"log_line": str(num), "message": text})
            return LogRead(format=fmt, records=records)
        field = "message" if fmt in ("syslog", "leveled") else "unparsed"
        joined = False
        for num, text in stream:
            fields = parser(text)
            if fields is not None:
                record = {"log_line": str(num)}
                record.update((k, v) for k, v in fields.items() if k != "log_line")
                records.append(record)
                joined = False
            elif not records:
                records.append({"log_line": str(num), field: text})
                joined = True
            elif joined or field == "message":
                records[-1][field] += "\n" + text
            else:
                records[-1][field] = text
                joined = True
    return LogRead(format=fmt, records=records)
