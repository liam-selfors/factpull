# hotdocs-criterion: sha256:9f2ac9ed6f54ed3c01f25094f236b4b433d38414788b659ec6d4c4e16239e832
import subprocess

import llm_client


STDOUT = '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}'


class RecordingRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), dict(kwargs)))
        return subprocess.CompletedProcess(
            args=list(argv), returncode=0, stdout=STDOUT, stderr=""
        )


def test_call_runs_exact_command_and_returns_structured_output():
    llm_client.reset_usage()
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
    argv, kwargs = stub.calls[0]
    assert argv == [
        "/opt/claude",
        "-p",
        "--model",
        "claude-sonnet-5-5",
        "--tools",
        "",
        "--safe-mode",
        "--settings",
        '{"verbose":false}',
        "--output-format",
        "json",
        "--json-schema",
        '{"required":["facts"],"type":"object"}',
        "--system-prompt",
        "Be exact.",
    ]
    assert kwargs.get("input") == "Text here"
    assert kwargs.get("capture_output") is True
    assert kwargs.get("text") is True
    assert kwargs.get("timeout") == 30
    assert kwargs.get("env") == {"PATH": "/bin", "FACTPULL_CLAUDE": "/opt/claude"}

    assert "ANTHROPIC_API_KEY" in environ
    assert environ["ANTHROPIC_API_KEY"] == "k"


def test_call_defaults_command_to_claude_with_empty_environ():
    llm_client.reset_usage()
    stub = RecordingRunner()
    environ = {}

    llm_client.call(
        "Be exact.",
        "Text here",
        {"type": "object", "required": ["facts"]},
        model="claude-sonnet-5-5",
        runner=stub,
        environ=environ,
        timeout=30,
    )

    assert len(stub.calls) == 1
    argv, _kwargs = stub.calls[0]
    assert len(argv) > 0
    assert argv[0] == "claude"