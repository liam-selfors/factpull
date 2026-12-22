# AC-DMTW-007

Covers: R-DMTW-005
Kind: generated-test

```gherkin
Given render(path), which reads the file, renders its text with
  jinja2.Environment(undefined=jinja2.StrictUndefined, autoescape=False, keep_trailing_newline=True)
  and no context except env_var(name, default=None), which records its
  name argument in a list and returns "LEAKED", and returns yaml.safe_load of the result
  And these texts, called T: "{{ env_var('HOME') }}", "{% for x in y %}", "{# note #}", "{{{ a }}}",
  "{% raw %}", "{% endraw %}", "{%- endraw -%}", "a { b } {} % #", "{", "{{", "it's {{ \"x\" }}: #1\nnext",
  and "{{ name }} " repeated 30 times
  And a LogicalModel with one entity type per text of T, named "e0", "e1", … with that
  text as its description, primary_key ["id"] and two fields: id (integer, not nullable,
  description that text) and v (string(64), nullable, description 'From column "' + text + '".',
  accepted_values [text, "plain"])
When write_project(model, project_dir, "duckdb", "/w/{{ x }}/{% y %}.duckdb", "") is called
Then render of models/factpull.yml equals model_document(model, "main"),
  render of profiles.yml equals profile_document("duckdb", "/w/{{ x }}/{% y %}.duckdb", ""),
  render of dmt_project.yml has the name "factpull_model", and env_var was never called

When write_project(model, project_dir, "postgres", "", "postgresql://a{{b@h/d{%c") is called
Then render of profiles.yml has outputs.dev user "a{{b", dbname "d{%c" and password "LEAKED",
  and env_var was called for "FACTPULL_PG_PASSWORD" only
```
