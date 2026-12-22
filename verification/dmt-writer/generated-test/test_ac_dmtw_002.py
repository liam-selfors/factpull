# hotdocs-criterion: sha256:b0ae7ee713d110fd33ed594450401d5a17ce07951fffca7ab1c548444d1803d0
"""AC-DMTW-002: profile_document returns the documented profile for duckdb
and postgres, never copying the password out of postgres_url."""

import dmt_writer


PASSWORD_TEMPLATE = (
    r"{{ env_var('FACTPULL_PG_PASSWORD', '')"
    r".encode('unicode_escape').decode()"
    r".replace('\x22', '\x5cx22') }}"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_password_template_constant_text():
    # Sanity check on the test's own copy of the template text.
    assert PASSWORD_TEMPLATE == (
        "{{ env_var('FACTPULL_PG_PASSWORD', '').encode('unicode_escape')"
        ".decode().replace('\\x22', '\\x5cx22') }}"
    )


def test_profile_document_duckdb():
    result = dmt_writer.profile_document("duckdb", "/w/factpull.duckdb", "")
    assert result == {
        "factpull": {
            "target": "dev",
            "outputs": {
                "dev": {
                    "type": "duckdb",
                    "path": "/w/factpull.duckdb",
                    "schema": "main",
                }
            },
        }
    }


def test_profile_document_postgres_never_copies_password():
    secret = "hunter" + "2"
    postgres_url = "postgresql://app:" + secret + "@db.internal/crm"

    result = dmt_writer.profile_document("postgres", "/w/factpull.duckdb", postgres_url)

    factpull = field(result, "factpull")
    assert field(factpull, "target") == "dev"
    outputs = field(factpull, "outputs")
    dev = field(outputs, "dev")

    assert dev == {
        "type": "postgres",
        "host": "db.internal",
        "port": 5432,
        "user": "app",
        "password": PASSWORD_TEMPLATE,
        "dbname": "crm",
        "schema": "public",
    }
    assert isinstance(field(dev, "port"), int)

    assert secret not in str(result)