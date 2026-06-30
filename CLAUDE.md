# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

VARS Smoke Test Framework — validates OpenSearch RAG indexes and AALP workflows for Thomson Reuters Westlaw. Tests run against live OpenSearch clusters and verify index structure, document counts, embeddings, passage content, metadata, and semantic search behavior.

## Commands

```bash
# Install (editable)
pip install -e .

# Run all index tests
pytest tests/index/ --index-name=canada_french --environment=qa --os-index=<index_name>

# Run a single test file
pytest tests/index/test_01_index_structure.py --index-name=canada_french --environment=qa --os-index=<index>

# Run only must-have (blocking) tests
pytest -m must_have --index-name=canada_french --environment=qa --os-index=<index>

# Run with manifest (needed for count/content checks)
pytest tests/index/ --index-name=canada_french --environment=qa --os-index=<index> --manifest-path=/path/to/manifest.jsonl

# Lint
ruff check src/ tests/
ruff format --check src/ tests/

# Type check
mypy src/
```

## Architecture

**Config-driven**: each index has a YAML schema in `config/index_schemas/` defining required fields, HNSW params, languages, and thresholds. Environment settings (OpenSearch host, AWS region, SageMaker endpoints) live in `config/settings.yaml` keyed by environment name (qa/prod). `SmokeTestConfig` in `src/vars_smoke/config.py` merges both into a single object used by all fixtures.

**Test suites** (70 tests total): organized by concern under `tests/`:
- `tests/infra/` — A-suite infrastructure pre-flight (A1-A12): 12 tests validating AWS dependencies before workflow execution.
- `tests/index/` — A-suite index validation (tests 01-28): 28 tests for structure, counts, embeddings, content, language, metadata, hybrid search.
- `tests/data_integrity/` — B-suite (B1-B7): 7 per-workflow data integrity tests. Requires `--workflow-config`.
- `tests/orchestrator/` — C-suite (C1-C4): 4 orchestrator workflow tests for Step Functions state machines.
- `tests/nice_to_have/` — D/E/F/G suites (D1-D5, E1-E4, F1-F3, G1-G7): 19 non-blocking observability tests covering performance, cross-workflow consistency, disaster recovery, and content validation.

**Fixtures** (`tests/conftest.py`): session-scoped. Two tiers — environment-level fixtures (settings, aws_client) work without `--index-name`; index-level fixtures (config, os_client, manifest, sampled_chunks) require it. The `require_manifest` and `require_embedding_client` fixtures skip tests gracefully when dependencies aren't provided.

**Clients** (`src/vars_smoke/clients/`): `OpenSearchClient` wraps opensearch-py, `EmbeddingClient` calls SageMaker, `AWSClient` handles Secrets Manager credential retrieval.

**Sampling** (`src/vars_smoke/sampling.py`): random and per-language sampling from the index, used by content and language tests.

## Adding a New Index

1. Copy `config/index_schemas/_template.yaml` to `config/index_schemas/<new_name>.yaml` and fill in fields/languages/thresholds.
2. (Optional) Create `config/golden_queries/<lang>.yaml` for each language — needed by tests 17-18 (semantic recall/MRR).
3. Run: `pytest tests/index/ --index-name=<new_name> --environment=qa --os-index=<opensearch_index>`

See `docs/onboarding_new_index.md` for a detailed walkthrough.

## Key Pytest Options

- `--index-name` — selects the index schema YAML (required for index tests)
- `--environment` — qa (default) or prod
- `--os-index` — overrides the index name from the schema
- `--manifest-path` — local file or s3:// URI for chunker manifest
- `--workflow-config` — YAML config for data integrity (B-suite) tests
- `--no-html-report` — disable auto-generated HTML report

## Environment Variables

`OPENSEARCH_HOST`, `OPENSEARCH_PORT`, `OPENSEARCH_USER`, `OPENSEARCH_PASSWORD` override config. If user/password unset, credentials come from AWS Secrets Manager.
