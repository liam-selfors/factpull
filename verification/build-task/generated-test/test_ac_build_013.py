# hotdocs-criterion: sha256:445531ecae62eef324dad6679f350e46bbb4faad3a5bf64dfd0ea14febc919ef
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


FOUR = ["compile", "plan", "apply", "test"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log, template):
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log)),
        "TEMPLATE = " + repr(str(template)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):",
        "                    v = v[1:-1]",
        "                target = v",
        "                break",
        "    if target:",
        "        if os.path.exists(target + '.wal'):",
        "            os.remove(target + '.wal')",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    os.chmod(str(script), os.stat(str(script)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _log_lines(log):
    if not log.exists():
        return []
    return [line for line in log.read_text(encoding="utf-8").splitlines() if line != ""]


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [" + repr("sources") + "]\n"
        "\n"
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    con.execute("CREATE TABLE main.t (id INTEGER)")
    con.close()

    log = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    ws = str(w)

    # First and second builds
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert out == "Nothing changed since the last build\n"
    assert _log_lines(log) == FOUR

    build_json = w / ".factpull" / "build.json"
    data = json.loads(build_json.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    expected_sha = hashlib.sha256((w / "factpull.toml").read_bytes()).hexdigest()
    assert data["config_sha256"] == expected_sha

    # --force
    assert build_task.main(["build", "--force", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log_lines(log) == FOUR * 2

    # Changed source
    (w / "sources" / "t.csv").write_text("id\n1\n2\n", encoding="utf-8")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log_lines(log) == FOUR * 3

    # Changed config
    with open(str(w / "factpull.toml"), "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log_lines(log) == FOUR * 4

    # Changed ledger
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "notes.txt").write_text("x", encoding="utf-8")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log_lines(log) == FOUR * 5

    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert "Nothing changed since the last build" in out
    assert _log_lines(log) == FOUR * 5