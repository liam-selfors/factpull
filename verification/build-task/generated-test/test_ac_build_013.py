# hotdocs-criterion: sha256:7e7696b7bd3333a3c802f6fb1355c5d9601dea1dca68a27ada3f09d8c97fc5ac
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


NOTHING = "Nothing changed since the last build"
FOUR = ["compile", "plan", "apply", "test"]


def write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = ""
    src += "#!" + sys.executable + "\n"
    src += "import os\n"
    src += "import shutil\n"
    src += "import sys\n"
    src += "LOG = " + repr(str(log_path)) + "\n"
    src += "TEMPLATE = " + repr(str(template_path)) + "\n"
    src += "arg = sys.argv[1] if len(sys.argv) > 1 else " + repr("") + "\n"
    src += "with open(LOG, " + repr("a") + ") as f:\n"
    src += "    f.write(arg + " + repr("\n") + ")\n"
    src += "if arg == " + repr("plan") + ":\n"
    src += "    os.makedirs(" + repr("target") + ", exist_ok=True)\n"
    src += "    with open(os.path.join(" + repr("target") + ", " + repr("plan.json") + "), " + repr("w") + ") as f:\n"
    src += "        f.write(" + repr('{"steps": []}') + ")\n"
    src += "if arg == " + repr("apply") + " and os.path.exists(TEMPLATE):\n"
    src += "    target_path = None\n"
    src += "    with open(" + repr("profiles.yml") + ", encoding=" + repr("utf-8") + ") as f:\n"
    src += "        for line in f:\n"
    src += "            s = line.strip()\n"
    src += "            if s.startswith(" + repr("path:") + "):\n"
    src += "                target_path = s[len(" + repr("path:") + "):].strip().strip(" + repr("'\"") + ")\n"
    src += "                break\n"
    src += "    if target_path:\n"
    src += "        shutil.copyfile(TEMPLATE, target_path)\n"
    src += "if arg == " + repr("test") + ":\n"
    src += "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
    src += "sys.exit(0)\n"
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_bytes(b"id\n1\n")
    duckdb_path = tmp_path / "out.duckdb"
    toml = ""
    toml += "[sources]\n"
    toml += "paths = [" + repr("sources") + "]\n"
    toml += "\n"
    toml += "[model]\n"
    toml += "provider = " + repr("none") + "\n"
    toml += "\n"
    toml += "[output]\n"
    toml += "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    con.execute("CREATE TABLE main.t (id INTEGER)")
    con.close()

    log_path = tmp_path / "dmt.log"
    script = write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))

    repo_root = str(tmp_path)
    ws = str(w)

    # First and second builds.
    assert build_task.main(["build", "--workspace", ws], repo_root=repo_root) == 0
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws], repo_root=repo_root) == 0
    out = capsys.readouterr().out
    assert out == NOTHING + "\n"
    assert read_log(log_path) == FOUR

    build_json = json.loads((w / ".factpull" / "build.json").read_text(encoding="utf-8"))
    assert isinstance(build_json, dict)
    expected_sha = hashlib.sha256((w / "factpull.toml").read_bytes()).hexdigest()
    assert build_json["config_sha256"] == expected_sha

    # Forced build.
    assert build_task.main(["build", "--force", "--workspace", ws], repo_root=repo_root) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 2

    # Changed source.
    (w / "sources" / "t.csv").write_bytes(b"id\n1\n2\n")
    assert build_task.main(["build", "--workspace", ws], repo_root=repo_root) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 3

    # Changed config.
    with open(w / "factpull.toml", "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    assert build_task.main(["build", "--workspace", ws], repo_root=repo_root) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 4

    # Changed ledger.
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "notes.txt").write_text("x", encoding="utf-8")
    assert build_task.main(["build", "--workspace", ws], repo_root=repo_root) == 0
    capsys.readouterr()
    assert read_log(log_path) == FOUR * 5

    assert build_task.main(["build", "--workspace", ws], repo_root=repo_root) == 0
    out = capsys.readouterr().out
    assert NOTHING in out.splitlines()
    assert read_log(log_path) == FOUR * 5