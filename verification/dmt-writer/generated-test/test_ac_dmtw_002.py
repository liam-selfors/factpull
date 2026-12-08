# hotdocs-criterion: sha256:66ee0bc9a93527034bf2ce0f8122952e1eab2e154ec759e0035379883490b5d4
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
    result = dmt_writer.profile_document(
        "postgres", "/w/factpull.duckdb", "postgresql://app:hunter2@db.internal/crm"
    )
    factpull = field(result, "factpull")
    assert field(factpull, "target") == "dev"
    outputs = field(factpull, "outputs")
    dev = field(outputs, "dev")
    expected = {
        "type": "postgres",
        "host": "db.internal",
        "port": 5432,
        "user": "app",
        "password": "{{ env_var('FACTPULL_PG_PASSWORD', '') }}",
        "dbname": "crm",
        "schema": "public",
    }
    assert dev == expected
    assert "hunter2" not in str(result)