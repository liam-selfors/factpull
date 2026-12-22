# hotdocs-criterion: sha256:831f0755ef8344902b25942051c6eebb1ff7f24158de22c80e6f626e467cf328
"""AC-FPCLI-001: main routes verbs to their components; verbs() returns the table in order."""

import json
from pathlib import Path

import factpull_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_fpcli_001_routing_and_verbs(tmp_path):
    root = tmp_path / "toolroot"
    root.mkdir()
    log_path = tmp_path / "build_calls.log"

    build_src = (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps([list(argv), str(repo_root)]) + '\\n')\n"
        "    return 7\n"
    )
    _write(root / "gen" / "build-task" / "build_task.py", build_src)

    scan_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(root / "gen" / "scan-task" / "scan_task.py", scan_src)

    root_str = str(root)

    build_result = factpull_cli.main(["build", "--workspace", "w"], tool_root=root_str)
    scan_result = factpull_cli.main(["scan"], tool_root=root_str)

    assert build_result == 7
    assert isinstance(build_result, int)
    assert scan_result == 0
    assert isinstance(scan_result, int)

    assert log_path.is_file(), "fake build_task.main was not called"
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = json.loads(lines[0])
    assert recorded_argv == ["build", "--workspace", "w"]
    assert Path(recorded_root) == Path(root_str)

    rows = factpull_cli.verbs()
    rows = list(rows)
    assert len(rows) == 11
    for row in rows:
        assert len(tuple(row)) == 3

    verbs = [tuple(r)[0] for r in rows]
    assert verbs == [
        "init",
        "scan",
        "build",
        "query",
        "discrepancies",
        "resolve",
        "report",
        "review",
        "history",
        "eval",
        "export",
    ]

    components = {tuple(r)[0]: tuple(r)[1] for r in rows}
    assert components["discrepancies"] == "discrepancy-task"
    assert components["resolve"] == "discrepancy-task"
    assert components["report"] == "report-task"
    assert components["review"] == "report-task"
    assert components["history"] == "report-task"
    assert components["eval"] == "eval-task"
    assert components["export"] == "export-task"