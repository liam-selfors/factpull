# hotdocs-criterion: sha256:c5f931a1e68e85f308ff0bc7f3cdd069aa8d9913e51e0b2627f177340a328eed
import ast
from pathlib import Path

import factpull_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_fpcli_001_routing_and_verbs(tmp_path):
    root_path = tmp_path / "toolroot"
    root_path.mkdir()
    root = str(root_path)
    log_path = tmp_path / "build_calls.log"

    build_src = (
        "def main(argv, repo_root=None):\n"
        "    with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "        fh.write(repr((list(argv), repo_root)) + '\\n')\n"
        "    return 7\n"
    )
    _write(root_path / "gen" / "build-task" / "build_task.py", build_src)

    scan_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(root_path / "gen" / "scan-task" / "scan_task.py", scan_src)

    build_result = factpull_cli.main(["build", "--workspace", "w"], tool_root=root)
    scan_result = factpull_cli.main(["scan"], tool_root=root)

    assert build_result == 7
    assert isinstance(build_result, int)
    assert scan_result == 0
    assert isinstance(scan_result, int)

    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = ast.literal_eval(lines[0])
    assert recorded_argv == ["build", "--workspace", "w"]
    assert recorded_root == root

    rows = factpull_cli.verbs()
    assert len(rows) == 9
    for row in rows:
        assert isinstance(row, tuple)
        assert len(row) == 3
    assert [row[0] for row in rows] == [
        "init", "scan", "build", "query", "discrepancies", "resolve",
        "report", "review", "history",
    ]
    by_verb = {row[0]: row[1] for row in rows}
    assert by_verb["discrepancies"] == "discrepancy-task"
    assert by_verb["resolve"] == "discrepancy-task"
    assert [row[1] for row in rows[-3:]] == ["report-task", "report-task", "report-task"]