"""Log Reader: reads a log file into one record per log entry."""

import json
import re
from dataclasses import dataclass

__all__ = ["LogRead", "LogReadError", "read_log"]

_SAMPLE_SIZE = 200


class LogReadError(Exception):
    """Raised when the log file cannot be opened."""


@dataclass(eq=True)
class LogRead:
    format: str
    records: list


# --- format matchers -------------------------------------------------------


def _literal(text):
    return text


def _match_json(text):
    if not text.startswith("{"):
        return None
    try:
        obj = json.loads(
            text,
            parse_int=_literal,
            parse_float=_literal,
            parse_constant=_literal,
        )
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    return {key: value for key, value in obj.items() if key != "log_line"}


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
    r'(?P<key>[A-Za-z_][A-Za-z0-9_.-]*)='
    r'(?:"(?P<quoted>(?:[^"\\]|\\.)*)"(?=\s|$)|(?P<bare>\S*))'
)
_LOGFMT_PAIR_RE = re.compile(_LOGFMT_PAIR)
_LOGFMT_LINE_RE = re.compile(
    _LOGFMT_PAIR.replace("?P<key>", "?:")
    .replace("?P<quoted>", "?:")
    .replace("?P<bare>", "?:")
)
_LOGFMT_LINE_RE = re.compile(
    "{pair}(?:\\s+{pair})+".format(pattern="", pair=_LOGFMT_LINE_RE.pattern)
)
_UNESCAPE_RE = re.compile(r'\\(["\\])')


def _match_access(text):
    match = _ACCESS_RE.fullmatch(text)
    if match is None:
        return None
    return {
        key: (None if value == "-" else value)
        for key, value in match.groupdict().items()
    }


def _match_syslog(text):
    match = _SYSLOG_RE.fullmatch(text)
    if match is None:
        return None
    return match.groupdict()


def _match_leveled(text):
    match = _LEVELED_RE.fullmatch(text)
    if match is None:
        return None
    return match.groupdict()


def _match_logfmt(text):
    if _LOGFMT_LINE_RE.fullmatch(text) is None:
        return None
    fields = {}
    for match in _LOGFMT_PAIR_RE.finditer(text):
        quoted = match.group("quoted")
        if quoted is not None:
            value = _UNESCAPE_RE.sub(r"\1", quoted)
        else:
            value = match.group("bare")
        fields[match.group("key")] = value
    return fields


_FORMATS = (
    ("json", _match_json),
    ("access", _match_access),
    ("syslog", _match_syslog),
    ("leveled", _match_leveled),
    ("logfmt", _match_logfmt),
)
_MATCHERS = dict(_FORMATS)


# --- reading ---------------------------------------------------------------


def _non_blank_lines(handle):
    """Yield (line number, line with trailing whitespace removed) per non-blank line."""
    number = 0
    for raw in handle:
        number += 1
        if raw.endswith(b"\n"):
            raw = raw[:-1]
        line = raw.decode("utf-8", errors="replace")
        if number == 1 and line.startswith("\ufeff"):
            line = line[1:]
        if line.endswith("\r"):
            line = line[:-1]
        if not line.strip():
            continue
        yield number, line.rstrip()


def _detect(sample):
    best_name = None
    best_count = -1
    for name, matcher in _FORMATS:
        count = sum(1 for text in sample if matcher(text) is not None)
        if count > best_count:
            best_name = name
            best_count = count
    if sample and best_count * 2 >= len(sample):
        return best_name
    return "lines"


def _adder(fmt, records):
    if fmt == "lines":

        def add(number, text):
            records.append({"log_line": str(number), "message": text})

        return add

    matcher = _MATCHERS[fmt]
    target = "message" if fmt in ("syslog", "leveled") else "unparsed"

    def add(number, text):
        fields = matcher(text)
        if fields is not None:
            record = {"log_line": str(number)}
            record.update(fields)
            records.append(record)
        elif records:
            last = records[-1]
            if target in last:
                last[target] = last[target] + "\n" + text
            else:
                last[target] = text
        else:
            records.append({"log_line": str(number), target: text})

    return add


def read_log(path):
    try:
        handle = open(path, "rb")
    except OSError as exc:
        raise LogReadError(f"cannot open log file: {path}") from exc
    with handle:
        lines = _non_blank_lines(handle)
        sample = []
        for item in lines:
            sample.append(item)
            if len(sample) >= _SAMPLE_SIZE:
                break
        fmt = _detect([text for _, text in sample])
        records = []
        add = _adder(fmt, records)
        for number, text in sample:
            add(number, text)
        for number, text in lines:
            add(number, text)
    return LogRead(format=fmt, records=records)
