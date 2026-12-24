"""Tree Reader: reads JSON, JSON Lines and XML files into JSON-shaped trees."""

import importlib.util
import json
import os
import sys
from xml.parsers import expat


class TreeReadError(Exception):
    """Raised when a file cannot be read as a tree."""


def _tool_root_gen():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load_dependency(repo_root, slug, module_name):
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        gen_dir = _tool_root_gen()
        if gen_dir is not None:
            directory = os.path.join(os.path.dirname(gen_dir), "gen", slug)
    file_path = os.path.realpath(os.path.join(directory, module_name + ".py"))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _parse_json(text, line_offset):
    try:
        return json.loads(text, parse_int=str, parse_float=str, parse_constant=str)
    except json.JSONDecodeError as e:
        raise TreeReadError(
            "invalid JSON at line %d: %s" % (line_offset + e.lineno, e.msg)
        )


def _read_json(path, repo_root, lines):
    text_decoder = _load_dependency(repo_root, "text-decoder", "text_decoder")
    text = _get(text_decoder, "read_text")(path)
    if not lines:
        return _parse_json(text, 0)
    values = []
    for index, line in enumerate(text.split("\n")):
        if line.strip():
            values.append(_parse_json(line, index))
    return values


def _local(name):
    return name.rsplit(" ", 1)[-1]


class _Node:
    __slots__ = ("name", "attrs", "children", "text", "has_child")

    def __init__(self, name, attrs):
        self.name = name
        self.attrs = attrs
        self.children = []
        self.text = []
        self.has_child = False


def _convert(node):
    if not node.attrs and not node.children:
        text = "".join(node.text).strip()
        return text if text else None
    result = {}
    attrs = node.attrs
    for i in range(0, len(attrs), 2):
        result["@" + _local(attrs[i])] = attrs[i + 1].strip()
    groups = {}
    for child in node.children:
        groups.setdefault(child.name, []).append(_convert(child))
    for tag, values in groups.items():
        result[tag] = values[0] if len(values) == 1 else values
    text = "".join(node.text).strip()
    if text:
        result["#text"] = text
    return result


def _read_xml(path):
    with open(path, "rb") as f:
        data = f.read()

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.ordered_attributes = True
    parser.buffer_text = True

    stack = []
    roots = []

    def start(name, attrs):
        node = _Node(_local(name), attrs)
        if stack:
            parent = stack[-1]
            parent.children.append(node)
            parent.has_child = True
        else:
            roots.append(node)
        stack.append(node)

    def end(name):
        stack.pop()

    def chars(data):
        if stack:
            node = stack[-1]
            if not node.has_child:
                node.text.append(data)

    def entity_decl(*args):
        raise TreeReadError("XML entity declarations are not allowed")

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    parser.EntityDeclHandler = entity_decl

    try:
        parser.Parse(data, True)
    except expat.ExpatError as e:
        raise TreeReadError("invalid XML: %s" % e)
    return _convert(roots[0])


def read_tree(path, *, repo_root="."):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        return _read_json(path, repo_root, False)
    if ext in (".jsonl", ".ndjson"):
        return _read_json(path, repo_root, True)
    if ext == ".xml":
        return _read_xml(path)
    raise TreeReadError("unsupported file extension: %r" % ext)
