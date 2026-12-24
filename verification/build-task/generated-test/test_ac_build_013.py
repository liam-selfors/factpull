# hotdocs-criterion: sha256:eb18e5326b15b6264c9cf43da818fe47167b17209e90f8f30deacf788686aa71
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


def write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    if os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    target = s[len('path:'):].strip()",
        "                    if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):",
        "                        target = target[1:-1]",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    csv_path.write_bytes(b"id\n1\n")

    duckdb_path = tmp_path / "out.duckdb"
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
    toml_path = w / "factpull.toml"
    toml_path.write_text(toml_text, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    ws = str(w)

    # First and second build.
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert out == "Nothing changed since the last build\n"
    assert read_log(log_path) == FOUR

    build_json_path = w / ".factpull" / "build.json"
    data = json.loads(build_json_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data["config_sha256"] == sha256_file(toml_path)

    # --force rebuilds.
    assert build_task.main(["build", "--force", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 2

    # A changed source rebuilds.
    csv_path.write_bytes(b"id\n1\n2\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 3

    # A changed factpull.toml rebuilds.
    with open(toml_path, "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 4

    # A changed ledger rebuilds.
    ledger_dir = w / ".factpull" / "ledger"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    (ledger_dir / "notes.txt").write_bytes(b"x")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 5

    # And then it is up to date again.
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert out == "Nothing changed since the last build\n"
    assert read_log(log_path) == FOUR * 5