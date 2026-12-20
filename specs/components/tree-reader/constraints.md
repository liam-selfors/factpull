# Tree Reader — Non-Functional Constraints

- **Standard library only** (`json`, `xml.parsers.expat` or
  `xml.etree.ElementTree`).
- **No network or file access while parsing.** XML external entities and
  DTDs are never fetched.
- **Scale.** Reading a 50 MB JSON Lines file of 200,000 records completes
  in under 30 seconds.
