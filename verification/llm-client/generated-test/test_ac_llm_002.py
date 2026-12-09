# hotdocs-criterion: sha256:ab36625c081b905768fe73011df9206504f650c2c7c42ef4f80322ed698c1b4f
import subprocess

import pytest

import llm_client


SCHEMA = {"type": "object", "properties": {"x": {"type": "string"}}}


def _result(returncode, stdout, stderr=""):
    return subprocess.CompletedProcess(
        args=["claude"], returncode=returncode, stdout=stdout, stderr=stderr
    )


def _raise_timeout(argv, **kwargs):
    raise subprocess.TimeoutExpired(cmd=argv, timeout=kwargs.get("timeout", 300))


def _raise_not_found(argv, **kwargs):
    raise FileNotFoundError(2, "No such file or directory", argv[0])


def _returning(returncode, stdout, stderr=""):
    def runner(argv, **kwargs):
        return _result(returncode, stdout, stderr)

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
    "category,runner,message_part",
    CASES,
    ids=[
        "timeout",
        "not_found",
        "rate_limit",
        "auth",
        "failed",
        "bad_output_not_json",
        "bad_output_no_structured",
    ],
)
def test_call_raises_llm_error_with_category(category, runner, message_part):
    environ = {"FACTPULL_CLAUDE": "claude-stub-command", "PATH": "/usr/bin"}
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
    assert err.category == category
    if message_part is not None:
        assert message_part in str(err)