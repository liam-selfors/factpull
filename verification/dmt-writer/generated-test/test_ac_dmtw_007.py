# hotdocs-criterion: sha256:46f017278913a3468715b9338a32a82d1395ae93a408bd8a251243b3cd35e633
import importlib.util
import sys
from pathlib import Path

import pytest

import dmt_writer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_FP_RECORDS = (
    "import dataclasses\n"
    "from typing import Optional\n"
    "\n"
    "\n"
    "class RecordFormatError(ValueError):\n"
    "    pass\n"
    "\n"
    "\n"
    "@dataclasses.dataclass\n"
    "class Field:\n"
    "    name: str\n"
    "    type: str\n"
    "    nullable: bool = True\n"
    "    description: Optional[str] = None\n"
    "    accepted_values: Optional[list] = None\n"
    "\n"
    "\n"
    "@dataclasses.dataclass\n"
    "class EntityType:\n"
    "    name: str\n"
    "    description: Optional[str] = None\n"
    "    primary_key: list = dataclasses.field(default_factory=list)\n"
    "    fields: list = dataclasses.field(default_factory=list)\n"
    "    source_ids: list = dataclasses.field(default_factory=list)\n"
    "\n"
    "\n"
    "@dataclasses.dataclass\n"
    "class Relationship:\n"
    "    name: str\n"
    "    from_entity: str\n"
    "    from_fields: list\n"
    "    to_entity: str\n"
    "    to_fields: list\n"
    "    nullable: Optional[bool] = None\n"
    "\n"
    "\n"
    "@dataclasses.dataclass\n"
    "class LogicalModel:\n"
    "    entity_types: list = dataclasses.field(default_factory=list)\n"
    "    relationships: list = dataclasses.field(default_factory=list)\n"
    "\n"
    "\n"
    "def to_dict(obj):\n"
    "    return dataclasses.asdict(obj)\n"
    "\n"
    "\n"
    "def _field_from_dict(d):\n"
    "    for k in ('name', 'type'):\n"
    "        if k not in d:\n"
    "            raise RecordFormatError(k)\n"
    "    return Field(**d)\n"
    "\n"
    "\n"
    "def _entity_from_dict(d):\n"
    "    if 'name' not in d:\n"
    "        raise RecordFormatError('name')\n"
    "    d = dict(d)\n"
    "    d['fields'] = [_field_from_dict(f) for f in d.get('fields', [])]\n"
    "    return EntityType(**d)\n"
    "\n"
    "\n"
    "def _relationship_from_dict(d):\n"
    "    for k in ('name', 'from_entity', 'from_fields', 'to_entity', 'to_fields'):\n"
    "        if k not in d:\n"
    "            raise RecordFormatError(k)\n"
    "    return Relationship(**d)\n"
    "\n"
    "\n"
    "def model_from_dict(d):\n"
    "    return LogicalModel(\n"
    "        entity_types=[_entity_from_dict(e) for e in d.get('entity_types', [])],\n"
    "        relationships=[_relationship_from_dict(r) for r in d.get('relationships', [])],\n"
    "    )\n"
)


T = [
    "{{ env_var('HOME') }}",
    "{% for x in y %}",
    "{# note #}",
    "{{{ a }}}",
    "{% raw %}",
    "{% endraw %}",
    "{%- endraw -%}",
    "a { b } {} % #",
    "{",
    "{{",
    "it's {{ \"x\" }}: #1\nnext",
    "{{ name }} " * 30,
]


def _setup_repo(tmp_path):
    repo_root = tmp_path / "repo"
    pkg = repo_root / "gen" / "fp-records"
    pkg.mkdir(parents=True)
    path = pkg / "fp_records.py"
    path.write_text(FAKE_FP_RECORDS, encoding="utf-8")
    fp_records = load_module(str(path), "fp_records")
    return str(repo_root), fp_records


def _make_model(fp_records):
    entity_types = []
    for i, text in enumerate(T):
        entity_types.append(
            {
                "name": "e" + str(i),
                "description": text,
                "primary_key": ["id"],
                "fields": [
                    {
                        "name": "id",
                        "type": "integer",
                        "nullable": False,
                        "description": text,
                        "accepted_values": None,
                    },
                    {
                        "name": "v",
                        "type": "string(64)",
                        "nullable": True,
                        "description": 'From column "' + text + '".',
                        "accepted_values": [text, "plain"],
                    },
                ],
                "source_ids": [],
            }
        )
    return fp_records.model_from_dict(
        {"entity_types": entity_types, "relationships": []}
    )


class Renderer:
    def __init__(self):
        self.calls = []

    def env_var(self, name, default=None):
        self.calls.append(name)
        return "LEAKED"

    def render(self, path):
        jinja2 = pytest.importorskip("jinja2")
        yaml = pytest.importorskip("yaml")
        text = Path(path).read_text(encoding="utf-8")
        env = jinja2.Environment(
            undefined=jinja2.StrictUndefined,
            autoescape=False,
            keep_trailing_newline=True,
        )
        rendered = env.from_string(text).render(env_var=self.env_var)
        return yaml.safe_load(rendered)


def test_duckdb_files_render_to_their_documents_without_evaluating_anything(tmp_path):
    repo_root, fp_records = _setup_repo(tmp_path)
    model = _make_model(fp_records)
    project_dir = tmp_path / "duck_project"
    duckdb_path = "/w/{{ x }}/{% y %}.duckdb"

    dmt_writer.write_project(
        model, str(project_dir), "duckdb", duckdb_path, "", repo_root=repo_root
    )

    r = Renderer()
    model_doc = r.render(project_dir / "models" / "factpull.yml")
    assert model_doc == dmt_writer.model_document(model, "main", repo_root=repo_root)

    profiles_doc = r.render(project_dir / "profiles.yml")
    assert profiles_doc == dmt_writer.profile_document("duckdb", duckdb_path, "")

    project_doc = r.render(project_dir / "dmt_project.yml")
    assert project_doc["name"] == "factpull_model"

    assert r.calls == []


def test_postgres_profile_renders_literally_except_password_template(tmp_path):
    repo_root, fp_records = _setup_repo(tmp_path)
    model = _make_model(fp_records)
    project_dir = tmp_path / "pg_project"

    dmt_writer.write_project(
        model,
        str(project_dir),
        "postgres",
        "",
        "postgresql://a{{b@h/d{%c",
        repo_root=repo_root,
    )

    r = Renderer()
    profiles_doc = r.render(project_dir / "profiles.yml")
    dev = profiles_doc["factpull"]["outputs"]["dev"]
    assert dev["user"] == "a{{b"
    assert dev["dbname"] == "d{%c"
    assert dev["password"] == "LEAKED"

    assert len(r.calls) >= 1
    assert all(name == "FACTPULL_PG_PASSWORD" for name in r.calls), r.calls