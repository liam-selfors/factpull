"""LLM Client: the one place Factpull calls a model, via the `claude` command."""

import hashlib
import json
import os
import subprocess
import tempfile

USAGE_FIELDS = ("uncached", "cache_write", "cache_read", "output")
COMMAND_ENV = "FACTPULL_CLAUDE"

_USAGE_SOURCES = (
    ("uncached", "input_tokens"),
    ("cache_write", "cache_creation_input_tokens"),
    ("cache_read", "cache_read_input_tokens"),
    ("output", "output_tokens"),
)


class LlmError(Exception):
    def __init__(self, category, message):
        super().__init__(message)
        self.category = category


def _zero_totals():
    totals = {"calls": 0, "cached": 0, "unrecorded": 0}
    for field in USAGE_FIELDS:
        totals[field] = 0
    return totals


_totals = _zero_totals()


def reset_usage():
    global _totals
    _totals = _zero_totals()


def usage_totals():
    return dict(_totals)


def cache_key(model, system, prompt, schema):
    text = json.dumps(
        {"model": model, "system": system, "prompt": prompt, "schema": schema},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clean_str(s):
    return "".join("\ufffd" if "\ud800" <= ch <= "\udfff" else ch for ch in s)


def _clean(value):
    if isinstance(value, str):
        return _clean_str(value)
    if isinstance(value, dict):
        return {_clean(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def _usage_of(obj):
    raw = obj.get("usage")
    if not isinstance(raw, dict):
        return None
    usage = {}
    for field, source in _USAGE_SOURCES:
        v = raw.get(source)
        usage[field] = v if isinstance(v, int) and not isinstance(v, bool) else 0
    return usage


def _result_object(stdout):
    try:
        data = json.loads(stdout)
    except (ValueError, TypeError):
        return None
    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        found = None
        for item in data:
            if isinstance(item, dict) and item.get("type") == "result":
                found = item
        return found
    return None


def _record(obj):
    _totals["calls"] += 1
    usage = _usage_of(obj)
    if usage is None:
        _totals["unrecorded"] += 1
    else:
        for field in USAGE_FIELDS:
            _totals[field] += usage[field]
    return usage


def _write_cache(path, text):
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def call(system, prompt, schema, *, model, cache_dir=None, timeout=300,
         runner=subprocess.run, environ=None):
    if environ is None:
        environ = os.environ

    path = None
    if cache_dir is not None:
        key = cache_key(model, system, prompt, schema)
        path = os.path.join(cache_dir, key[:2], key + ".json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                stored = json.load(f)
            _totals["cached"] += 1
            return _clean(stored["response"])

    command = environ.get(COMMAND_ENV, "claude")
    argv = [
        command, "-p", "--model", model, "--tools", "", "--safe-mode",
        "--settings", '{"verbose":false}',
        "--output-format", "json",
        "--json-schema", json.dumps(schema, sort_keys=True, separators=(",", ":")),
        "--system-prompt", system,
    ]
    env = dict(environ)
    env.pop("ANTHROPIC_API_KEY", None)

    try:
        proc = runner(argv, input=prompt, capture_output=True, text=True,
                      timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise LlmError("timeout", f"{command} timed out after {timeout} seconds")
    except FileNotFoundError:
        raise LlmError(
            "not_found",
            f"command {command!r} not found; install it or set {COMMAND_ENV}",
        )

    returncode = proc.returncode if not isinstance(proc, dict) else proc["returncode"]
    stdout = proc.stdout if not isinstance(proc, dict) else proc["stdout"]
    stderr = (proc.stderr if not isinstance(proc, dict) else proc["stderr"]) or ""

    obj = _result_object(stdout)
    usage = _record(obj) if obj is not None else None

    if returncode != 0 or (obj is not None and obj.get("is_error") is True):
        result_text = obj.get("result") if obj is not None else None
        if not isinstance(result_text, str):
            result_text = ""
        checked = (result_text + "\n" + stderr).lower()
        if "rate limit" in checked or "429" in checked:
            category = "rate_limit"
        elif any(w in checked for w in ("login", "auth", "401", "403")):
            category = "auth"
        else:
            category = "failed"
        text = result_text or stderr
        raise LlmError(category, f"{command} failed: {text[:500]}")

    if obj is None:
        raise LlmError("bad_output", f"{command} gave no result object")
    structured = obj.get("structured_output")
    if not isinstance(structured, dict):
        raise LlmError("bad_output", f"{command} result has no structured_output object")

    result = _clean(structured)

    if path is not None:
        payload = {"model": model, "response": result}
        if usage is not None:
            payload["usage"] = usage
        _write_cache(path, json.dumps(payload, sort_keys=True, ensure_ascii=False))

    return result
