# AC-FPCLI-003

Covers: R-FPCLI-003
Kind: generated-test

```gherkin
Given a temporary directory root holding a copy of factpull_cli.py at root/gen/factpull-cli/factpull_cli.py,
  loaded by path as its own module
And root/pyproject.toml containing [project] with name = "factpull" and version = "9.8.7a1"
When version() of the copy is called
Then it returns "9.8.7a1"

Given the same copy, with root/pyproject.toml's name changed to "other" and version "1.2.3",
  and importlib.metadata.version patched to return "4.5.6" for "factpull"
When version() of the copy is called
Then it returns "4.5.6"

Given the same copy with root/pyproject.toml removed,
  and importlib.metadata.version patched to raise importlib.metadata.PackageNotFoundError
When version() of the copy is called
Then it returns "0+unknown"

Given root/pyproject.toml containing "not [valid toml",
  and importlib.metadata.version patched to return "4.5.6" for "factpull"
When version() of the copy is called
Then it returns "4.5.6"
```
