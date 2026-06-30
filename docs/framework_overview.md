# VARS Smoke Test Framework — Overview

## What Is It?

A pytest-based validation framework that tests OpenSearch RAG indexes and AALP workflows for Thomson Reuters Westlaw. It runs against live OpenSearch clusters and verifies index structure, document counts, embeddings, passage content, metadata, and semantic search behavior — all driven by YAML configuration with zero code changes needed per index.

---

## Architecture at a Glance

```
┌──────────────────────────────────────────────────────────────────┐
│                        Test Suites (pytest)                      │
│  A: Infra │ B: Data │ C: Orchestrator │ D-J: Index │ K: Nice    │
├──────────────────────────────────────────────────────────────────┤
│                     Fixtures (conftest.py)                        │
│  Session-scoped: settings, aws_client, os_client, config,        │
│  manifest, sampled_chunks, embedding_client                      │
├──────────────────────────────────────────────────────────────────┤
│                     Core Modules                                  │
│  config.py  │  sampling.py  │  manifest.py  │  reporting.py      │
├──────────────────────────────────────────────────────────────────┤
│                     Clients                                       │
│  OpenSearchClient  │  AWSClient  │  EmbeddingClient              │
├──────────────────────────────────────────────────────────────────┤
│                     Configuration (YAML)                          │
│  settings.yaml  │  index_schemas/*.yaml  │  golden_queries/      │
└──────────────────────────────────────────────────────────────────┘
```

**Config-driven design**: Each index has a YAML schema in `config/index_schemas/` defining required fields, HNSW parameters, languages, and thresholds. Environment settings (OpenSearch host, AWS region, SageMaker endpoints) live in `config/settings.yaml` keyed by environment (`qa`/`prod`). `SmokeTestConfig` merges both into a single object used by all fixtures.

---

## Test Suites — 76 Tests Total

### A-Suite: Infrastructure Pre-Flight (12 tests) — `tests/infra/`

Run **before** every workflow execution (~30 seconds). Validates AWS dependencies are ready.

| ID | Test | What It Validates |
|----|------|-------------------|
| A1 | Golden AMI Lambda | Invoke get-latest-golden-ami Lambda; assert valid `ami-*` ImageId |
| A2 | Bootstrap Scripts in S3 | HeadObject each bootstrap script; assert ContentLength > 0 |
| A3 | Spark JAR Exists | HeadObject for CodeObjectKey (Scala JAR) |
| A4 | Python Code Package | HeadObject for dependencies.zip, requirements.tar.gz, driver .py files |
| A5 | IAM Roles Assumable | GetRole + simulate RunJobFlow for both EMR roles |
| A6 | Private Subnet IPs | DescribeSubnets — each subnet has > 50 available IPs |
| A7 | SageMaker Models | DescribeModel for each configured model |
| A8 | ECR Images Pullable | DescribeImages for each configured ECR image |
| A9 | OpenSearch Reachable | Credentials from Secrets Manager; `/_cluster/health` returns green/yellow (USE1+USE2) |
| A10 | Metadata JSON Files | Read metadata.json from S3; required keys present |
| A11 | Read JSON Lambda | Invoke with test payload; no errorMessage |
| A12 | Activity Result Lambda | GetFunction — exists and is Active |

### B-Suite: Per-Workflow Data Integrity (7 tests) — `tests/data_integrity/`

Run **after** each major processing step. Validates data flows correctly between pipeline stages.

| ID | Test | What It Validates |
|----|------|-------------------|
| B1 | Spark Output | Non-empty Parquet files with expected schema columns |
| B2 | Delta Compare | adds/, updates/, deletes/ subfolders have objects |
| B3 | Combined Output | Combined count >= adds + updates |
| B4 | Batch Transform | Non-empty output with embedding field in schema |
| B5 | Pre-Load Count | Staged record count vs current OpenSearch index count |
| B6 | Post-Load Count | After load, `/_count` matches expected loaded records |
| B7 | Master Copy | At least one file exists at masterCopyPath for rollback |

### C-Suite: Orchestrator Workflows (4 tests) — `tests/orchestrator/`

Validates Step Functions state machines coordinate sub-workflows correctly.

| ID | Test | What It Validates |
|----|------|-------------------|
| C1 | Novus API | HTTP GET returns 200 with non-empty GUID list |
| C2 | Case-KeyCite Inputs | runDatetime and correlationId forwarded to child state machines |
| C3 | Statute Workflows | Passage and Metadata Step Functions exist, ACTIVE, ARNs configured |
| C4 | Regulation Workflows | Passage and Metadata Step Functions exist, ACTIVE, ARNs configured |

### Index Validation Tests (28 tests) — `tests/index/`

Core index quality checks, organized by concern:

#### Structure (Tests 01–04)
| ID | Test | What It Validates |
|----|------|-------------------|
| 01 | Required Fields | All schema fields exist in mapping with correct types |
| 02 | KNN Vector Config | Embedding field has correct dimension and similarity space |
| 03 | Language Analyzers | Every declared language has its analyzer on passage_text |
| 04 | HNSW Parameters | index.knn enabled, HNSW params match build profile |

#### Count Checks (Tests 05–08)
| ID | Test | What It Validates |
|----|------|-------------------|
| 05 | Total Count vs Manifest | `_count` equals manifest chunk sum within tolerance |
| 06 | Per-Source Chunk Count | Each source_doc_id chunk count matches manifest |
| 07 | Language Distribution | Aggregation by lang matches expected proportions (±5%) |
| 08 | No Duplicate Chunks | No chunk ID has doc_count > 1 |

#### Embedding Fields (Tests 09–11)
| ID | Test | What It Validates |
|----|------|-------------------|
| 09 | Vector Quality | 500 samples: correct dim, finite, non-zero L2 norm |
| 10 | Self-Recall | Re-embed 20 chunks, kNN returns self at rank 1 (≥95%) |
| 11 | Per-Language Self-Recall | Every language meets 95% self-recall floor |

#### Passage Content (Tests 12–16)
| ID | Test | What It Validates |
|----|------|-------------------|
| 12 | Content Coverage | Chunk text / source XML length between 0.95–1.10 |
| 13 | No XML Leakage | Regex on 500 samples finds no residual XML tags |
| 14 | Round-Trip Retrieval | 50 chunks: match_phrase returns self in top 3 (96% pass) |
| 15 | Citations Intact | Citation spans lie within a single chunk |
| 16 | Token Limit | No chunk exceeds embedding model context window |

#### Semantic / Language (Tests 17–20)
| ID | Test | What It Validates |
|----|------|-------------------|
| 17 | Golden Recall & MRR | Per-language recall ≥ 0.70, MRR ≥ 0.60 |
| 18 | Cross-Lingual Alignment | Query in lang A retrieves relevant doc in lang B (50%) |
| 19 | Language Detection | langdetect agrees with lang field (disagreement < 5%) |
| 20 | Analyzer Token Quality | _analyze produces meaningful multi-char tokens |

#### Metadata Fields (Tests 21–26)
| ID | Test | What It Validates |
|----|------|-------------------|
| 21 | Metadata Populated | Required metadata present on 100% of samples |
| 22 | Paragraph Monotonicity | paragraph_number strictly increasing within opinion |
| 23 | No Orphan Chunks | Every source_doc_id resolves in manifest |
| 24 | Term Filter Accuracy | Known term filter returns count within 1% of expected |
| 25 | Date Range Filter | Date range query returns expected count |
| 26 | ANN + Metadata Filter | Filtered ANN returns expected doc in top-k |

#### Hybrid Resilience (Tests 27–28)
| ID | Test | What It Validates |
|----|------|-------------------|
| 27 | Hybrid ≥ Components | Hybrid Recall@10 ≥ max(lexical, ANN) per language |
| 28 | Malformed Queries | Edge-case queries return valid response (no 5xx) |

### K-Suite: Nice-to-Have (25 tests) — `tests/nice_to_have/`

Non-blocking observability tests. Never fail the pipeline.

| Group | Tests | Focus |
|-------|-------|-------|
| D: Performance | D1–D5 | EC2 availability, SageMaker quota, S3 lifecycle, EMR cost, Spark partitions |
| E: Cross-Workflow | E1–E4 | Index ID consistency, bootstrap versions, correlationId propagation, S3 cleanup |
| F: Disaster Recovery | F1–F3 | Rollback artifacts, prior master copy, retry config |
| G: Content Validation | G1–G7 | PK uniqueness, embedding dims, null text, RAS buckets, LLM proxy, GCS, email config |

---

## Summary by Tier

| Tier | Suites | Test Count | Blocking? |
|------|--------|------------|-----------|
| **Must-Have** | A, B, C, Index (01–28) | 51 | Yes — fails pipeline |
| **Nice-to-Have** | D, E, F, G | 25 | No — observability only |
| **Total** | | **76** | |

---

## Supported Index Schemas

| Schema | Content Type | Languages |
|--------|-------------|-----------|
| `canada_french` | Canadian case law | FR (90%), EN (10%) |
| `cases_opinion` | Full case opinions | EN |
| `cases_synopsis` | Case synopses | EN |
| `cases_metadata` | Case metadata | EN |
| `statutes` | Statutory text | EN |
| `regulations` | Regulatory text | EN |
| `checkpoint_passage` | Tax checkpoint passages | EN |
| `checkpoint_1040_deskbook_2024_passage` | 1040 Deskbook 2024 | EN |
| `nz_au_judgment_dr_passage_v1` | NZ/AU judgments | EN |

---

## Key Design Principles

1. **Config-driven** — add a YAML file, run tests. Zero code changes per index.
2. **Triangulation** — manifest, index, and source corpus cross-validated.
3. **Self-recall as canary** — re-embedding detects model drift before production impact.
4. **Per-language partitioning** — every retrieval check broken down by language.
5. **Graceful degradation** — tests skip cleanly when optional dependencies (manifest, SageMaker) aren't provided.
6. **Multi-region** — USE1 + USE2 OpenSearch cluster validation.

---

## Configuration Checklist — Zero Skips

To run all 70 tests with no skips, every item below must be in place. Missing any one causes the dependent tests to skip gracefully.

### 1. CLI Arguments (always required)

| Flag | Purpose | Tests Affected |
|------|---------|----------------|
| `--index-name=<name>` | Selects index schema YAML | All index tests (01–28) |
| `--environment=qa\|prod` | Environment settings | All tests |
| `--os-index=<index>` | OpenSearch index name | All index tests |
| `--manifest-path=<s3://...>` | Chunker manifest JSONL | Tests 05, 06, 12, 15, 23 |
| `--workflow-config=<path>` | Workflow run YAML for B-suite | B1–B7, D5, F1, F2 |

### 2. settings.yaml — Required Sections

| Section | Keys Needed | Unlocks |
|---------|------------|---------|
| `opensearch.secret_manager_name` | USE1 secret name | A9, E1 |
| `opensearch.use2_secret_manager_name` | USE2 secret name | E1 |
| `sagemaker.endpoint_name` | Active SageMaker embedding endpoint | Tests 10, 11, 26, 27 |
| `emr.ami_lambda_name` | Golden AMI Lambda name | A1 |
| `emr.bootstrap.scripts` | List of S3 bootstrap script URIs | A2, E2 |
| `emr.code.bucket` + `jar_key` | Spark JAR location | A3 |
| `emr.code.bucket` + `python_package_prefix` | Python package location | A4 |
| `emr.iam.emr_role_name` + `ec2_instance_role_name` | IAM role names | A5 |
| `emr.subnets` | Private subnet IDs | A6 |
| `emr.sagemaker_models` | SageMaker model names | A7 |
| `emr.ecr_images` | ECR image URIs | A8 |
| `emr.metadata_paths` | S3 metadata.json paths | A10 |
| `emr.lambdas.read_json` | Read JSON Lambda name | A11 |
| `emr.lambdas.activity_result_sender` | Activity result Lambda name | A12, F3 |
| `orchestrator.novus_endpoint` | Novus API URL | C1 |
| `orchestrator.step_functions` | ARNs for case-keycite, statute, regulation | C2–C4, E3 |
| `aws.s3_temp_bucket` | Temp S3 bucket name | D3 |
| `defaults.nice_to_have.instance_types` | EMR instance type list | D1 |
| `defaults.nice_to_have.sagemaker_quota_code` | Service quota code | D2 |
| `defaults.nice_to_have.emr_hourly_rates` | EMR cost rates | D4 |
| `defaults.nice_to_have.s3_cleanup_lambda` | S3 cleanup Lambda name | E4 |
| `defaults.nice_to_have.ras_event_buckets` | RAS event bucket names | G4 |
| `defaults.nice_to_have.llm_proxy_endpoint` | LLM proxy endpoint URL | G5 |
| `defaults.nice_to_have.gcs_entitlement_endpoint` | GCS entitlement URL | G6 |
| `defaults.nice_to_have.report_recipients_keys` | Email recipient config keys | G7 |

### 3. Index Schema YAML (`config/index_schemas/<name>.yaml`)

| Section | What to Configure | Unlocks |
|---------|------------------|---------|
| `required_fields` with `embedding` (knn_vector) | dimension, space_type | Tests 02, 04, 09 |
| `required_fields` with `passage_text` (text) | | Tests 13, 14, 16–20, 27, 28 |
| `languages` with ≥2 entries + analyzers | e.g. `en: standard`, `fr: french` | Tests 03, 07, 19 |
| `metadata_fields` list | Field names to validate | Tests 21, 22 |
| `metadata_fields` includes `opinion_id` + `paragraph_number` | | Test 22 |
| `filter_validations.term_filter` | field, value, expected_count | Test 24 |
| `filter_validations.date_range_filter` | field, gte, lte, expected_count | Test 25 |
| `expected_language_distribution` | Per-language proportions summing to 1.0 | Test 07 |

### 4. Golden Queries (`config/golden_queries/<lang>.yaml`)

| File | Contents | Unlocks |
|------|----------|---------|
| `en.yaml` (or per-language) | List of `{query, expected_doc_guid}` pairs | Tests 17, 26, 27 |
| Cross-lingual pairs | Query in lang A, expected doc in lang B | Test 18 |

### 5. Workflow Config YAML (`config/workflow_schemas/<run>.yaml`)

| Section | Keys to Fill | Unlocks |
|---------|-------------|---------|
| `spark_output` | bucket, prefix, expected_columns | B1 |
| `delta_compare` | bucket, prefix | B2 |
| `combined_output` | bucket, prefix | B3 |
| `batch_transform` | bucket, prefix, embedding_field, embedding_dimension | B4 |
| `opensearch` | index_name, secret_name, staged_record_count | B5 |
| `opensearch.expected_doc_count` | Total expected docs after load | B6 |
| `master_copy` | bucket, prefix | B7, F1, F2 |
| `spark_shuffle_partitions` | Integer value | D5 |

### Inherent Skips (cannot be avoided for some indexes)

Some tests **will always skip** for certain indexes by design:

| Condition | Tests Skipped | Example |
|-----------|---------------|---------|
| Single-language index (EN only) | 03, 07, 18, 19 | `cases_opinion`, `statutes` |
| No `paragraph_number` field | 22 | `statutes`, `regulations`, `cases_headnotes` |
| Pipeline doesn't produce manifest | 05, 06, 12, 15, 23 | `cases_headnotes` |

---

## Quick Start

```bash
# Install
pip install -e .

# Full run with all dependencies (zero skips for multi-language index with manifest)
pytest tests/ \
  --index-name=<name> \
  --environment=qa \
  --os-index=<index> \
  --manifest-path=s3://<bucket>/<path>/manifest.jsonl \
  --workflow-config=config/workflow_schemas/<run>.yaml

# Run all index tests for an index
pytest tests/index/ --index-name=canada_french --environment=qa --os-index=<index_name>

# Run only must-have (blocking) tests
pytest -m must_have --index-name=canada_french --environment=qa --os-index=<index>

# Run with manifest for count/content checks
pytest tests/index/ --index-name=canada_french --environment=qa --os-index=<index> --manifest-path=/path/to/manifest.jsonl

# Run infrastructure pre-flight
pytest tests/infra/ --environment=qa

# Disable HTML report
pytest tests/ --no-html-report
```
