# hotdocs-criterion: sha256:fe02e6628127fc6c52c7ee0f865471210444f923a6093875999d63cb66c2bba4
import importlib.util
import sys
from pathlib import Path

import pytest

import discrepancy_task


DISCREPANCIES_USAGE = (
    "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
)
RESOLVE_USAGE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
    "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")


def _tool_root():
    return str(_gen_dir().parent)


def _fp_config():
    base = _gen_dir() / "fp-config"
    flat = base / "fp_config.py"
    path = flat if flat.is_file() else base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_config")


def _run(argv, capsys):
    capsys.readouterr()
    code = discrepancy_task.main(argv, repo_root=_tool_root(), now="2026-01-01T00:00:00Z")
    out, err = capsys.readouterr()
    return code, out, err


@pytest.mark.parametrize(
    "args",
    [
        ["discrepancies", "--kind"],
        ["discrepancies", "--json", "--json"],
        ["discrepancies", "extra"],
        ["discrepancies", "--bogus"],
    ],
)
def test_discrepancies_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "empty"
    e.mkdir()
    code, out, err = _run(args + ["--workspace", str(e)], capsys)
    assert code == 3
    assert out == ""
    assert err == DISCREPANCIES_USAGE
    assert list(e.iterdir()) == []


@pytest.mark.parametrize(
    "args",
    [
        ["resolve"],
        ["resolve", "--accept"],
        ["resolve", "d1"],
        ["resolve", "d1", "--accept", "--reopen"],
        ["resolve", "d1", "--value"],
        ["resolve", "d1", "--accept", "x"],
    ],
)
def test_resolve_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "empty"
    e.mkdir()
    code, out, err = _run(args + ["--workspace", str(e)], capsys)
    assert code == 3
    assert out == ""
    assert err == RESOLVE_USAGE
    assert list(e.iterdir()) == []


def test_no_database(tmp_path, capsys):
    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    config = fp_config.load_config(fp_config.find_workspace(str(ws)))
    db_path = field(field(config, "output"), "duckdb_path")
    assert not Path(db_path).exists()

    code, out, err = _run(["discrepancies", "--workspace", str(ws)], capsys)
    assert code == 1
    assert out == ""
    assert err == "factpull: no database at " + db_path + "; run factpull build first\n"


def test_no_discrepancy_table(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + '"' + "data.duckdb" + '"' + "\n",
        encoding="utf-8",
    )
    config = fp_config.load_config(fp_config.find_workspace(str(ws)))
    db_path = field(field(config, "output"), "duckdb_path")

    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()
    assert Path(db_path).is_file()

    code, out, err = _run(["discrepancies", "--workspace", str(ws)], capsys)
    assert code == 1
    assert out == ""
    assert err == (
        "factpull: no discrepancies in "
        + db_path
        + "; build with conversation or document sources first\n"
    )