# AC-CFG-008

Covers: R-CFG-005
Kind: generated-test

```gherkin
Given two temporary directories, a with factpull.toml holding default_config_text() and b with an empty factpull.toml
When load_config(a) and load_config(b) are called
Then the two Configs are equal except for workspace and the paths derived from it,
  and default_config_text() contains a line starting "#" before "[extract]"
```
