# hotdocs-criterion: sha256:1043911db16b25c7ce510c218ad7bf6ab8ee55965383d5ebc4b0c99d7795ace1
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import report_task


NOW = "2026-12-23T12:00:00Z"

REPORT_USAGE = (
    "factpull: usage: factpull report [--since YYYY-MM-DD] [--until YYYY-MM-DD] "
    "[--json] [--workspace DIR]\n"
)
REVIEW_USAGE = (
    "factpull: usage: factpull review [--below CONFIDENCE] [--json] [--workspace DIR]\n"
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(report_task.__file__).resolve().parents if p.name == "gen"
    )


def _repo_root():
    return str(_gen_dir().parent)


def _fp_config():
    base = _gen_dir() / "fp-config"
    flat = base / "fp_config.py"
    path = flat if flat.is_file() else base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_config")


def _call(capsys, argv):
    capsys.readouterr()
    code = report_task.main(argv, repo_root=_repo_root(), now=NOW)
    out, err = capsys.readouterr()
    return code, out, err


REPORT_BAD = [
    ["report", "--since"],
    ["report", "--json", "--json"],
    ["report", "extra"],
    ["report", "--bogus"],
    ["report", "--since", "2026-02-30"],
    ["report", "--until", "21-12-2026"],
    ["report", "--since", "2026-12-21", "--until", "2026-12-20"],
]

REVIEW_BAD = [
    ["review", "--below"],
    ["review", "--below", "0"],
    ["review", "--below", "1.5"],
    ["review", "--below", "abc"],
    ["review", "--below", "0.5", "--below", "0.6"],
    ["review", "x"],
]


@pytest.mark.parametrize("args", REPORT_BAD)
def test_report_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "e"
    e.mkdir()
    code, out, err = _call(capsys, list(args) + ["--workspace", str(e)])
    assert code == 3
    assert out == ""
    assert err == REPORT_USAGE


@pytest.mark.parametrize("args", REVIEW_BAD)
def test_review_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "e"
    e.mkdir()
    code, out, err = _call(capsys, list(args) + ["--workspace", str(e)])
    assert code == 3
    assert out == ""
    assert err == REVIEW_USAGE


@pytest.mark.parametrize("verb", ["report", "review"])
def test_no_database(tmp_path, capsys, verb):
    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    config = fp_config.load_config(str(ws), environ={})
    db_path = field(field(config, "output"), "duckdb_path")
    assert not os.path.exists(db_path)

    code, out, err = _call(capsys, [verb, "--workspace", str(ws)])
    assert code == 1
    assert out == ""
    assert err == "factpull: no database at " + db_path + "; run factpull build first\n"


@pytest.mark.parametrize("verb", ["report", "review"])
def test_no_claims(tmp_path, capsys, verb):
    import duckdb

    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    db_file = str(tmp_path / "data" / "only_t.duckdb")
    os.makedirs(os.path.dirname(db_file))
    con = duckdb.connect(db_file)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()

    toml_value = '"' + db_file.replace("\\", "\\\\").replace('"', '\\"') + '"'
    (ws / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + toml_value + "\n", encoding="utf-8"
    )
    config = fp_config.load_config(str(ws), environ={})
    db_path = field(field(config, "output"), "duckdb_path")
    assert db_path == db_file

    code, out, err = _call(capsys, [verb, "--workspace", str(ws)])
    assert code == 1
    assert out == ""
    assert err == (
        "factpull: no claims in "
        + db_path
        + "; build with conversation or document sources first\n"
    )