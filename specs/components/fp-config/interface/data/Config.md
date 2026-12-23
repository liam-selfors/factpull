# `Config`, `SourcesConfig`, `Connection`, `ModelConfig`, `ExtractConfig`, `OutputConfig`

```json
{"workspace": "/w/acme",
 "sources": {"paths": ["/w/acme/sources"], "exclude": []},
 "connections": [{"name": "crm", "url": "duckdb:///data/crm.duckdb", "schemas": []}],
 "model": {"provider": "anthropic", "extract_model": "claude-sonnet-5-5",
           "schema_model": "claude-opus-5-5", "api_key_env": "ANTHROPIC_API_KEY"},
 "extract": {"chunk_chars": 6000, "overlap_chars": 400, "min_confidence": 0.5, "passes": 2},
 "output": {"project_dir": "/w/acme/model", "target": "duckdb",
            "duckdb_path": "/w/acme/factpull.duckdb", "postgres_url": "",
            "history": true}}
```

`workspace` is the absolute workspace path. Every path is absolute.
