# R-REC-001

**R-REC-001** — For every `Source`, `Chunk`, `Fact` and `LogicalModel` `x`, `to_dict(x)` MUST return a dict of plain JSON types whose keys and nesting are exactly those of its data document, and the matching `*_from_dict(to_dict(x))` MUST equal `x`, with every nested object rebuilt as its dataclass.
