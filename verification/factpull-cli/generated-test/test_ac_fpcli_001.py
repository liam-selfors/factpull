# hotdocs-criterion: sha256:8b3a929026d0aff55394f588484f61ea8086b2ccc4c956ce1a150a1d44ef200a
import json
from pathlib import Path

import factpull_cli


def write_fake(root, slug, body):
    module_name = slug.replace("-", "_")
    directory = Path(root) / "gen" / slug
    directory.mkdir(parents=True, exist_ok=True)
    (directory / (module_name + ".py")).write_text(body, encoding="utf-8")


def test_main_routes_verbs_and_verbs_table(tmp_path):
    root = str(tmp_path / "toolroot")
    Path(root).mkdir()
    log_path = str(tmp_path / "build_calls.log")

    build_src = (
        "import json\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:\n"
        "        f.write(json.dumps([list(argv), str(repo_root)]) + '\\n')\n"
        "    return 7\n"
    )
    scan_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    write_fake(root, "build-task", build_src)
    write_fake(root, "scan-task", scan_src)

    build_result = factpull_cli.main(["build", "--workspace", "w"], tool_root=root)
    scan_result = factpull_cli.main(["scan"], tool_root=root)

    assert build_result == 7
    assert isinstance(build_result, int)
    assert scan_result == 0
    assert isinstance(scan_result, int)

    lines = [
        line
        for line in Path(log_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(lines) == 1
    recorded_argv, recorded_root = json.loads(lines[0])
    assert recorded_argv == ["build", "--workspace", "w"]
    assert recorded_root == root

    rows = factpull_cli.verbs()
    assert len(rows) == 12
    for row in rows:
        assert isinstance(row, tuple)
        assert len(row) == 3
    assert [row[0] for row in rows] == [
        "init", "scan", "build", "query", "discrepancies", "resolve",
        "correct", "report", "review", "history", "eval", "export",
    ]
    components = {row[0]: row[1] for row in rows}
    for verb in ("discrepancies", "resolve", "correct"):
        assert components[verb] == "discrepancy-task"
    for verb in ("report", "review", "history"):
        assert components[verb] == "report-task"
    assert components["eval"] == "eval-task"
    assert components["export"] == "export-task"