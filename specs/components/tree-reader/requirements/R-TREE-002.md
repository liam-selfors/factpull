# R-TREE-002

**R-TREE-002** — `read_tree` on an `.xml` file MUST return the root element converted exactly as the interface's "XML" section states: leaf elements as text or `None`, attributes under `@<name>`, child tags once as a value and repeated as a list, own text under `#text`, local names only.
