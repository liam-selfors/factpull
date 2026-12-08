# AC-TMOD-006

Covers: R-TMOD-003
Kind: generated-test

```gherkin
Given TableProfiles built directly: "a" (primary_key ["a_id"], columns a_id integer not nullable),
  "b" (primary_key ["b_id"], columns b_id integer not nullable, a_id integer not nullable,
  a2 integer nullable), and inclusions in this order:
  Inclusion("b", "a2", "a", "a_id"), Inclusion("ghost", "x", "a", "a_id"),
  Inclusion("b", "a_id", "a", "a_id")
When build_model(profiles, inclusions) is called
Then relationships are exactly, in order,
  Relationship(name="b_a2", from_entity="b", from_fields=["a2"], to_entity="a", to_fields=["a_id"], nullable=True)
  and Relationship(name="b_a_id", from_entity="b", from_fields=["a_id"], to_entity="a", to_fields=["a_id"], nullable=False)
```
