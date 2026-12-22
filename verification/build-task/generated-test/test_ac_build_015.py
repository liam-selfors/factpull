# hotdocs-criterion: sha256:1a00dbf509a9a2bfb7454600949066cb10129df0ae5371104a39bdf8bcb53e79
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
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "PLAN = " + repr(str(plan_src)),
        "TEMPLATE = " + repr(str(template)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'plan' and os.path.exists(PLAN):",
        "    with open(PLAN, encoding='utf-8') as src:",
        "        text = src.read()",
        "    os.makedirs('target', exist_ok=True)",
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as dst:",
        "        dst.write(text)",
        "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as p:",
        "        for line in p:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                path = s[5:].strip().strip('\"').strip(\"'\")",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    dmt = tmp_path / "fake_dmt.py"
    dmt.write_text("\n".join(lines), encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return dmt


def _make_workspace(tmp_path):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    port = _free_port()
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
        + "postgres_url = " + json.dumps(url) + "\n"
        + "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def _read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def test_ac_build_015_empties_only_when_plan_needs_room(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path)
    log_path = tmp_path / "dmt.log"
    plan_src = tmp_path / "plan.json"
    dmt = _write_fake_dmt(tmp_path, log_path, plan_src)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.setenv("PGCONNECT_TIMEOUT", "5")

    argv = ["build", "--workspace", str(w), "--force"]
    build_json = w / ".factpull" / "build.json"

    def run(label):
        if log_path.exists():
            log_path.unlink()
        capsys.readouterr()
        code = build_task.main(list(argv))
        out, err = capsys.readouterr()
        return code, _read_log(log_path), out, err

    def step(kind, detail):
        return {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}

    # No plan.json at all.
    if plan_src.exists():
        plan_src.unlink()
    code, log, out, err = run("no plan")
    assert code == 1, ("no plan", code, out, err)
    assert log == ["compile", "plan", "apply"], ("no plan", log)
    assert "Emptied" not in out, ("no plan", out)
    assert "factpull: load failed: " in err, ("no plan", err)
    assert "the tables are empty" not in err, ("no plan", err)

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
        label = (kind, detail)
        plan_src.write_text(json.dumps({"steps": [step(kind, detail)]}), encoding="utf-8")
        code, log, out, err = run(label)
        assert code == 1, (label, code, out, err)
        assert log == ["compile", "plan", "apply"], (label, log)
        assert "Emptied" not in out, (label, out)
        assert "factpull: load failed: " in err, (label, err)
        assert "the tables are empty" not in err, (label, err)

    needs_room = [
        ("add_column", {"requires_empty_table": True}),
        ("alter_column_type", {"change": "incompatible"}),
        ("alter_column_type", {"change": "narrowing"}),
        ("alter_column_nullable", {"nullable": False}),
        ("add_constraint", {}),
        ("rebuild_table", {}),
    ]
    for kind, detail in needs_room:
        label = (kind, detail)
        plan_src.write_text(json.dumps({"steps": [step(kind, detail)]}), encoding="utf-8")
        build_json.parent.mkdir(parents=True, exist_ok=True)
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
        code, log, out, err = run(label)
        assert code == 1, (label, code, out, err)
        assert log == ["compile", "plan"], (label, log)
        assert "factpull: load failed: " in err, (label, err)
        assert "the tables are empty" not in err, (label, err)
        assert not build_json.exists(), label