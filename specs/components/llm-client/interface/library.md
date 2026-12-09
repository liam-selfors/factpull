# Library

One module file, `llm_client.py`.

```
call(system: str, prompt: str, schema: dict, *, model: str, cache_dir: str | None = None,
     timeout: float = 300, runner=subprocess.run, environ: dict | None = None) -> dict
cache_key(model: str, system: str, prompt: str, schema: dict) -> str
COMMAND_ENV = "FACTPULL_CLAUDE"
class LlmError(Exception)       # attribute category: str
```

## The call

`call` runs the command named by `environ[COMMAND_ENV]` (default
`claude`; `environ` defaults to `os.environ`) as

```
[command, "-p", "--model", model, "--tools", "", "--safe-mode",
 "--settings", '{"verbose":false}',
 "--output-format", "json", "--json-schema", <schema>, "--system-prompt", system]
```

where `<schema>` is `json.dumps(schema, sort_keys=True, separators=(",", ":"))`.
It is started as `runner(argv, input=prompt, capture_output=True,
text=True, timeout=timeout, env=env)`, where `env` is a copy of `environ`
without `ANTHROPIC_API_KEY`, so the person's login is used. The result's
`returncode`, `stdout` and `stderr` are read.

`stdout` is parsed as JSON. The result object is that value when it is
an object; when it is an array (the form `claude` prints when the
person's settings turn verbose output on), it is the last element that is
an object whose `type` is `result`. The call succeeds when the return
code is 0, the result object's `is_error` is not `true`, and it has a
`structured_output` that is a JSON object; `call` returns that object.

## Errors

Every failure raises `LlmError` whose `category` is one of:

- `timeout`: `runner` raised `subprocess.TimeoutExpired`.
- `not_found`: `runner` raised `FileNotFoundError` (the command is not
  installed); the message names the command and `COMMAND_ENV`.
- `auth`, `rate_limit`, `failed`: a non-zero return code (whatever
  `stdout` holds) or `is_error` `true`. When there is no result object,
  only `stderr` is checked and used. The category is `rate_limit` when the object's `result` or
  `stderr`, lowercased, contains `rate limit` or `429`; else `auth` when
  it contains `login`, `auth`, `401` or `403`; else `failed`. The message
  includes the `result` text, or else `stderr`, cut to 500 characters.
- `bad_output`: only with return code 0, when `stdout` gives no result
  object, or the result object has no `structured_output` object.

## Cache

`cache_key` is the lowercase hex SHA-256 of
`json.dumps({"model": model, "system": system, "prompt": prompt, "schema": schema}, sort_keys=True, ensure_ascii=False)`
encoded as UTF-8. When `cache_dir` is given, `call` first looks for
`<cache_dir>/<key[:2]>/<key>.json`; if it exists, `call` returns its
`"response"` value without running anything. After a successful call it
writes that file (creating directories) with the text
`json.dumps({"model": model, "response": result}, sort_keys=True, ensure_ascii=False)`.
A failed call writes nothing.
