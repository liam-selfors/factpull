# hotdocs-criterion: sha256:fcb954152a3f4a81f99017ac02f3143341cdcc43f75a420fe0d3a855661cb561
import hashlib
import json
import os
import stat
import sys

import build_task


SUMMARY = "Nothing changed since the last build"
FOUR = ["compile", "plan", "apply", "test"]


def _write_fake_dmt(tmp_path, log_path, template_path):
    script_path = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as fh:",
        "    fh.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    if os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as fh:",
        "            for line in fh:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    target = s[len('path:'):].strip()",
        "                    if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):",
        "                        target = target[1:-1]",
        "                    break",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script_path.write_text("\n".join(lines), encoding="utf-8")
    os.chmod(
        script_path,
        os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
    )
    return script_path


def _log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_ac_build_013(tmp_path, monkeypatch, capsys):
    import duckdb

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id\n1\n")

    duckdb_path = tmp_path / "out.duckdb"
    toml_path = w / "factpull.toml"
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    toml_path.write_text(toml_text, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    ws = str(w)

    # First build runs fully.
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()

    # Second build is up to date.
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [SUMMARY]
    assert _log(log_path) == FOUR

    build_json = w / ".factpull" / "build.json"
    data = json.loads(build_json.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data["config_sha256"] == hashlib.sha256(toml_path.read_bytes()).hexdigest()

    # --force runs again.
    assert build_task.main(["build", "--force", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log(log_path) == FOUR * 2

    # Changed source runs again.
    csv_path.write_bytes(b"id\n1\n2\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log(log_path) == FOUR * 3

    # Changed config runs again.
    with open(toml_path, "a", encoding="utf-8") as fh:
        fh.write("# a comment\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log(log_path) == FOUR * 4

    # Changed ledger runs again.
    ledger_dir = w / ".factpull" / "ledger"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    (ledger_dir / "notes.txt").write_text("x", encoding="utf-8")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log(log_path) == FOUR * 5

    # And then it is up to date again.
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert SUMMARY in out
    assert _log(log_path) == FOUR * 5