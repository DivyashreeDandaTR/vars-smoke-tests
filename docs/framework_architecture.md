# Framework Architecture Guide

Reference for teams adopting the VARS smoke test framework or extending it for new projects.

---

## 1. Layer Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Test Suites (pytest)                  │
│  tests/infra/  tests/index/  tests/data_integrity/      │
│  tests/orchestrator/  tests/nice_to_have/               │
├─────────────────────────────────────────────────────────┤
│                    Fixtures (conftest.py)                │
│  session-scoped: settings, aws_client, os_client,       │
│  config, manifest, sampled_chunks, embedding_client     │
├─────────────────────────────────────────────────────────┤
│                    Core Modules                          │
│  config.py  │  sampling.py  │  manifest.py  │ reporting │
├─────────────────────────────────────────────────────────┤
│                    Clients                               │
│  OpenSearchClient  │  AWSClient  │  EmbeddingClient     │
├─────────────────────────────────────────────────────────┤
│                    Configuration (YAML)                  │
│  settings.yaml  │  index_schemas/*.yaml  │  workflow_*  │
└─────────────────────────────────────────────────────────┘
```

---

## 2. Configuration Layer

### settings.yaml

Environment-specific settings keyed by environment name (`qa`, `prod`). Loaded by `load_settings(environment)` in `src/vars_smoke/config.py`.

```
environments:
  qa:
    opensearch: {secret_manager_name, host, port, use_ssl, verify_certs}
    aws: {region, s3_temp_bucket, s3_output_bucket}
    sagemaker: {embedder_model, vector_model, endpoint_name}
    emr: {ami_lambda_name, bootstrap, code, iam, subnets, sagemaker_models, ecr_images, metadata_paths, lambdas}
    orchestrator: {novus_endpoint, step_functions}
  prod: ...
defaults:
  sampling: {random_sample_size, self_recall_sample_size, round_trip_sample_size}
  thresholds: {count_tolerance, self_recall_floor, per_language_recall_floor, ...}
  nice_to_have: {instance_types, sagemaker_quota_code, ...}
```

### Index Schemas (`config/index_schemas/*.yaml`)

One file per index. Defines the expected structure for validation. `SmokeTestConfig` merges this with environment settings.

### Workflow Schemas (`config/workflow_schemas/*.yaml`)

One file per workflow run. Provides S3 paths and OpenSearch details for B-suite data integrity tests.

---

## 3. Client Layer

### OpenSearchClient (`src/vars_smoke/clients/opensearch_client.py`)

Wraps `opensearch-py`. Factory method `from_config(config)` retrieves credentials from AWS Secrets Manager automatically.

| Method | Purpose |
|--------|---------|
| `get_mapping(index)` | Index field types and analyzers |
| `get_settings(index)` | HNSW params, kNN enabled |
| `count(index, body=None)` | Document count with optional query |
| `search(index, body, size)` | Full search with aggregations |
| `knn_search(index, field, vector, k, filters)` | k-NN vector search |
| `sample_random_chunks(index, n)` | Random document sampling |
| `sample_per_language(index, languages, n_per_lang)` | Stratified sampling |
| `terms_aggregation(index, field)` | Term bucket aggregation |
| `scroll_all_field_values(index, field)` | Full field extraction |

### AWSClient (`src/vars_smoke/clients/aws_client.py`)

Thin wrappers around boto3 clients. Initialized with a single region; creates clients for S3, Lambda, SageMaker, IAM, ECR, EC2, Secrets Manager, Step Functions.

### EmbeddingClient (`src/vars_smoke/clients/embedding_client.py`)

Calls SageMaker endpoints for text embedding. Methods: `embed(text)`, `embed_batch(texts)`.

---

## 4. Fixture Layer (`tests/conftest.py`)

All fixtures are **session-scoped** (created once per test run). Organized in two tiers:

### Environment-Level (no `--index-name` required)

```
settings ──┬── aws_client
            ├── emr_settings (skips if no 'emr' section)
            ├── orchestrator_settings (skips if no 'orchestrator' section)
            └── nice_to_have_settings (from defaults.nice_to_have)

workflow_config (from --workflow-config CLI arg)
```

### Index-Level (requires `--index-name`)

```
config ──┬── os_client ──┬── os_index
         │               ├── sampled_chunks (500 random docs)
         │               └── sampled_chunks_per_language
         ├── manifest ──── require_manifest (skips if not provided)
         └── embedding_client ──── require_embedding_client (skips if not configured)
```

### Skip Pattern

Fixtures use `pytest.skip()` to gracefully skip tests when optional dependencies are unavailable. Tests never crash due to missing config — they skip with a clear message.

---

## 5. Test Suite Organization

### Markers

| Marker | Meaning | Usage |
|--------|---------|-------|
| `must_have` | Blocking — should fail the pipeline | A1-A12, B1-B7, C1-C4, most index tests |
| `nice_to_have` | Non-blocking — observability only | D1-G7 |
| `infra` | Infrastructure pre-flight | A1-A12 |
| `index` | Index validation | Tests 01-28 |
| `requires_manifest` | Needs `--manifest-path` | Tests 05, 06, 12, 15, 23 |
| `requires_embedding_client` | Needs SageMaker endpoint | Tests 10, 11, 26 |

### CLI Options

| Option | Default | Purpose |
|--------|---------|---------|
| `--index-name` | None | Selects index schema YAML |
| `--environment` | `qa` | Environment (qa/prod) |
| `--os-index` | From schema | Override OpenSearch index name |
| `--manifest-path` | None | Chunker manifest (local or s3://) |
| `--workflow-config` | None | Workflow run YAML for B-suite |
| `--no-html-report` | False | Disable HTML report |

### Running Specific Suites

```bash
# Infrastructure pre-flight only
pytest tests/infra/ --environment=qa

# Index validation for a specific index
pytest tests/index/ --index-name=cases_opinion --environment=qa --os-index=<index>

# Data integrity after a workflow run
pytest tests/data_integrity/ --workflow-config=config/workflow_schemas/run.yaml

# Orchestrator checks
pytest tests/orchestrator/ --environment=qa

# Nice-to-have only
pytest tests/nice_to_have/ --environment=qa

# Only blocking tests
pytest -m must_have --environment=qa --index-name=<name> --os-index=<index>
```

---

## 6. Reporting

The framework generates HTML reports automatically via `src/vars_smoke/reporting.py`.

- **Location:** `reports/<timestamp>_report.html`
- **Latest symlink:** `reports/latest_report.html`
- **Content:** Per-suite statistics, pass/fail/skip counts, inline failure messages, timing
- **Disable:** `--no-html-report`

The `TEST_REGISTRY` in `reporting.py` maps test IDs to metadata (description, suite, severity) for rich report output.

---

## 7. How to Add a New Test Suite

1. Create `tests/<suite_name>/` directory with `__init__.py`
2. Create `tests/<suite_name>/test_<name>.py`
3. Apply markers: `pytestmark = [pytest.mark.must_have]` or `nice_to_have`
4. Use existing fixtures from `tests/conftest.py` — add new fixtures there if needed
5. Register markers in `pyproject.toml` under `[tool.pytest.ini_options]`
6. Add test entries to `TEST_REGISTRY` in `src/vars_smoke/reporting.py`

### Test Pattern

```python
"""Module docstring."""
from __future__ import annotations

import pytest

from vars_smoke.clients.aws_client import AWSClient

pytestmark = [pytest.mark.must_have]


def test_xx_descriptive_name(aws_client: AWSClient, settings: dict) -> None:
    """What this test validates."""
    value = settings.get("section", {}).get("key", "")
    if not value:
        pytest.skip("section.key not configured in settings.yaml")

    # Test logic
    errors = []
    # ... collect errors ...
    assert not errors, "Failure description:\n" + "\n".join(errors)
```

---

## 8. How to Add a New Client

1. Create `src/vars_smoke/clients/<name>_client.py`
2. Follow the pattern: constructor takes config params, methods wrap API calls, return raw dicts
3. Add a factory method `from_config(config)` if it needs `SmokeTestConfig`
4. Add a session-scoped fixture in `tests/conftest.py`
5. Add a `require_<name>_client` gating fixture if the client is optional

---

## 9. Adapting for a New Project

To use this framework for a different OpenSearch index project:

1. **Fork/copy** the repository
2. **Create index schemas** in `config/index_schemas/` for your indexes
3. **Update `config/settings.yaml`** with your environment-specific AWS settings
4. **Create golden queries** if you want semantic recall testing
5. **Run tests** with `--index-name=<your_index>` — the framework does the rest

The framework is config-driven by design: zero code changes are needed to validate a new index. Just add a YAML file and run.
