# hotdocs-criterion: sha256:6ff259101d2a44468c9bfad56fe9c60d9f6628f78396cd78181ba2bcf8b343ca
import subprocess

import pytest

import llm_client


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_stub(returncode, stdout, stderr):
    calls = []

    def stub(argv, *args, **kwargs):
        calls.append((argv, args, kwargs))
        return subprocess.CompletedProcess(
            args=argv, returncode=returncode, stdout=stdout, stderr=stderr
        )

    stub.calls = calls
    return stub


def test_verbose_array_output_returns_structured_output():
    stdout = (
        '[{"type": "system"}, {"type": "assistant"}, '
        '{"type": "result", "is_error": false, "structured_output": {"color": "Red"}}, '
        '{"type": "rate_limit_event"}]'
    )
    stub = make_stub(0, stdout, "")
    result = llm_client.call(
        "s", "p", {"type": "object"}, model="m", runner=stub, environ={}
    )
    assert result == {"color": "Red"}
    assert len(stub.calls) == 1


def test_array_without_result_object_raises_bad_output():
    stub = make_stub(0, '[{"type": "system"}]', "")
    with pytest.raises(llm_client.LlmError) as excinfo:
        llm_client.call(
            "s", "p", {"type": "object"}, model="m", runner=stub, environ={}
        )
    assert field(excinfo.value, "category") == "bad_output"