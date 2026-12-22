# hotdocs-criterion: sha256:4b1ac4038e18c73df39018dc074b80626afde7de322013fd1edae7ff98080fa6
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


FOUR = ["compile", "plan", "apply", "test"]
UP_TO_DATE = "Nothing changed since the last build"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_fake_dmt(tmp_path, log_path, template_path):
    script_path = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else " + repr(""),
        "with open(LOG, " + repr("a") + ", encoding=" + repr("utf-8") + ") as f:",
        "    f.write(cmd + " + repr("\n") + ")",
        "if cmd == " + repr("apply") + " and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open(" + repr("profiles.yml") + ", encoding=" + repr("utf-8") + ") as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith(" + repr("path:") + "):",
        "                target = s[len(" + repr("path:") + "):].strip()",
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in "
        + repr("'\"")
        + ":",
        "                    target = target[1:-1]",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == " + repr("test") + ":",
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")",
        "sys.exit(0)",
    ]
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_bytes(b"id\n1\n")
    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"duckdb\"\n"
        + "duckdb_path = "
        + json.dumps(str(duckdb_path))
        + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    con.execute("CREATE TABLE main.t (id INTEGER)")
    con.close()

    log_path = tmp_path / "dmt.log"
    dmt = write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    ws = str(w)

    # First and second builds
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert out == UP_TO_DATE + "\n"
    assert read_log(log_path) == FOUR

    build_json = json.loads((w / ".factpull" / "build.json").read_text(encoding="utf-8"))
    assert isinstance(build_json, dict)
    expected_sha = hashlib.sha256((w / "factpull.toml").read_bytes()).hexdigest()
    assert build_json["config_sha256"] == expected_sha

    # Forced build
    assert build_task.main(["build", "--force", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 2

    # Source changed
    (w / "sources" / "t.csv").write_bytes(b"id\n1\n2\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 3

    # Config changed
    with open(w / "factpull.toml", "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 4

    # Ledger changed
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "notes.txt").write_text("x", encoding="utf-8")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 5

    # And then up to date again
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert UP_TO_DATE in out
    assert read_log(log_path) == FOUR * 5