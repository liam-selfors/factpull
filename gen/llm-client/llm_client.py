"""LLM Client: the one place Factpull calls a model, via the `claude` command."""

import hashlib
import json
import os
import subprocess
import tempfile

COMMAND_ENV = "FACTPULL_CLAUDE"


class LlmError(Exception):
    def __init__(self, category: str, message: str):
        super().__init__(message)
        self.category = category


def cache_key(model: str, system: str, prompt: str, schema: dict) -> str:
    text = json.dumps(
        {"model": model, "system": system, "prompt": prompt, "schema": schema},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _result_object(stdout):
    try:
        value = json.loads(stdout)
    except (ValueError, TypeError):
        return None
    if isinstance(value, dict):
        return value
    if isinstance(value, list):
        found = None
        for item in value:
            if isinstance(item, dict) and item.get("type") == "result":
                found = item
        return found
    return None


def _contains(texts, words):
    return any(word in text for text in texts for word in words)


def call(system: str, prompt: str, schema: dict, *, model: str, cache_dir: str | None = None,
         timeout: float = 300, runner=subprocess.run, environ: dict | None = None) -> dict:
    path = None
    if cache_dir is not None:
        key = cache_key(model, system, prompt, schema)
        path = os.path.join(cache_dir, key[:2], key + ".json")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)["response"]

    if environ is None:
        environ = os.environ
    command = environ.get(COMMAND_ENV, "claude")
    env = dict(environ)
    env.pop("ANTHROPIC_API_KEY", None)
    argv = [
        command, "-p", "--model", model, "--tools", "", "--safe-mode",
        "--settings", '{"verbose":false}',
        "--output-format", "json",
        "--json-schema", json.dumps(schema, sort_keys=True, separators=(",", ":")),
        "--system-prompt", system,
    ]

    try:
        proc = runner(argv, input=prompt, capture_output=True, text=True,
                      timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise LlmError("timeout", f"{command} timed out after {timeout} seconds")
    except FileNotFoundError:
        raise LlmError(
            "not_found",
            f"command {command!r} not found; install claude or set {COMMAND_ENV}",
        )

    returncode = proc.returncode
    stdout = proc.stdout
    stderr = proc.stderr or ""
    obj = _result_object(stdout)

    if returncode != 0 or (obj is not None and obj.get("is_error") is True):
        result_text = obj.get("result") if obj is not None else None
        result_text = str(result_text) if result_text else ""
        texts = [result_text.lower(), stderr.lower()]
        if _contains(texts, ("rate limit", "429")):
            category = "rate_limit"
        elif _contains(texts, ("login", "auth", "401", "403")):
            category = "auth"
        else:
            category = "failed"
        detail = (result_text or stderr)[:500]
        raise LlmError(category, f"{command} failed: {detail}")

    if obj is None:
        raise LlmError("bad_output", f"{command} printed no result object")
    result = obj.get("structured_output")
    if not isinstance(result, dict):
        raise LlmError("bad_output", f"{command} result has no structured_output object")

    if path is not None:
        directory = os.path.dirname(path)
        os.makedirs(directory, exist_ok=True)
        text = json.dumps({"model": model, "response": result}, sort_keys=True, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)

    return result
