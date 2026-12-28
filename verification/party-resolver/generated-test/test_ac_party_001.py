# hotdocs-criterion: sha256:0e627b0548f0b9267ab8409274a6e54dfabd99a48a88711a12925712af338177
"""AC-PARTY-001: person_key, org_key and column_roles compute as the interface states."""

import pytest

import party_resolver


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Hall Jr., Robert L.", "robert hall"),
        ("Kitchen, Louise", "louise kitchen"),
        ("John J. Llodra", "john llodra"),
        ("O'Neil-Smith, Mary", "mary o'neil-smith"),
        ("Craig", "craig"),
        (None, ""),
    ],
)
def test_person_key(name, expected):
    assert party_resolver.person_key(name) == expected


@pytest.mark.parametrize(
    "name, expected",
    [
        ("The Acme Co. Inc", "acme"),
        ("Enron Corp.", "enron"),
        ("Central Maine Power Company", "central maine power"),
        ("Co", ""),
        (None, ""),
    ],
)
def test_org_key(name, expected):
    assert party_resolver.org_key(name) == expected


def test_column_roles_email_name_org():
    result = party_resolver.column_roles(
        ["Full Name", "email_opt_in", "Email Address", "Org"],
        [["Ann Lee", "yes", "ann@x.com", "Acme"], ["Bo Chen", "no", "", "Beta"]],
    )
    assert result == {
        "email": 2,
        "name": 0,
        "first": None,
        "last": None,
        "org": 3,
        "people": [],
    }


def test_column_roles_first_last_counterparty():
    result = party_resolver.column_roles(
        ["First Name", "Last Name", "counterparty"],
        [["Ann", "Lee", "X"]],
    )
    assert result == {
        "email": None,
        "name": None,
        "first": 0,
        "last": 1,
        "org": 2,
        "people": [],
    }


def test_column_roles_no_matching_columns():
    result = party_resolver.column_roles(
        ["first_name", "surname", "e_mail"],
        [["Ann", "Lee", "a@x"]],
    )
    assert result == {
        "email": None,
        "name": None,
        "first": None,
        "last": None,
        "org": None,
        "people": [],
    }


def test_column_roles_people_columns():
    result = party_resolver.column_roles(
        ["deal", "Originator", "owner", "approved_by", "name"],
        [["CMP", "Ader, Jeff", "x@y", None, "Ann"]],
    )
    assert result == {
        "email": None,
        "name": 4,
        "first": None,
        "last": None,
        "org": None,
        "people": [1, 2, 3],
    }