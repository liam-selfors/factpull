# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `dmt_writer.py`.

```
model_document(model: LogicalModel, schema: str, *, repo_root: str = ".") -> dict
profile_document(target: str, duckdb_path: str, postgres_url: str) -> dict
write_project(model: LogicalModel, project_dir: str, target: str, duckdb_path: str, postgres_url: str, *, repo_root: str = ".") -> list[str]
PASSWORD_ENV = "FACTPULL_PG_PASSWORD"
class WriteError(ValueError)
```

`LogicalModel` is `fp-records`', reached through dependency loading.

## Model document

`model_document` returns `{"version": 1, "entities": [...]}` with one
entity per entity type, in model order:

```yaml
- name: <entity name>
  schema: <schema>
  description: <entity description, or "" when None>
  columns:
    - {name: <field>, type: <type>, nullable: <bool>, description: <text, or "">}
  primary_key: [<field>, ...]          # omitted when the entity has no primary key
  foreign_keys:                        # omitted when the entity has none
    - {name: fk_<from_entity>_<relationship name>, columns: [<from field>, ...],
       references: "ref('<to_entity>')", referenced_columns: [<to field>, ...]}
```

A foreign key's name is `fk_<from_entity>_<relationship name>`, or,
when that is longer than 63 characters, its first 54 characters, `_`,
and the first 8 lowercase hex characters of the SHA-256 of the whole
name. Column keys appear in the order shown; `accepted_values: [...]` is added
after `description` when the field's `accepted_values` is not `None`.
A relationship becomes a foreign key on its `from_entity`, in model
order.

## Profile document

`profile_document` returns `{"factpull": {"target": "dev", "outputs": {"dev": <output>}}}`:

- `target` `duckdb`: `{"type": "duckdb", "path": <duckdb_path>, "schema": "main"}`.
- `target` `postgres`: from `postgres_url`
  (`postgresql://user[:password]@host[:port]/dbname`):
  `{"type": "postgres", "host": host, "port": port or 5432, "user": user,
  "password": <password template>, "dbname": dbname, "schema": "public"}`.
  The password in the URL is never copied.

The *password template* is this text, exactly (backslashes included):

```
{{ env_var('FACTPULL_PG_PASSWORD', '').encode('unicode_escape').decode().replace('\x22', '\x5cx22') }}
```

## Files

`write_project` creates `project_dir` and `project_dir/models` if needed
and writes, each with `yaml.safe_dump(doc, sort_keys=False,
allow_unicode=True, default_flow_style=False)` and then *made literal*,
in UTF-8:

- `dmt_project.yml`: `{"name": "factpull_model", "version": "1.0.0",
  "config-version": 1, "profile": "factpull", "model-paths": ["models"],
  "defaults": {"schema": <schema>}}`;
- `profiles.yml`: `profile_document(...)`; for `postgres`, the password
  line is not `safe_dump`'s but exactly
  `      password: "<password template>"` (six spaces, the template
  unchanged between double quotes), in the same place, put in after the
  rest of the file is made literal;
- `models/factpull.yml`: `model_document(model, <schema>)`;

where `<schema>` is `main` for `duckdb` and `public` for `postgres`. It
returns the three absolute paths in that order. Any other file already in
`project_dir/models` named `factpull*.yml` is deleted first.

dmt renders every one of these files as a Jinja template first and parses
the result as YAML second. The strings in them come from sources, model
answers and the config, so none of them may act as a template. *Making
literal* is one rule for the whole text of a file, whatever field a
string is in: every `{` that is directly followed by `{`, `%` or `#`
is replaced with `{% raw %}{{% endraw %}`, for each such `{` of the
original text (`{{{` followed by `x` has two). No template expression is
left except the password template, and rendering and then parsing the
file gives exactly the document that was written.

The password template turns the password into the
inside of a double-quoted YAML string: `unicode_escape` writes
backslashes, line breaks, control and non-ASCII characters as escapes
that YAML also has, and `replace` writes `"` as `\x22`. For every
password in the environment variable, rendering and then parsing the file
gives that password unchanged, as a string; the empty string when the
variable is not set.

## Errors

`WriteError`, its message containing the reason, for: a `target` other
than `duckdb` or `postgres` (the message contains the given `target`
value); a `postgres_url` that does not parse as
above, or whose user, password or dbname holds one of `/`, `?`, `#` and
`@` as itself rather than percent-encoded, so `/crm?sslmode=require` is
an error and not a database of that name (the message never contains the
password); a relationship whose `from_entity` or `to_entity` has no entity
type (message contains the entity name).
