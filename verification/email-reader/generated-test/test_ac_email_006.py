# hotdocs-criterion: sha256:1dfab79ecf2d48eac178810b412b7a225113bcff72cb2c1bb37e8ef5316b15d8
import pytest

import email_reader


CASES = [
    (
        "Awesome\n--------------------------\nJeff Golden\nSent By Mark",
        "Awesome",
    ),
    (
        "Will do.\n\n -----Original Message-----\nFrom: \tKitchen, Louise\nSent:\tMonday",
        "Will do.",
    ),
    (
        "Sounds better.\n\nFred Sampaio\n05/26/2001 10:51 AM\n  To:\tRemi\ncc:\tOrlando",
        "Sounds better.",
    ),
]


@pytest.mark.parametrize(
    "body, expected",
    CASES,
    ids=["dash-rule-signature", "original-message-header", "notes-to-header"],
)
def test_ac_email_006_clean_body_cuts_reply_and_signature_markers(body, expected):
    result = email_reader.clean_body(body)
    assert isinstance(result, str)
    assert result == expected