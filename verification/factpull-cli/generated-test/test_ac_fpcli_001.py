# hotdocs-criterion: sha256:e7933ad39ef87a375e0c9cc1ffa7b87b024eb0cd852e5a4841459a1c325fde65
import json
from pathlib import Path

import factpull_cli


def write_file(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_fpcli_001_routes_verbs_and_lists_table(tmp_path):
    root_path = tmp_path / "toolroot"
    root_path.mkdir()
    root = str(root_path)
    log_path = tmp_path / "calls.log"

    build_src = (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "def main(argv, *, repo_root=None):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps({'argv': list(argv), 'repo_root': str(repo_root)}) + '\\n')\n"
        "    return 7\n"
    )
    scan_src = (
        "def main(argv, *, repo_root=None):\n"
        "    return None\n"
    )
    write_file(root_path / "gen" / "build-task" / "build_task.py", build_src)
    write_file(root_path / "gen" / "scan-task" / "scan_task.py", scan_src)

    build_result = factpull_cli.main(["build", "--workspace", "w"], tool_root=root)
    scan_result = factpull_cli.main(["scan"], tool_root=root)

    assert build_result == 7
    assert isinstance(build_result, int)
    assert scan_result == 0
    assert isinstance(scan_result, int)

    assert log_path.is_file()
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["argv"] == ["build", "--workspace", "w"]
    assert Path(record["repo_root"]).resolve() == Path(root).resolve()

    rows = factpull_cli.verbs()
    assert len(rows) == 11
    for row in rows:
        assert isinstance(row, tuple)
        assert len(row) == 3

    names = [row[0] for row in rows]
    assert names == [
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