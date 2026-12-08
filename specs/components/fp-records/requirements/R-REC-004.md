# R-REC-004

**R-REC-004** — Every `*_from_dict` function and `read_facts` MUST raise `RecordFormatError` when a required key (as the interface lists them) is missing, a value has the wrong JSON type, or a closed-set value (`Source.kind`, `Fact.kind`, `Fact.value_type`) is outside its set. The message MUST contain the key's name, and for `read_facts` also `line <n>` with the 1-based line number.
