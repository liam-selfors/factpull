# hotdocs-criterion: sha256:4ddb60baa93e46eff08e193c9e09efb43942c19650a050ebb51fa290e5df79e9
import json
import os
from pathlib import Path

import factpull_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_fpcli_001_routes_verbs_and_lists_table(tmp_path):
    root = tmp_path / "tool"
    root.mkdir()
    root_str = str(root)
    log_path = tmp_path / "calls.log"

    build_src = (
        "import json\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps([list(argv), str(repo_root)]) + '\\n')\n"
        "    return 7\n"
    )
    _write(root / "gen" / "build-task" / "build_task.py", build_src)

    scan_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(root / "gen" / "scan-task" / "scan_task.py", scan_src)

    build_result = factpull_cli.main(["build", "--workspace", "w"], tool_root=root_str)
    scan_result = factpull_cli.main(["scan"], tool_root=root_str)

    assert build_result == 7
    assert isinstance(build_result, int)
    assert scan_result == 0
    assert isinstance(scan_result, int)

    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = json.loads(lines[0])
    assert recorded_argv == ["build", "--workspace", "w"]
    assert os.path.normpath(os.path.abspath(recorded_root)) == os.path.normpath(
        os.path.abspath(root_str)
    )

    rows = factpull_cli.verbs()
    assert len(rows) == 11
    for row in rows:
        assert isinstance(row, tuple)
        assert len(row) == 3

    assert [row[0] for row in rows] == [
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

    components = {row[0]: row[1] for row in rows}
    assert components["discrepancies"] == "discrepancy-task"
    assert components["resolve"] == "discrepancy-task"
    assert components["report"] == "report-task"
    assert components["review"] == "report-task"
    assert components["history"] == "report-task"
    assert components["eval"] == "eval-task"
    assert components["export"] == "export-task"