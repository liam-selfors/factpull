# R-REC-005

**R-REC-005** — A dataclass built with only its required fields MUST have these defaults: every list field a new empty list (not shared between instances), every dict field a new empty dict, `Evidence.confidence` `1.0`, `Field.nullable` `True`, and every other optional field `None`. The required fields are those the interface lists.
