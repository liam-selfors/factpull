# hotdocs-criterion: sha256:c6a6097dcb0b1ce695a4d55b39b2db3a19979d27f2e45d1f848855d6ca4bce5e
import json
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    body = (
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "\n"
        "def _profile_path():\n"
        "    p = os.path.join(os.getcwd(), 'profiles.yml')\n"
        "    if not os.path.exists(p):\n"
        "        return None\n"
        "    with open(p, encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                return v\n"
        "    return None\n"
        "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = _profile_path()\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0errored'.replace('0errored', '0 errored'))\n"
        "sys.exit(0)\n"
    )
    script = (
        "#!" + sys.executable + "\n"
        + "LOG = " + repr(str(log_path)) + "\n"
        + "TEMPLATE = " + repr(str(template_path)) + "\n"
        + body
    )
    dmt = tmp_path / "fake_dmt"
    dmt.write_text(script, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return dmt


def _compile_count(log_path):
    if not log_path.exists():
        return 0
    return [line.strip() for line in log_path.read_text(encoding="utf-8").splitlines()].count("compile")


def test_ac_build_025_missing_state_build_json_or_database_forces_full_build(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    db_path = w / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(w)])
    first = capsys.readouterr()
    assert rc == 0, first.out + first.err
    assert db_path.exists()

    state = w / ".factpull" / "state.json"
    build_json = w / ".factpull" / "build.json"

    deletions = [state, build_json, db_path]
    for target in deletions:
        assert target.exists(), str(target)
        before = _compile_count(log_path)
        os.remove(str(target))
        rc = build_task.main(["build", "--workspace", str(w)])
        out = capsys.readouterr()
        assert rc == 0, (str(target), out.out, out.err)
        assert "Nothing changed since the last build" not in out.out, str(target)
        assert _compile_count(log_path) == before + 1, str(target)