# hotdocs-criterion: sha256:24edc29484e99f6d2a36ff47b7a5681f52a957f6ec34c72623b6f24f6f494a28
import json
import os
import socket
import stat
import sys

import build_task


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write_fake_dmt(tmp_path, log_path, plan_src):
    template = tmp_path / "template.duckdb"
    script = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(str(log_path)) + "\n"
        + "PLAN = " + repr(str(plan_src)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'plan' and os.path.exists(PLAN):\n"
        + "    os.makedirs('target', exist_ok=True)\n"
        + "    with open(PLAN, encoding='utf-8') as f:\n"
        + "        text = f.read()\n"
        + "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        + "        f.write(text)\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    path = None\n"
        + "    try:\n"
        + "        with open('profiles.yml', encoding='utf-8') as f:\n"
        + "            for line in f:\n"
        + "                s = line.strip()\n"
        + "                if s.startswith('path:'):\n"
        + "                    path = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        + "                    break\n"
        + "    except OSError:\n"
        + "        path = None\n"
        + "    if path:\n"
        + "        shutil.copyfile(TEMPLATE, path)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    dmt = tmp_path / "fake_dmt"
    dmt.write_text(script, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return dmt


def _read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def test_ac_build_015_empties_only_when_plan_needs_room(tmp_path, monkeypatch, capsys):
    port = _free_port()
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"postgres\"\n"
        + "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        + "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    plan_src = tmp_path / "plan.json"
    dmt = _write_fake_dmt(tmp_path, log_path, plan_src)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.chdir(tmp_path)

    argv = ["build", "--workspace", str(w), "--force"]
    build_json = w / ".factpull" / "build.json"

    def step(kind, detail):
        return {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}

    def run():
        if log_path.exists():
            log_path.unlink()
        capsys.readouterr()
        code = build_task.main(list(argv))
        out = capsys.readouterr()
        return code, _read_log(log_path), out.out, out.err

    # First: no plan.json at all.
    assert not plan_src.exists()
    code, log, out, err = run()
    assert code == 1, (out, err)
    assert log == ["compile", "plan", "apply"], (log, out, err)
    assert "Emptied" not in out
    assert "factpull: load failed: " in err
    assert "the tables are empty" not in err

    no_room = [
        ("create_table", {}),
        ("drop_table", {}),
        ("drop_column", {}),
        ("alter_column_comment", {}),
        ("add_column", {"requires_empty_table": False}),
        ("alter_column_type", {"change": "widening"}),
        ("alter_column_nullable", {"nullable": True}),
    ]
    for kind, detail in no_room:
        plan_src.write_text(json.dumps({"steps": [step(kind, detail)]}), encoding="utf-8")
        code, log, out, err = run()
        assert code == 1, (kind, detail, out, err)
        assert log == ["compile", "plan", "apply"], (kind, detail, log, out, err)
        assert "Emptied" not in out, (kind, detail, out)
        assert "factpull: load failed: " in err, (kind, detail, err)
        assert "the tables are empty" not in err, (kind, detail, err)

    needs_room = [
        ("add_column", {"requires_empty_table": True}),
        ("alter_column_type", {"change": "incompatible"}),
        ("alter_column_type", {"change": "narrowing"}),
        ("alter_column_nullable", {"nullable": False}),
        ("add_constraint", {}),
        ("rebuild_table", {}),
    ]
    for kind, detail in needs_room:
        plan_src.write_text(json.dumps({"steps": [step(kind, detail)]}), encoding="utf-8")
        os.makedirs(str(w / ".factpull"), exist_ok=True)
        build_json.write_text(
            json.dumps(
                {"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64},
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        assert build_json.exists()
        code, log, out, err = run()
        assert code == 1, (kind, detail, out, err)
        assert log == ["compile", "plan"], (kind, detail, log, out, err)
        assert "factpull: load failed: " in err, (kind, detail, err)
        assert "the tables are empty" not in err, (kind, detail, err)
        assert not build_json.exists(), (kind, detail)