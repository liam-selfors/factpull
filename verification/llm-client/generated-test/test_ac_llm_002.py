# hotdocs-criterion: sha256:c882c846a2655f1c250b853caa4636ff2699a94a1569876f65a59ff0acbc9f03
import subprocess

import pytest

import llm_client


def _completed(argv, returncode, stdout, stderr=""):
    return subprocess.CompletedProcess(argv, returncode, stdout=stdout, stderr=stderr)


def _raise_timeout(argv, **kwargs):
    raise subprocess.TimeoutExpired(argv, kwargs.get("timeout", 300))


def _raise_not_found(argv, **kwargs):
    raise FileNotFoundError(2, "No such file or directory", argv[0])


def _rate_limit(argv, **kwargs):
    return _completed(argv, 1, '{"is_error": true, "result": "API Error: 429 too many"}')


def _auth(argv, **kwargs):
    return _completed(argv, 0, '{"is_error": true, "result": "Please run /login"}')


def _failed(argv, **kwargs):
    return _completed(argv, 2, "", "boom")


def _not_json(argv, **kwargs):
    return _completed(argv, 0, "not json")


def _no_structured(argv, **kwargs):
    return _completed(argv, 0, '{"is_error": false, "result": "sorry"}')


CASES = [
    ("timeout", _raise_timeout, None),
    ("not_found", _raise_not_found, "FACTPULL_CLAUDE"),
    ("rate_limit", _rate_limit, None),
    ("auth", _auth, "Please run /login"),
    ("failed", _failed, "boom"),
    ("bad_output", _not_json, None),
    ("bad_output", _no_structured, None),
]


@pytest.mark.parametrize(
    "expected_category,runner,message_fragment",
    CASES,
    ids=["timeout", "not_found", "rate_limit", "auth", "failed", "not_json", "no_structured_output"],
)
def test_call_failures_raise_llm_error_with_category(expected_category, runner, message_fragment):
    environ = {"FACTPULL_CLAUDE": "claude-stub-command", "PATH": "/usr/bin"}
    schema = {"type": "object", "properties": {"x": {"type": "string"}}}

    with pytest.raises(llm_client.LlmError) as excinfo:
        llm_client.call(
            "system text",
            "prompt text",
            schema,
            model="test-model",
            cache_dir=None,
            timeout=5,
            runner=runner,
            environ=environ,
        )

    err = excinfo.value
    assert err.category == expected_category
    if message_fragment is not None:
        assert message_fragment in str(err)