# VARS Smoke Test Framework

OpenSearch RAG Index & AALP Workflow smoke test automation for Thomson Reuters Westlaw.

## Setup

```bash
pip install -e .
```

## Usage

```bash
# Run all index tests against an index
pytest tests/index/ --index-name=canada_french --environment=qa --os-index=<actual_index_name>

# Run only index structure tests (no manifest needed)
pytest tests/index/test_01_index_structure.py --index-name=canada_french --environment=qa --os-index=<index>

# Run with manifest for count/content checks
pytest tests/index/ --index-name=canada_french --environment=qa --os-index=<index> --manifest-path=/path/to/manifest.jsonl

# Run only must-have tests
pytest -m must_have --index-name=canada_french --environment=qa --os-index=<index>

# Generate HTML report
pytest tests/index/ --index-name=canada_french --environment=qa --os-index=<index> --html=reports/run.html --self-contained-html
```

## Environment Variables

| Variable | Description |
|---|---|
| `OPENSEARCH_HOST` | OpenSearch cluster hostname |
| `OPENSEARCH_PORT` | OpenSearch port (default 443) |
| `OPENSEARCH_USER` | Basic auth username |
| `OPENSEARCH_PASSWORD` | Basic auth password |

If user/password are not set, credentials are retrieved from AWS Secrets Manager.

## Test Categories

| Category | Tests | File |
|---|---|---|
| Index Structure | 1-4 | `tests/index/test_01_index_structure.py` |
| Count Check | 5-8 | `tests/index/test_02_count_check.py` |
| Embedding Field | 9-11 | `tests/index/test_03_embedding_field.py` |
| Passage Content | 12-16 | `tests/index/test_04_passage_content.py` |
| Semantic Language | 17-20 | `tests/index/test_05_semantic_language.py` |
| Metadata Fields | 21-26 | `tests/index/test_06_metadata_fields.py` |
| Hybrid Resilience | 27-28 | `tests/index/test_07_hybrid_resilience.py` |
| Infra Pre-Flight | A1-A12 | `tests/infra/test_preflight.py` (stubs) |
| Data Integrity | B1-B7 | `tests/data_integrity/test_data_integrity.py` (stubs) |
| Orchestrator | C1-C4 | `tests/orchestrator/test_orchestrator.py` (stubs) |
| Nice to Have | D1-G7 | `tests/nice_to_have/test_nice_to_have.py` (stubs) |

## Adding a New Index

1. Copy `config/index_schemas/_template.yaml` to `config/index_schemas/<name>.yaml`
2. Fill in required fields, languages, HNSW params, and thresholds
3. Run: `pytest tests/index/ --index-name=<name> --environment=qa --os-index=<actual_index>`
