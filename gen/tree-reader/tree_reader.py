"""Read JSON, JSON Lines and XML files into JSON-shaped trees."""

import json
import os
from xml.parsers import expat


class TreeReadError(Exception):
    """Raised when a file cannot be read as a tree."""


def _parse_json_value(text):
    return json.loads(
        text,
        parse_int=str,
        parse_float=str,
        parse_constant=str,
    )


def _decode_json_bytes(data):
    text = data.decode("utf-8", errors="surrogateescape")
    if text.startswith("\ufeff"):
        text = text[1:]
    return text


def _read_json(path, data):
    text = _decode_json_bytes(data)
    try:
        return _parse_json_value(text)
    except json.JSONDecodeError as e:
        raise TreeReadError(
            "invalid JSON in %s: line %d: %s" % (path, e.lineno, e.msg)
        ) from None


def _read_json_lines(path, data):
    text = _decode_json_bytes(data)
    values = []
    for index, line in enumerate(text.split("\n")):
        if not line.strip():
            continue
        try:
            values.append(_parse_json_value(line))
        except json.JSONDecodeError as e:
            raise TreeReadError(
                "invalid JSON in %s: line %d: %s"
                % (path, index + e.lineno, e.msg)
            ) from None
    return values


class _EntityDeclared(Exception):
    pass


def _local_name(name):
    return name.rsplit(" ", 1)[-1]


class _Node:
    __slots__ = ("attrs", "children", "text")

    def __init__(self, attrs):
        self.attrs = attrs
        self.children = []
        self.text = []


def _convert(node):
    if not node.attrs and not node.children:
        text = "".join(node.text).strip()
        return text if text else None
    result = {}
    for name, value in node.attrs:
        result["@" + name] = value.strip()
    groups = {}
    for tag, value in node.children:
        groups.setdefault(tag, []).append(value)
    for tag, items in groups.items():
        result[tag] = items[0] if len(items) == 1 else items
    text = "".join(node.text).strip()
    if text:
        result["#text"] = text
    return result


def _read_xml(path, data):
    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True
    parser.ordered_attributes = True

    stack = []
    holder = {}

    def start(name, attributes):
        attrs = []
        for i in range(0, len(attributes), 2):
            attrs.append((_local_name(attributes[i]), attributes[i + 1]))
        stack.append((_local_name(name), _Node(attrs)))

    def end(name):
        tag, node = stack.pop()
        value = _convert(node)
        if stack:
            stack[-1][1].children.append((tag, value))
        else:
            holder["root"] = value

    def chars(text):
        if stack:
            node = stack[-1][1]
            if not node.children:
                node.text.append(text)

    def entity_decl(*args):
        raise _EntityDeclared()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    parser.EntityDeclHandler = entity_decl

    try:
        parser.Parse(data, True)
    except _EntityDeclared:
        raise TreeReadError(
            "XML document %s declares an entity" % path
        ) from None
    except expat.ExpatError as e:
        raise TreeReadError("invalid XML in %s: %s" % (path, e)) from None
    return holder["root"]


def read_tree(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        reader = _read_json
    elif ext in (".jsonl", ".ndjson"):
        reader = _read_json_lines
    elif ext == ".xml":
        reader = _read_xml
    else:
        raise TreeReadError("unsupported file extension %r: %s" % (ext, path))
    with open(path, "rb") as f:
        data = f.read()
    return reader(path, data)
