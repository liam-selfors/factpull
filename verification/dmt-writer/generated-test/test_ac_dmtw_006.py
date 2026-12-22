# hotdocs-criterion: sha256:8bece89c5829a84a7257848e81271e4c1e29404fde83514a0c3d7dde114cda64
import importlib.util
import sys
from pathlib import Path

import jinja2
import yaml

import dmt_writer


POSTGRES_URL = "postgresql://app@db.internal:5433/crm"

PASSWORD_TEMPLATE = (
    "{{ env_var('FACTPULL_PG_PASSWORD', '')"
    ".encode('unicode_escape').decode()"
    ".replace('\\x22', '\\x5cx22') }}"
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen"
    )


def _tool_root():
    return str(_gen_dir().parent)


def _load_fp_records():
    base = _gen_dir() / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _one_entity_model():
    fp = _load_fp_records()
    entity = fp.EntityType(
        name="customer",
        description="A customer.",
        primary_key=["customer_id"],
        fields=[
            fp.Field(
                name="customer_id",
                type="bigint",
                nullable=False,
                description="",
            ),
            fp.Field(
                name="email",
                type="string(320)",
                nullable=True,
                description="",
            ),
        ],
        source_ids=["sources/customers.csv"],
    )
    return fp.LogicalModel(entity_types=[entity], relationships=[])


def _write(project_dir):
    return dmt_writer.write_project(
        _one_entity_model(),
        str(project_dir),
        "postgres",
        "",
        POSTGRES_URL,
        repo_root=_tool_root(),
    )


def _make_read(profiles_text):
    def read(password):
        def env_var(name, default=None):
            if name == "FACTPULL_PG_PASSWORD":
                return default if password is None else password
            return default

        env = jinja2.Environment(
            undefined=jinja2.StrictUndefined,
            autoescape=False,
            keep_trailing_newline=True,
        )
        rendered = env.from_string(profiles_text).render(env_var=env_var)
        return yaml.safe_load(rendered)

    return read


def _expected(password):
    return {
        "type": "postgres",
        "host": "db.internal",
        "port": 5433,
        "user": "app",
        "password": password,
        "dbname": "crm",
        "schema": "public",
    }


def _passwords():
    return [
        "",
        "'",
        '"',
        "\\",
        "\\" + "x22",
        "\\" + "\\" + '"',
        "a#b",
        " # b",
        "a: b",
        "{" + "{ x }" + "}",
        "{" + "% raw %" + "}",
        "{" + "# c",
        "}" + "}",
        "1234",
        "null",
        " a ",
        "- a",
        "a\nb\rc\td",
        "\n",
        "\r",
        "\t",
        chr(0x0001),
        chr(0x0085),
        chr(0x2028),
        chr(0x0001) + chr(0x0085) + chr(0x2028),
        chr(0x00DF),
        chr(0x1F600),
    ]


def test_ac_dmtw_006_password_round_trips(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write(project_dir)

    profiles_path = project_dir / "profiles.yml"
    text = profiles_path.read_bytes().decode("utf-8")
    read = _make_read(text)

    for password in _passwords():
        result = read(password)
        dev = result["factpull"]["outputs"]["dev"]
        assert isinstance(dev["password"], str), repr(password)
        assert dev == _expected(password), repr(password)

    result = read(None)
    dev = result["factpull"]["outputs"]["dev"]
    assert isinstance(dev["password"], str)
    assert dev == _expected("")


def test_ac_dmtw_006_profiles_deterministic_and_password_line(tmp_path):
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    _write(dir_a)
    _write(dir_b)

    bytes_a = (dir_a / "profiles.yml").read_bytes()
    bytes_b = (dir_b / "profiles.yml").read_bytes()
    assert bytes_a == bytes_b

    expected_line = '      password: "' + PASSWORD_TEMPLATE + '"'
    lines = bytes_a.decode("utf-8").split("\n")
    lines = [line[:-1] if line.endswith("\r") else line for line in lines]
    assert lines.count(expected_line) == 1