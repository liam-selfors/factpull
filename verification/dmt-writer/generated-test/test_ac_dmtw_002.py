# hotdocs-criterion: sha256:732766040060cb566ba21a842ba921a8b38041ae39bae7c5e78f32bfb31be3e2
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
    url = "postgresql://app:" + secret + "@db.internal/crm"
    result = dmt_writer.profile_document("postgres", "/w/factpull.duckdb", url)

    factpull = field(result, "factpull")
    assert field(factpull, "target") == "dev"
    outputs = field(factpull, "outputs")
    dev = field(outputs, "dev")
    assert dev == {
        "type": "postgres",
        "host": "db.internal",
        "port": 5432,
        "user": "app",
        "password": "{{ env_var('FACTPULL_PG_PASSWORD', '') }}",
        "dbname": "crm",
        "schema": "public",
    }
    assert secret not in str(result)