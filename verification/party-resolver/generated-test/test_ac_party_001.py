# hotdocs-criterion: sha256:cad70864422f5ac5ddf480e07f2132004447a744afbf746f3c51ba47fa3a2c94
import pytest

import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


ROLE_KEYS = ["email", "name", "first", "last", "org", "people"]


def roles_of(result):
    out = {}
    for key in ROLE_KEYS:
        out[key] = field(result, key)
    out["people"] = list(out["people"])
    return out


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


def test_column_roles_name_email_org_with_non_email_email_column():
    result = party_resolver.column_roles(
        ["Full Name", "email_opt_in", "Email Address", "Org"],
        [["Ann Lee", "yes", "ann@x.com", "Acme"], ["Bo Chen", "no", "", "Beta"]],
    )
    assert roles_of(result) == {
        "email": 2,
        "name": 0,
        "first": None,
        "last": None,
        "org": 3,
        "people": [],
    }


def test_column_roles_first_last_counterparty():
    result = party_resolver.column_roles(
        ["First Name", "Last Name", "counterparty"], [["Ann", "Lee", "X"]]
    )
    assert roles_of(result) == {
        "email": None,
        "name": None,
        "first": 0,
        "last": 1,
        "org": 2,
        "people": [],
    }


def test_column_roles_first_without_last_and_e_mail_not_email():
    result = party_resolver.column_roles(
        ["first_name", "surname", "e_mail"], [["Ann", "Lee", "a@x"]]
    )
    assert roles_of(result) == {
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
    assert roles_of(result) == {
        "email": None,
        "name": 4,
        "first": None,
        "last": None,
        "org": None,
        "people": [1, 2, 3],
    }