# hotdocs-criterion: sha256:cd654cb1f02ade2446a071d14ccd2b76391c5b518892242eb8b22e0c7e8e1c3e
"""CS-FACT-003: two sources naming the same company differently ("ACME
Corporation" and "Acme Corp") end up as one company row, and the
provenance links that row to both sources.

Exercised through party_resolver.resolve_parties, which joins
organization members whose org_key is equal. Its `party` table holds the
one row, and `party_member` links that row to the source of each member.
"""

import hashlib

import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SOURCE_A = "sources/customers.csv"
SOURCE_B = "sources/accounts.csv"


def _tables():
    return [
        {
            "source_id": SOURCE_A,
            "entity": "customers",
            "columns": ["company"],
            "rows": [["ACME Corporation"]],
        },
        {
            "source_id": SOURCE_B,
            "entity": "accounts",
            "columns": ["company_name"],
            "rows": [["Acme Corp"]],
        },
    ]


def test_org_keys_agree_for_both_spellings():
    assert party_resolver.org_key("ACME Corporation") == "acme"
    assert party_resolver.org_key("Acme Corp") == "acme"


def test_same_company_from_two_sources_is_one_row_linked_to_both(tmp_path):
    build = party_resolver.resolve_parties(
        [], [], _tables(), model=None, repo_root=str(tmp_path)
    )

    parties = field(build, "parties")
    orgs = [p for p in parties if field(p, "kind") == "organization"]

    # The company table holds one row for both spellings.
    assert len(orgs) == 1, parties
    assert len(parties) == 1, parties
    company = orgs[0]

    expected_id = "p" + hashlib.sha256("organization|acme".encode("utf-8")).hexdigest()[:12]
    assert field(company, "party_id") == expected_id
    assert field(company, "name") == "ACME Corporation"

    # Provenance: the row's members link it to both sources.
    members = field(company, "members")
    assert len(members) == 2
    assert [field(m, "source_id") for m in members] == [SOURCE_A, SOURCE_B]
    assert [field(m, "name") for m in members] == ["ACME Corporation", "Acme Corp"]
    assert [field(m, "member_ref") for m in members] == ["customers:1:org", "accounts:1:org"]
    for m in members:
        assert field(m, "kind") == "organization"
        assert field(m, "member_kind") == "table_row"

    # The model's party table lists both sources.
    model = field(build, "model")
    entity_types = field(model, "entity_types")
    names = [field(et, "name") for et in entity_types]
    assert names == ["party", "party_member"]
    for et in entity_types:
        assert list(field(et, "source_ids")) == sorted([SOURCE_A, SOURCE_B])

    # The member batch links the one party_id to both sources.
    batches = field(build, "batches")
    assert len(batches) == 2
    member_batch = batches[1]
    columns = list(field(member_batch, "columns"))
    assert columns == ["member_kind", "member_ref", "party_id", "source_id", "name", "email"]
    party_batch = batches[0]
    assert list(field(party_batch, "columns")) == ["party_id", "kind", "name", "email", "members"]

    rows_attr = None
    for candidate in ("rows",):
        try:
            rows_attr = field(member_batch, candidate)
            break
        except (KeyError, AttributeError):
            rows_attr = None
    if rows_attr is not None:
        member_rows = [list(r) for r in rows_attr]
        pid = columns.index("party_id")
        sid = columns.index("source_id")
        assert {r[pid] for r in member_rows} == {expected_id}
        assert sorted(r[sid] for r in member_rows) == sorted([SOURCE_A, SOURCE_B])
        party_rows = [list(r) for r in field(party_batch, "rows")]
        assert len(party_rows) == 1
        assert party_rows[0][0] == expected_id
        assert party_rows[0][1] == "organization"
        assert party_rows[0][4] == "2"