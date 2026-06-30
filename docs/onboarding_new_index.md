# Onboarding a New Index

Step-by-step guide to add a new OpenSearch index to the VARS smoke test framework.

---

## Step 1: Create the Index Schema

```bash
cp config/index_schemas/_template.yaml config/index_schemas/<your_index_name>.yaml
```

Edit the new file and fill in:

| Field | Required | Description |
|-------|----------|-------------|
| `index_name` | Yes | OpenSearch index name (e.g., `cases_synopsis_paras_2026-06-01`) |
| `alias` | No | Production alias (e.g., `cases_synopsis_paras_v2`). Used as fallback if index_name not set. |
| `required_fields` | Yes | Map of field name to `{type, dimension?, space_type?}`. Must include at least one text field and one knn_vector field. |
| `metadata_fields` | Yes | List of field names validated by tests 21-26 |
| `hnsw` | Yes | `{m: 16, ef_construction: 256}` — must match the index settings |
| `languages` | Yes | Map of ISO code to `{analyzer: ...}` (e.g., `en: {analyzer: standard}`) |
| `embedding_model` | Yes | `{context_window: 512, tokenizer: cl100k_base}` |
| `expected_language_distribution` | No | `{en: 0.85, fr: 0.15}` — enables test 07 (language distribution) |
| `filter_validations` | No | Term/range filter configs for tests 24-25 |

### Example (minimal)

```yaml
index_name: "my_new_index_2026-06-15"
alias: "my_new_index_v1"
required_fields:
  passage_text:
    type: text
  passage_embedding:
    type: knn_vector
    dimension: 768
    space_type: l2
  doc_guid:
    type: keyword
  source_doc_id:
    type: keyword
  lang:
    type: keyword
metadata_fields:
  - source_doc_id
  - lang
  - doc_guid
hnsw:
  m: 16
  ef_construction: 256
languages:
  en:
    analyzer: standard
embedding_model:
  context_window: 512
  tokenizer: cl100k_base
```

---

## Step 2: (Optional) Create Golden Queries

Golden queries enable tests 17-18 (semantic recall and MRR per language). Without them, these tests skip.

Create `config/golden_queries/<lang_code>.yaml`:

```yaml
queries:
  - text: "What is the test for negligence?"
    expected_doc_ids:
      - "doc_guid_1"
      - "doc_guid_2"
    filters: {}
  - text: "breach of contract remedies"
    expected_doc_ids:
      - "doc_guid_3"
```

For cross-lingual tests (test 18), create `config/golden_queries/cross_lingual.yaml`:

```yaml
queries:
  - text: "What is negligence?"
    source_lang: en
    target_lang: fr
    expected_doc_ids:
      - "french_doc_guid_1"
```

---

## Step 3: Run the Tests

### Minimal run (no manifest, no embeddings)

```bash
pytest tests/index/ \
  --index-name=my_new_index \
  --environment=qa \
  --os-index=my_new_index_2026-06-15
```

**Tests that will run:** 01-04 (structure), 07 (language distribution), 14 (no HTML artifacts), 19 (timeout resilience), 20 (language codes), 21-23 (metadata), 28 (malformed queries).

**Tests that will skip:** 05-06, 08 (require manifest), 09-11 (require embedding client), 12-13, 15-16 (require manifest), 17-18 (require golden queries), 24-26 (require filter_validations or embedding client), 27 (require embedding client).

### Full run (with manifest + embedding client)

```bash
pytest tests/index/ \
  --index-name=my_new_index \
  --environment=qa \
  --os-index=my_new_index_2026-06-15 \
  --manifest-path=s3://bucket/path/to/manifest.jsonl
```

The embedding client is enabled automatically when `sagemaker.endpoint_name` is configured in `config/settings.yaml`.

---

## Step 4: Review the Report

After the run, find the HTML report at:

```
reports/latest_report.html
```

Open it in a browser. Failed tests show inline error messages. Skipped tests show the reason (missing config/dependency).

---

## What Each Test Validates

| Tests | What They Check | Dependencies |
|-------|----------------|--------------|
| 01-04 | Index mapping, field types, HNSW params, analyzers | Schema only |
| 05-08 | Document counts, per-source counts, language distribution | Manifest (05-06, 08) |
| 09-11 | Embedding vectors: dimension, normalization, self-recall | Embedding client |
| 12-16 | Passage content: non-empty, length, no HTML, round-trip | Manifest (12, 15), sampled chunks |
| 17-18 | Semantic recall/MRR per language, cross-lingual | Golden queries |
| 19-20 | Query resilience, language code consistency | None |
| 21-26 | Metadata fields populated, filters work | Schema, filter_validations (24-25) |
| 27-28 | Hybrid search recall, malformed query handling | Embedding client (27) |

---

## Troubleshooting

**"No index schema found"** — Check that the filename matches `--index-name` exactly: `config/index_schemas/<index-name>.yaml`.

**All tests skip** — Verify OpenSearch is reachable. If running outside AWS VPC, set up an SSH tunnel or use `OPENSEARCH_HOST`/`OPENSEARCH_USER`/`OPENSEARCH_PASSWORD` environment variables.

**Embedding tests skip** — Set `sagemaker.endpoint_name` in `config/settings.yaml` for your environment.

**Count tests fail with large tolerance** — Adjust `defaults.thresholds.count_tolerance` in `config/settings.yaml` (default: 0.999).
