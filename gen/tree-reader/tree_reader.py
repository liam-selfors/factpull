"""Read JSON, JSON Lines and XML files into JSON-shaped trees."""

import json
import os
from xml.parsers import expat


class TreeReadError(Exception):
    """Raised when a file cannot be read as a tree."""


def _literal(text):
    return text


def _loads(text):
    return json.loads(
        text,
        parse_int=_literal,
        parse_float=_literal,
        parse_constant=_literal,
    )


def _read_text(path):
    with open(path, "rb") as handle:
        data = handle.read()
    text = data.decode("utf-8")
    if text.startswith("\ufeff"):
        text = text[1:]
    return text


def _read_json(path):
    text = _read_text(path)
    try:
        return _loads(text)
    except json.JSONDecodeError as exc:
        raise TreeReadError(
            "invalid JSON at line %d: %s" % (exc.lineno, exc.msg)
        ) from None


def _read_json_lines(path):
    text = _read_text(path)
    values = []
    for index, line in enumerate(text.split("\n")):
        if not line.strip():
            continue
        try:
            values.append(_loads(line))
        except json.JSONDecodeError as exc:
            raise TreeReadError(
                "invalid JSON at line %d: %s"
                % (index + exc.lineno, exc.msg)
            ) from None
    return values


def _local(name):
    return name.rsplit(" ", 1)[-1]


class _Element:
    __slots__ = ("attrs", "children", "text", "has_child")

    def __init__(self, attrs):
        self.attrs = attrs
        self.children = []
        self.text = []
        self.has_child = False


def _convert(element):
    text = "".join(element.text).strip()
    if not element.attrs and not element.children:
        return text if text else None
    result = {}
    attrs = element.attrs
    for i in range(0, len(attrs), 2):
        result["@" + _local(attrs[i])] = attrs[i + 1].strip()
    groups = {}
    for tag, value in element.children:
        groups.setdefault(tag, []).append(value)
    for tag, values in groups.items():
        result[tag] = values[0] if len(values) == 1 else values
    if text:
        result["#text"] = text
    return result


def _read_xml(path):
    with open(path, "rb") as handle:
        data = handle.read()

    stack = []
    root = []

    def start(name, attrs):
        if stack:
            stack[-1].has_child = True
        stack.append(_Element(attrs))

    def end(name):
        element = stack.pop()
        value = _convert(element)
        if stack:
            stack[-1].children.append((_local(name), value))
        else:
            root.append(value)

    def chars(data):
        if stack and not stack[-1].has_child:
            stack[-1].text.append(data)

    def entity_decl(*args):
        raise TreeReadError("XML document declares an entity")

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True
    parser.ordered_attributes = True
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    parser.EntityDeclHandler = entity_decl
    try:
        parser.Parse(data, True)
    except expat.ExpatError as exc:
        raise TreeReadError("invalid XML: %s" % exc) from None
    return root[0]


def read_tree(path):
    """Read the file at ``path`` into one JSON-shaped tree."""
    extension = os.path.splitext(path)[1].lower()
    if extension == ".json":
        return _read_json(path)
    if extension in (".jsonl", ".ndjson"):
        return _read_json_lines(path)
    if extension == ".xml":
        return _read_xml(path)
    raise TreeReadError("unsupported file extension: %r" % extension)
