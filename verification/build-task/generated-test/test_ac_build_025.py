# hotdocs-criterion: sha256:7eb3bcbe1ac170323d864e6d529415623e23f0f519a1f0d4c8e0cf746e401950
import os
import sys
from pathlib import Path

import build_task


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


def _compile_count(log_path):
    if not log_path.exists():
        return 0
    return [line.strip() for line in log_path.read_text(encoding="utf-8").splitlines()].count("compile")


def test_ac_build_025(tmp_path, monkeypatch, capsys):
    import duckdb

    repo_root = _repo_root()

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
        "duckdb_path = " + repr(str(db_path)).replace("'", "\"") + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    con.execute("CREATE TABLE main.t (id INTEGER)")
    con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    capsys.readouterr()
    assert rc == 0
    assert db_path.exists()

    targets = [
        w / ".factpull" / "state.json",
        w / ".factpull" / "build.json",
        db_path,
    ]
    for target in targets:
        assert target.exists(), str(target)
        before = _compile_count(log_path)
        os.remove(str(target))
        rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
        out = capsys.readouterr().out
        assert rc == 0, str(target)
        assert "Nothing changed since the last build" not in out, str(target)
        assert _compile_count(log_path) == before + 1, str(target)