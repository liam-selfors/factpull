"""Text Decoder: one rule for turning the bytes of a text source into text."""

import re

ENCODINGS = ("utf-8", "utf-16-le", "utf-16-be", "cp1252")

_READS = []

_GOOD = re.compile("[^\x00-\x7f\ud800-\udfff]")
_BAD = re.compile("[\udc80-\udcff]")

_BOMS = (
    (b"\xef\xbb\xbf", "utf-8"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
)


def _choose(data):
    for mark, encoding in _BOMS:
        if data.startswith(mark):
            return encoding, data[len(mark):]

    if len(data) >= 8:
        head = data[:4096]
        odd = head[1::2]
        if odd.count(0) * 10 >= len(odd) * 4:
            return "utf-16-le", data
        even = head[0::2]
        if even.count(0) * 10 >= len(even) * 4:
            return "utf-16-be", data

    try:
        data.decode("utf-8")
        return "utf-8", data
    except UnicodeDecodeError as error:
        if (
            error.reason == "unexpected end of data"
            and error.end == len(data)
            and (len(data) - error.start >= 2 or not data[:error.start].isascii())
        ):
            return "utf-8", data

    text = data.decode("utf-8", "surrogateescape")
    good = _GOOD.subn("", text)[1]
    bad = _BAD.subn("", text)[1]
    if good >= bad:
        return "utf-8", data
    return "cp1252", data


def decode(data, path, member=None):
    encoding, body = _choose(data)
    if encoding in ("utf-8", "cp1252"):
        text = body.decode(encoding, "surrogateescape")
    elif len(body) % 2:
        text = body[:-1].decode(encoding, "surrogatepass") + chr(0xDC00 + body[-1])
    else:
        text = body.decode(encoding, "surrogatepass")
    if encoding != "utf-8":
        _READS.append([path, member, encoding])
    return text


def read_text(path):
    with open(path, "rb") as handle:
        data = handle.read()
    return decode(data, path)


def reads():
    return [list(entry) for entry in _READS]


def reset_reads():
    _READS.clear()
