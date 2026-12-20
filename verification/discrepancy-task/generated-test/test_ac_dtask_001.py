# hotdocs-criterion: sha256:3cef81995f1476bb4e33ab2f194d37152cc4426a21c00a71f528f526d61fdac3
import importlib.util
import json
import os
import sys
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


DISCREPANCIES_USAGE = (
    "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
)
RESOLVE_USAGE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
    "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
)

DISCREPANCIES_BAD_ARGS = [
    ["discrepancies", "--kind"],
    ["discrepancies", "--json", "--json"],
    ["discrepancies", "extra"],
    ["discrepancies", "--bogus"],
]

RESOLVE_BAD_ARGS = [
    ["resolve"],
    ["resolve", "--accept"],
    ["resolve", "d1"],
    ["resolve", "d1", "--accept", "--reopen"],
    ["resolve", "d1", "--value"],
    ["resolve", "d1", "--accept", "x"],
]

# The documented defaults of factpull.toml, used only when the real
# fp-config module file cannot be located from this test's surroundings.
# fp-config documents that default_config_text() loads to the same Config
# as a file with every key at its default, which is what this text is.
FALLBACK_DEFAULT_CONFIG_TEXT = (
    "[sources]\n"
    'paths = ["sources"]\n'
    "exclude = []\n"
    "\n"
    "[model]\n"
    'provider = "anthropic"\n'
    'extract_model = "claude-sonnet-5-5"\n'
    'schema_model = "claude-opus-5-5"\n'
    'api_key_env = "ANTHROPIC_API_KEY"\n'
    "\n"
    "[extract]\n"
    "chunk_chars = 6000\n"
    "overlap_chars = 400\n"
    "min_confidence = 0.5\n"
    "passes = 2\n"
    "\n"
    "[output]\n"
    'project_dir = "model"\n'
    'target = "duckdb"\n'
    'duckdb_path = "factpull.duckdb"\n'
    'postgres_url = ""\n'
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    starts = []
    module_file = getattr(discrepancy_task, "__file__", None)
    if module_file:
        starts.append(Path(os.path.abspath(module_file)))
        starts.append(Path(module_file).resolve())
    starts.append(Path(os.path.abspath(__file__)))
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()) / "_")
    seen = set()
    for start in starts:
        for parent in start.parents:
            for candidate in (parent, parent / "gen"):
                if candidate.name != "gen":
                    continue
                key = str(candidate)
                if key in seen:
                    continue
                seen.add(key)
                if candidate.is_dir():
                    yield candidate


def _find_fp_config_file():
    for gen in _candidate_gen_dirs():
        base = gen / "fp-config"
        flat = base / "fp_config.py"
        if flat.is_file():
            return flat
        package = base / "fp_config" / "__init__.py"
        if package.is_file():
            return package
    return None


def _default_config_text():
    path = _find_fp_config_file()
    if path is None:
        return FALLBACK_DEFAULT_CONFIG_TEXT
    previous = sys.modules.get("fp_config")
    try:
        module = load_module(str(path), "fp_config")
        text = module.default_config_text()
    except Exception:
        if previous is not None:
            sys.modules["fp_config"] = previous
        else:
            sys.modules.pop("fp_config", None)
        return FALLBACK_DEFAULT_CONFIG_TEXT
    if not isinstance(text, str):
        return FALLBACK_DEFAULT_CONFIG_TEXT
    return text


@pytest.fixture
def repo_root(tmp_path):
    # A fresh directory with no gen/ in it: the real dependencies are used.
    root = tmp_path / "repo_root"
    root.mkdir()
    return str(root)


@pytest.fixture
def empty_dir(tmp_path):
    e = tmp_path / "e"
    e.mkdir()
    return str(e)


@pytest.mark.parametrize("args", DISCREPANCIES_BAD_ARGS, ids=lambda a: " ".join(a))
def test_discrepancies_usage_errors(args, empty_dir, repo_root, capsys):
    argv = list(args) + ["--workspace", empty_dir]
    capsys.readouterr()
    code = discrepancy_task.main(argv, repo_root=repo_root)
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert captured.err == DISCREPANCIES_USAGE
    assert os.listdir(empty_dir) == []


@pytest.mark.parametrize("args", RESOLVE_BAD_ARGS, ids=lambda a: " ".join(a))
def test_resolve_usage_errors(args, empty_dir, repo_root, capsys):
    argv = list(args) + ["--workspace", empty_dir]
    capsys.readouterr()
    code = discrepancy_task.main(argv, repo_root=repo_root)
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert captured.err == RESOLVE_USAGE
    assert os.listdir(empty_dir) == []


def test_no_database_file(tmp_path, repo_root, capsys):
    workspace = tmp_path / "ws_default"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text(_default_config_text(), encoding="utf-8")
    # output.duckdb_path defaults to "factpull.duckdb", stored as
    # os.path.join(os.path.abspath(workspace), "factpull.duckdb").
    duckdb_path = os.path.join(os.path.abspath(str(workspace)), "factpull.duckdb")
    assert not os.path.exists(duckdb_path)

    capsys.readouterr()
    code = discrepancy_task.main(
        ["discrepancies", "--workspace", str(workspace)], repo_root=repo_root
    )
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == (
        "factpull: no database at " + duckdb_path + "; run factpull build first\n"
    )


def test_database_without_discrepancy_table(tmp_path, repo_root, capsys):
    workspace = tmp_path / "ws_db"
    workspace.mkdir()
    db_dir = tmp_path / "data"
    db_dir.mkdir()
    db_path = os.path.abspath(str(db_dir / "only_t.duckdb"))

    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()

    (workspace / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + json.dumps(db_path) + "\n", encoding="utf-8"
    )

    capsys.readouterr()
    code = discrepancy_task.main(
        ["discrepancies", "--workspace", str(workspace)], repo_root=repo_root
    )
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == (
        "factpull: no discrepancies in "
        + db_path
        + "; build with conversation or document sources first\n"
    )