# hotdocs-criterion: sha256:f01a4b59ccf5c0dbaf3b6d2b75568e932e92be2d95e0165a9199877957371056
import subprocess
import types

import pytest

import llm_client


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _result(returncode, stdout, stderr=""):
    return types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


def _raise_timeout(argv, **kwargs):
    raise subprocess.TimeoutExpired(argv, kwargs.get("timeout", 300))


def _raise_not_found(argv, **kwargs):
    raise FileNotFoundError(2, "No such file or directory", argv[0])


def _rate_limit(argv, **kwargs):
    return _result(1, '{"is_error": true, "result": "API Error: 429 too many"}')


def _auth(argv, **kwargs):
    return _result(0, '{"is_error": true, "result": "Please run /login"}')


def _failed(argv, **kwargs):
    return _result(2, "", "boom")


def _not_json(argv, **kwargs):
    return _result(0, "not json")


def _no_structured(argv, **kwargs):
    return _result(0, '{"is_error": false, "result": "sorry"}')


CASES = [
    ("timeout", _raise_timeout, "timeout", None),
    ("not_found", _raise_not_found, "not_found", "FACTPULL_CLAUDE"),
    ("rate_limit", _rate_limit, "rate_limit", None),
    ("auth", _auth, "auth", "Please run /login"),
    ("failed", _failed, "failed", "boom"),
    ("bad_output_not_json", _not_json, "bad_output", None),
    ("bad_output_no_structured", _no_structured, "bad_output", None),
]


@pytest.mark.parametrize(
    "runner,category,fragment",
    [(c[1], c[2], c[3]) for c in CASES],
    ids=[c[0] for c in CASES],
)
def test_call_failure_categories(runner, category, fragment):
    llm_client.reset_usage()
    environ = {llm_client.COMMAND_ENV: "claude", "PATH": "/usr/bin:/bin"}
    with pytest.raises(llm_client.LlmError) as excinfo:
        llm_client.call(
            "system text",
            "prompt text",
            {"type": "object", "properties": {"a": {"type": "string"}}},
            model="test-model",
            cache_dir=None,
            timeout=5,
            runner=runner,
            environ=environ,
        )
    err = excinfo.value
    assert field(err, "category") == category
    if fragment is not None:
        assert fragment in str(err)


def test_all_categories_in_order():
    environ = {llm_client.COMMAND_ENV: "claude"}
    runners = [c[1] for c in CASES]
    seen = []
    for runner in runners:
        try:
            llm_client.call(
                "s",
                "p",
                {"type": "object"},
                model="m",
                runner=runner,
                environ=environ,
            )
        except llm_client.LlmError as exc:
            seen.append(field(exc, "category"))
        else:
            seen.append(None)
    assert seen == [
        "timeout",
        "not_found",
        "rate_limit",
        "auth",
        "failed",
        "bad_output",
        "bad_output",
    ]