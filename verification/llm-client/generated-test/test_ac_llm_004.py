# hotdocs-criterion: sha256:e91262f6b373f448af839e97a04bfd076293829911514a20b5718eb4cfd3cf46
import subprocess

import pytest

import llm_client


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_stub(stdout, returncode=0, stderr=""):
    calls = []

    def stub(argv, input=None, capture_output=None, text=None, timeout=None, env=None):
        calls.append({"argv": argv, "input": input, "env": env})
        return subprocess.CompletedProcess(args=argv, returncode=returncode, stdout=stdout, stderr=stderr)

    stub.calls = calls
    return stub


def test_array_output_returns_structured_output_of_result_element():
    llm_client.reset_usage()
    stdout = (
        '[{"type": "system"}, {"type": "assistant"}, '
        '{"type": "result", "is_error": false, "structured_output": {"color": "Red"}}, '
        '{"type": "rate_limit_event"}]'
    )
    stub = make_stub(stdout, returncode=0, stderr="")
    result = llm_client.call("s", "p", {"type": "object"}, model="m", runner=stub, environ={})
    assert result == {"color": "Red"}
    assert len(stub.calls) == 1


def test_array_output_without_result_element_is_bad_output():
    llm_client.reset_usage()
    stub = make_stub('[{"type": "system"}]', returncode=0, stderr="")
    with pytest.raises(llm_client.LlmError) as excinfo:
        llm_client.call("s", "p", {"type": "object"}, model="m", runner=stub, environ={})
    assert field(excinfo.value, "category") == "bad_output"