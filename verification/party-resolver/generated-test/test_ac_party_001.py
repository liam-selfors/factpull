# hotdocs-criterion: sha256:8331e78840850a25e5e7c1e900a9e7e69b59071cf11e4f54e223cbe511d5583a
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
    assert dict(result) == {"email": 2, "name": 0, "first": None, "last": None, "org": 3}


def test_column_roles_first_last_counterparty():
    result = party_resolver.column_roles(
        ["First Name", "Last Name", "counterparty"],
        [["Ann", "Lee", "X"]],
    )
    assert dict(result) == {"email": None, "name": None, "first": 0, "last": 1, "org": 2}


def test_column_roles_no_matches():
    result = party_resolver.column_roles(
        ["first_name", "surname", "e_mail"],
        [["Ann", "Lee", "a@x"]],
    )
    assert dict(result) == {"email": None, "name": None, "first": None, "last": None, "org": None}