# hotdocs-criterion: sha256:03fbb37a8f78dabdbe7a3896be3dc03d0156ef88d3cec5da33063d17666c47d2
import subprocess

import llm_client


STDOUT = '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}'


class RecordingRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, *args, **kwargs):
        kwargs = dict(kwargs)
        if args:
            argv = args[0]
        else:
            argv = kwargs.pop("args")
        self.calls.append({"argv": list(argv), "kwargs": kwargs})
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout=STDOUT, stderr="")


def test_call_runs_exact_command_and_returns_structured_output():
    stub = RecordingRunner()
    environ = {"PATH": "/bin", "ANTHROPIC_API_KEY": "k", "FACTPULL_CLAUDE": "/opt/claude"}

    result = llm_client.call(
        "Be exact.",
        "Text here",
        {"type": "object", "required": ["facts"]},
        model="claude-sonnet-5-5",
        runner=stub,
        environ=environ,
        timeout=30,
    )

    assert result == {"facts": []}

    assert len(stub.calls) == 1
    call = stub.calls[0]
    assert call["argv"] == [
        "/opt/claude", "-p", "--model", "claude-sonnet-5-5", "--tools", "", "--safe-mode",
        "--output-format", "json", "--json-schema", '{"required":["facts"],"type":"object"}',
        "--system-prompt", "Be exact.",
    ]
    kwargs = call["kwargs"]
    assert kwargs["input"] == "Text here"
    assert kwargs["capture_output"] is True
    assert kwargs["text"] is True
    assert kwargs["timeout"] == 30
    assert dict(kwargs["env"]) == {"PATH": "/bin", "FACTPULL_CLAUDE": "/opt/claude"}

    assert "ANTHROPIC_API_KEY" in environ
    assert environ["ANTHROPIC_API_KEY"] == "k"


def test_call_defaults_command_to_claude_with_empty_environ():
    stub = RecordingRunner()
    environ = {}

    result = llm_client.call(
        "Be exact.",
        "Text here",
        {"type": "object", "required": ["facts"]},
        model="claude-sonnet-5-5",
        runner=stub,
        environ=environ,
        timeout=30,
    )

    assert result == {"facts": []}
    assert len(stub.calls) == 1
    assert stub.calls[0]["argv"][0] == "claude"