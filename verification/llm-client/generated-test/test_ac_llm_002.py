# hotdocs-criterion: sha256:b2992909dfa43785907047c8dd430130a4d3e572cb779997c90b31c0296828e2
import subprocess

import pytest

import llm_client


SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _raise_timeout(argv, **kwargs):
    raise subprocess.TimeoutExpired(argv, kwargs.get("timeout", 300))


def _raise_not_found(argv, **kwargs):
    raise FileNotFoundError(2, "No such file or directory", argv[0])


def _returning(returncode, stdout, stderr=""):
    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, returncode, stdout=stdout, stderr=stderr)

    return runner


CASES = [
    ("timeout", _raise_timeout, None),
    ("not_found", _raise_not_found, "FACTPULL_CLAUDE"),
    (
        "rate_limit",
        _returning(1, '{"is_error": true, "result": "API Error: 429 too many"}'),
        None,
    ),
    (
        "auth",
        _returning(0, '{"is_error": true, "result": "Please run /login"}'),
        "Please run /login",
    ),
    ("failed", _returning(2, "", "boom"), "boom"),
    ("bad_output", _returning(0, "not json"), None),
    ("bad_output", _returning(0, '{"is_error": false, "result": "sorry"}'), None),
]


@pytest.mark.parametrize(
    "expected_category,runner,message_part",
    CASES,
    ids=[
        "timeout",
        "not_found",
        "rate_limit",
        "auth",
        "failed",
        "bad_output_not_json",
        "bad_output_no_structured_output",
    ],
)
def test_call_failure_categories(expected_category, runner, message_part):
    environ = {"FACTPULL_CLAUDE": "claude-stub-command", "PATH": "/usr/bin"}
    llm_client.reset_usage()
    with pytest.raises(llm_client.LlmError) as excinfo:
        llm_client.call(
            "system text",
            "prompt text",
            SCHEMA,
            model="test-model",
            cache_dir=None,
            timeout=5,
            runner=runner,
            environ=environ,
        )
    err = excinfo.value
    assert isinstance(err, llm_client.LlmError)
    assert field(err, "category") == expected_category
    if message_part is not None:
        assert message_part in str(err)