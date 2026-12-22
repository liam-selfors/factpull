# hotdocs-criterion: sha256:c406464c02e60af2bb1722063bde1d47f5aadc79a53af52ab0b5b89cfea2b3de
import os
import stat
import sys
from pathlib import Path

import export_task


def make_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(' '.join(args) + '\\n')\n"
        "out = None\n"
        "if '--out' in args:\n"
        "    i = args.index('--out')\n"
        "    if i + 1 < len(args):\n"
        "        out = args[i + 1]\n"
        "if args and args[0] == 'erd' and out is not None:\n"
        "    parent = os.path.dirname(out)\n"
        "    if parent:\n"
        "        os.makedirs(parent, exist_ok=True)\n"
        "    with open(out, 'w', encoding='utf-8') as fh:\n"
        "        fh.write('diagram')\n"
        "elif args and args[0] == 'dbt' and out is not None:\n"
        "    os.makedirs(out, exist_ok=True)\n"
        "    files = os.environ.get('FAKE_DBT_FILES', 'sources/main.yml')\n"
        "    for rel in [p for p in files.split(',') if p]:\n"
        "        target = os.path.join(out, *rel.split('/'))\n"
        "        os.makedirs(os.path.dirname(target), exist_ok=True)\n"
        "        with open(target, 'w', encoding='utf-8') as fh:\n"
        "            fh.write('generated ' + rel + '\\n')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def read_log_lines(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def test_ac_export_002(tmp_path, monkeypatch, capsys):
    base = tmp_path.resolve()
    w = base / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / "model").mkdir()
    (w / "model" / "dmt_project.yml").write_text("", encoding="utf-8")

    log_path = base / "dmt.log"
    fake = make_fake_dmt(base, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.delenv("FAKE_DBT_FILES", raising=False)

    c = base / "cwd"
    c.mkdir()
    monkeypatch.chdir(c)
    c_str = os.getcwd()
    ws = str(w)

    # First: default erd export
    rc = export_task.main(["export", "erd", "--workspace", ws])
    out = capsys.readouterr()
    expected_path = ws + "/exports/erd.mmd"
    assert rc == 0, out.err
    assert out.out == "Wrote " + expected_path + "\n"
    assert Path(expected_path).read_text(encoding="utf-8") == "diagram"
    lines = read_log_lines(log_path)
    assert lines == ["erd export --format mermaid --out " + expected_path]

    # Second: dbml with relative --out from current directory c
    rc = export_task.main(
        ["export", "erd", "--format", "dbml", "--out", "out/d.dbml", "--workspace", ws]
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    lines = read_log_lines(log_path)
    assert lines[-1] == "erd export --format dbml --out " + c_str + "/out/d.dbml"

    # Third: dbt export with --contracts
    rc = export_task.main(["export", "dbt", "--contracts", "--workspace", ws])
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Wrote " + ws + "/exports/dbt\n"
    lines = read_log_lines(log_path)
    last = lines[-1]
    prefix = "dbt export --out "
    suffix = " --contracts"
    assert last.startswith(prefix), last
    assert last.endswith(suffix), last
    temp_dir = last[len(prefix):len(last) - len(suffix)]
    assert temp_dir != ""
    assert not os.path.exists(temp_dir)
    main_yml = w / "exports" / "dbt" / "sources" / "main.yml"
    assert main_yml.read_text(encoding="utf-8") == "generated sources/main.yml\n"