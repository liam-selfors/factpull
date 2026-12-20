# hotdocs-criterion: sha256:1eb308f96198de086a6df7bbaf160a1d9601ce0943d708097b5b4f76a0c37721
import json
import os

import factpull_cli


def _write_fake_components(root, log_path):
    build_dir = os.path.join(root, "gen", "build-task")
    scan_dir = os.path.join(root, "gen", "scan-task")
    os.makedirs(build_dir)
    os.makedirs(scan_dir)

    build_source = (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(log_path) + "\n"
        "\n"
        "\n"
        "def main(argv, *, repo_root=None):\n"
        "    entry = {\n"
        "        'argv': list(argv),\n"
        "        'argv_is_list': isinstance(argv, list),\n"
        "        'repo_root': str(repo_root),\n"
        "    }\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as handle:\n"
        "        handle.write(json.dumps(entry) + '\\n')\n"
        "    return 7\n"
    )
    with open(os.path.join(build_dir, "build_task.py"), "w", encoding="utf-8") as handle:
        handle.write(build_source)

    scan_source = (
        "def main(argv, *, repo_root=None):\n"
        "    return None\n"
    )
    with open(os.path.join(scan_dir, "scan_task.py"), "w", encoding="utf-8") as handle:
        handle.write(scan_source)


def _read_log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def test_main_routes_verbs_and_verbs_returns_table(tmp_path):
    root_path = tmp_path / "tool_root"
    root_path.mkdir()
    root = str(root_path)
    log_path = str(tmp_path / "build_calls.log")
    _write_fake_components(root, log_path)

    build_result = factpull_cli.main(["build", "--workspace", "w"], tool_root=root)
    scan_result = factpull_cli.main(["scan"], tool_root=root)

    # The component's result comes back as an int, None as 0.
    assert build_result == 7
    assert isinstance(build_result, int)
    assert scan_result == 0
    assert isinstance(scan_result, int)

    # The recorded call was (["build", "--workspace", "w"], root).
    calls = _read_log(log_path)
    assert len(calls) == 1
    assert calls[0]["argv"] == ["build", "--workspace", "w"]
    assert calls[0]["argv_is_list"] is True
    assert calls[0]["repo_root"] == root

    # verbs() returns the table's six rows in order.
    rows = factpull_cli.verbs()
    assert len(rows) == 6
    for row in rows:
        assert len(row) == 3
    assert [row[0] for row in rows] == [
        "init",
        "scan",
        "build",
        "query",
        "discrepancies",
        "resolve",
    ]
    assert rows[-2][1] == "discrepancy-task"
    assert rows[-1][1] == "discrepancy-task"