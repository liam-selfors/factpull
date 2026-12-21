# hotdocs-criterion: sha256:5bf9031f213a114d47d1f704b147253485d8d94194ce13dfe95b287ec57814df
"""AC-DMTW-002: profile_document returns the documented profile dict for
duckdb and postgres, never copying a password from postgres_url."""

import dmt_writer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    secret = "hun" + "ter2"
    postgres_url = "postgresql://app:" + secret + "@db.internal/crm"
    result = dmt_writer.profile_document("postgres", "/w/factpull.duckdb", postgres_url)

    factpull = field(result, "factpull")
    assert field(factpull, "target") == "dev"
    outputs = field(factpull, "outputs")
    dev = field(outputs, "dev")

    expected_password = "{{ env_var(" + repr("FACTPULL_PG_PASSWORD") + ", '') }}"
    assert expected_password == "{{ env_var('FACTPULL_PG_PASSWORD', '') }}"

    assert dev == {
        "type": "postgres",
        "host": "db.internal",
        "port": 5432,
        "user": "app",
        "password": expected_password,
        "dbname": "crm",
        "schema": "public",
    }
    assert secret not in str(result)


def test_password_env_constant():
    assert dmt_writer.PASSWORD_ENV == "FACTPULL_PG_PASSWORD"