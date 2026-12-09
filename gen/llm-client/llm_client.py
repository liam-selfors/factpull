"""LLM Client: the one place Factpull calls a model, via the `claude` command."""

import hashlib
import json
import os
import subprocess
import tempfile

COMMAND_ENV = "FACTPULL_CLAUDE"


class LlmError(Exception):
    def __init__(self, category, message):
        super().__init__(message)
        self.category = category


def cache_key(model, system, prompt, schema):
    text = json.dumps(
        {"model": model, "system": system, "prompt": prompt, "schema": schema},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _cache_path(cache_dir, key):
    return os.path.join(cache_dir, key[:2], key + ".json")


def _write_cache(path, model, result):
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    text = json.dumps({"model": model, "response": result}, sort_keys=True, ensure_ascii=False)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _classify(text):
    low = text.lower()
    if "rate limit" in low or "429" in low:
        return "rate_limit"
    if "login" in low or "auth" in low or "401" in low or "403" in low:
        return "auth"
    return "failed"


def call(system, prompt, schema, *, model, cache_dir=None, timeout=300,
         runner=subprocess.run, environ=None):
    path = None
    if cache_dir is not None:
        path = _cache_path(cache_dir, cache_key(model, system, prompt, schema))
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)["response"]

    if environ is None:
        environ = os.environ
    command = environ.get(COMMAND_ENV, "claude")
    env = dict(environ)
    env.pop("ANTHROPIC_API_KEY", None)
    argv = [
        command, "-p", "--model", model, "--tools", "", "--safe-mode",
        "--output-format", "json",
        "--json-schema", json.dumps(schema, sort_keys=True, separators=(",", ":")),
        "--system-prompt", system,
    ]
    try:
        proc = runner(argv, input=prompt, capture_output=True, text=True,
                      timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        raise LlmError("timeout", "command %r timed out: %s" % (command, exc))
    except FileNotFoundError:
        raise LlmError(
            "not_found",
            "command %r not found; install it or set %s" % (command, COMMAND_ENV),
        )

    returncode = proc.returncode
    stdout = proc.stdout
    stderr = proc.stderr or ""

    try:
        obj = json.loads(stdout)
    except (ValueError, TypeError):
        obj = None
    if not isinstance(obj, dict):
        obj = None

    if returncode != 0 or (obj is not None and obj.get("is_error") is True):
        result_text = obj.get("result") if obj is not None else None
        if not isinstance(result_text, str):
            result_text = ""
        category = _classify(result_text + "\n" + stderr)
        message = (result_text or stderr)[:500]
        raise LlmError(category, message)

    if obj is None:
        raise LlmError("bad_output", "stdout is not a JSON object")
    result = obj.get("structured_output")
    if not isinstance(result, dict):
        raise LlmError("bad_output", "output has no structured_output object")

    if path is not None:
        _write_cache(path, model, result)
    return result
