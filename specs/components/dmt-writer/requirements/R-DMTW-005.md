# R-DMTW-005

**R-DMTW-005** — `write_project` MUST make every file it writes literal as the interface's "Files" section states, so that the password template is the only Jinja syntax in them that is evaluated, and rendering a file with Jinja and then parsing it as YAML yields exactly the document it was written from.
