# VARS Smoke Tests — Next Steps

Current status: **20 passed, 3 skipped, 0 failed** across A/B/C suites on QA (2026-06-02).

---

## 1. Resolve skipped tests

### A8 — ECR images pullable
- Find the ECR repository names and image tags used by Batch Transform
- Populate `ecr_images` in `config/settings.yaml` (gitignored):
  ```yaml
  ecr_images:
    - repository: "<repo-name>"
      tag: "<image-tag>"
      registry_id: "<aws-account-id>"   # omit if same account
  ```

### B5 — Pre-load count guard
- This test is intentionally skipped when `staged_record_count: 0`
- Before the next OpenSearch load: query the Spark output row count and set it in the workflow schema:
  ```yaml
  opensearch:
    staged_record_count: <spark-output-row-count>
  ```
- Run B5 *before* triggering the OS load step; reset to 0 afterwards

### C1 — Novus API reachable
- The Novus endpoint URL is embedded in the JAR, not in the state machine definition
- Options:
  a. Check Lambda environment variables or SSM Parameter Store for the URL
  b. Extract from the JAR manifest / application config
  c. Leave as permanent skip if Novus is not reachable from the runner environment

---

## 2. Run the index test suite

Tests in `tests/index/` validate OpenSearch index structure, embeddings, metadata fields, and hybrid resilience.
These were not included in the main suite run. Run them with:

```powershell
.venv\Scripts\pytest.exe tests/index/ --environment=qa -v
```

Requires OpenSearch connectivity (VPC access or a jump host / AWS SSM port-forward).

---

## 3. Create workflow schemas for other run types

One workflow schema per run is needed to drive B1–B7. Create these after each workflow execution:

```powershell
# Copy the template and fill in the S3 paths from metadata.json
Copy-Item config\workflow_schemas\_template.yaml `
          config\workflow_schemas\<workflow>_<date>.yaml
```

Pending schemas:
- `persisted_opinions_indexes` (case-passage opinions)
- `persisted_footnotes_indexes`
- `persisted_headnotes_indexes`
- Statute passage workflow
- Regulation passage workflow

---

## 4. Populate prod environment config

`config/settings.yaml` prod section is mostly blank. Fill in:
- IAM role names (`emr_role_name`, `ec2_instance_role_name`)
- Subnet IDs
- SageMaker model names
- Step Functions ARNs (6 state machines)
- Lambda names
- S3 metadata paths
- ECR images

Then run the full suite against prod:

```powershell
.venv\Scripts\pytest.exe tests/infra/ tests/data_integrity/ tests/orchestrator/ `
    --environment=prod `
    --workflow-config=config/workflow_schemas/<workflow>_<date>.yaml -v
```

---

## 5. ~~Implement Phase 2 nice-to-have tests~~ DONE

All 19 nice-to-have tests (D1-D5, E1-E4, F1-F3, G1-G7) are **fully implemented** in `tests/nice_to_have/test_nice_to_have.py`. They skip gracefully when their config dependencies are missing — populate the `nice_to_have` section in `config/settings.yaml` to enable them.

| Group | Tests | Status |
|-------|-------|--------|
| D | D1-D5 | Implemented: EC2 instance types, SageMaker quota, S3 lifecycle, EMR cost, Spark partitions |
| E | E1-E4 | Implemented: OS index consistency, bootstrap versions, correlation ID, S3 cleanup |
| F | F1-F3 | Implemented: rollback artifacts, master copy integrity, GCS notification retry |
| G | G1-G7 | Implemented: PK uniqueness, embedding dims, null passage_text, RAS buckets, LLM proxy, GCS, report recipients |

---

## 6. CI integration

Consider wiring the suite into CI so it runs automatically after each EMR workflow completes:

- **Trigger**: Step Functions execution completion event → EventBridge rule → CodeBuild / GitHub Actions
- **Inputs**: Pass `--workflow-config` pointing to a schema generated from `metadata.json` at run time
- **Reporting**: `pytest --html=reports/report.html` already configured; ship to S3 or attach to the pipeline run
- **Gate**: Fail the pipeline if any A or B test fails (C/D/E/F/G are non-blocking)
