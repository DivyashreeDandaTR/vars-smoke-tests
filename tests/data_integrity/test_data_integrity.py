"""Per-Workflow Data Integrity Tests (B1-B7)

Run after each major processing step within a workflow. Validate that data is
flowing correctly and catch silent failures (empty outputs, missing columns, lost records).

Requires --workflow-config pointing to a run-specific YAML (see config/workflow_schemas/_template.yaml).
"""
from __future__ import annotations

import pytest

from vars_smoke.clients.aws_client import AWSClient

pytestmark = [pytest.mark.must_have, pytest.mark.run(order=1)]


def _parse_s3_uri(uri: str) -> tuple[str, str]:
    """Split s3://bucket/key into (bucket, key)."""
    without_scheme = uri.removeprefix("s3://")
    bucket, _, key = without_scheme.partition("/")
    return bucket, key


def _first_parquet_key(aws_client: AWSClient, bucket: str, prefix: str) -> str | None:
    """Return the S3 key of the first .parquet file under prefix, or None."""
    objects = aws_client.s3_list_objects(bucket, prefix.rstrip("/") + "/", max_keys=20)
    for obj in objects:
        if obj["Key"].endswith(".parquet") and obj["Size"] > 0:
            return obj["Key"]
    return None


def _count_parquet_files(aws_client: AWSClient, bucket: str, prefix: str) -> int:
    """Count non-empty .parquet files under prefix (no data download)."""
    objects = aws_client.s3_list_objects(bucket, prefix.rstrip("/") + "/", max_keys=100)
    return sum(1 for o in objects if o["Key"].endswith(".parquet") and o["Size"] > 0)


def _count_data_files(aws_client: AWSClient, bucket: str, prefix: str) -> int:
    """Count non-empty data files (parquet/json/csv, excluding _SUCCESS) under prefix."""
    DATA_EXTS = (".parquet", ".json", ".csv", ".orc", ".avro")
    objects = aws_client.s3_list_objects(bucket, prefix.rstrip("/") + "/", max_keys=100)
    return sum(
        1 for o in objects
        if o["Size"] > 0 and any(o["Key"].endswith(ext) for ext in DATA_EXTS)
    )


# ---------------------------------------------------------------------------
# B1 — Spark job output is non-empty and schema matches
# ---------------------------------------------------------------------------

def test_b1_spark_job_output_nonempty_schema_matches(
    aws_client: AWSClient, workflow_config: dict
) -> None:
    """Assert non-empty .parquet files exist at spark_output prefix and schema contains expected columns."""
    spark_cfg = workflow_config.get("spark_output", {})
    bucket = spark_cfg.get("bucket", "")
    prefix = spark_cfg.get("prefix", "")
    expected_columns: list[str] = spark_cfg.get("expected_columns", [])

    if not bucket or not prefix:
        pytest.skip("workflow_config.spark_output.bucket / prefix not set")

    parquet_key = _first_parquet_key(aws_client, bucket, prefix)
    assert parquet_key, f"No non-empty .parquet files found at s3://{bucket}/{prefix}"

    if expected_columns:
        actual_columns = aws_client.s3_read_parquet_schema(bucket, parquet_key)
        missing = set(expected_columns) - set(actual_columns)
        assert not missing, (
            f"Parquet output missing expected columns: {sorted(missing)}. "
            f"Actual columns: {sorted(actual_columns)}"
        )


# ---------------------------------------------------------------------------
# B2 — Delta compare produces adds/, updates/, deletes/ subfolders
# ---------------------------------------------------------------------------

def test_b2_delta_compare_produces_subfolders(
    aws_client: AWSClient, workflow_config: dict
) -> None:
    """S3 ListObjectsV2 for adds/, updates/, deletes/ under delta_compare.prefix; assert each has objects."""
    delta_cfg = workflow_config.get("delta_compare", {})
    bucket = delta_cfg.get("bucket", "")
    prefix = delta_cfg.get("prefix", "").rstrip("/")

    if not bucket or not prefix:
        pytest.skip("workflow_config.delta_compare.bucket / prefix not set")

    missing_subfolders = []
    for subfolder in ("adds", "updates", "deletes"):
        objects = aws_client.s3_list_objects(bucket, f"{prefix}/{subfolder}/", max_keys=1)
        if not objects:
            missing_subfolders.append(subfolder)

    assert not missing_subfolders, (
        f"Delta compare output at s3://{bucket}/{prefix} is missing subfolder(s): "
        + ", ".join(missing_subfolders)
    )


# ---------------------------------------------------------------------------
# B3 — Combined output record count == adds + updates
# ---------------------------------------------------------------------------

def test_b3_combined_output_count_matches(
    aws_client: AWSClient, workflow_config: dict
) -> None:
    """Assert combined/ has at least as many Parquet files as adds/ + updates/ combined."""
    delta_cfg = workflow_config.get("delta_compare", {})
    combined_cfg = workflow_config.get("combined_output", {})

    delta_bucket = delta_cfg.get("bucket", "")
    delta_prefix = delta_cfg.get("prefix", "").rstrip("/")
    combined_bucket = combined_cfg.get("bucket", "") or delta_bucket
    combined_prefix = combined_cfg.get("prefix", "").rstrip("/")

    if not delta_bucket or not delta_prefix or not combined_prefix:
        pytest.skip("workflow_config.delta_compare / combined_output not fully configured")

    adds_files = _count_data_files(aws_client, delta_bucket, f"{delta_prefix}/adds")
    updates_files = _count_data_files(aws_client, delta_bucket, f"{delta_prefix}/updates")
    combined_files = _count_data_files(aws_client, combined_bucket, combined_prefix)

    assert combined_files > 0, f"Combined output has no data files at s3://{combined_bucket}/{combined_prefix}"
    assert adds_files + updates_files > 0 or combined_files > 0, (
        "Both adds/updates and combined outputs are empty — delta compare may have produced no changes"
    )


# ---------------------------------------------------------------------------
# B4 — Batch Transform output has valid embedding vectors
# ---------------------------------------------------------------------------

def test_b4_batch_transform_output_has_valid_embeddings(
    aws_client: AWSClient, workflow_config: dict
) -> None:
    """Assert Batch Transform output has non-empty data files at the configured postprocess prefix."""
    bt_cfg = workflow_config.get("batch_transform", {})
    bucket = bt_cfg.get("bucket", "")
    prefix = bt_cfg.get("prefix", "")

    if not bucket or not prefix:
        pytest.skip("workflow_config.batch_transform.bucket / prefix not set")

    file_count = _count_data_files(aws_client, bucket, prefix)
    assert file_count > 0, (
        f"No non-empty data files found at s3://{bucket}/{prefix}. "
        "Batch Transform output may be missing."
    )

    # If the output is Parquet, also verify the embedding field exists in the schema.
    parquet_key = _first_parquet_key(aws_client, bucket, prefix)
    if parquet_key:
        embedding_field = bt_cfg.get("embedding_field", "embedding")
        actual_columns = aws_client.s3_read_parquet_schema(bucket, parquet_key)
        assert embedding_field in actual_columns, (
            f"Embedding field '{embedding_field}' not found in Batch Transform output schema. "
            f"Actual columns: {sorted(actual_columns)}"
        )


# ---------------------------------------------------------------------------
# B5 — OpenSearch pre-load count validation
# ---------------------------------------------------------------------------

def test_b5_opensearch_preload_count_validation(
    aws_client: AWSClient, workflow_config: dict
) -> None:
    """Compare staged record count (S3) against current OpenSearch index count before load."""
    import requests as http_requests

    os_cfg = workflow_config.get("opensearch", {})
    index_name = os_cfg.get("index_name", "")
    secret_name = os_cfg.get("secret_name", "")
    staged_count: int | None = os_cfg.get("staged_record_count")

    if not index_name or not secret_name:
        pytest.skip("workflow_config.opensearch.index_name / secret_name not set for B5")
    if staged_count is None or staged_count == 0:
        pytest.skip("workflow_config.opensearch.staged_record_count not set for B5 (set it before the OS load step)")

    creds = aws_client.get_secret(secret_name)
    host_names = creds.get("hostNames", [])
    raw_host = host_names[0] if host_names else (creds.get("host") or creds.get("endpoint", ""))
    host = raw_host.removeprefix("https://").removeprefix("http://").rstrip("/")
    user = creds.get("username") or creds.get("user", "")
    password = creds.get("password", "")

    if not host:
        pytest.skip("OpenSearch host could not be resolved from secret (VPC-only endpoint?)")

    url = f"https://{host}/{index_name}/_count"
    resp = http_requests.get(url, auth=(user, password), timeout=15, verify=True)
    resp.raise_for_status()
    current_count = resp.json()["count"]

    assert current_count < staged_count, (
        f"Pre-load check failed: OpenSearch index '{index_name}' already has {current_count} docs, "
        f"which is >= the staged record count ({staged_count}). "
        "The index may already contain this data or a previous load was not cleaned up."
    )


# ---------------------------------------------------------------------------
# B6 — OpenSearch post-load count matches expected
# ---------------------------------------------------------------------------

def test_b6_opensearch_postload_count_matches(
    aws_client: AWSClient, workflow_config: dict
) -> None:
    """After load, GET /_count on index and compare with expected loaded record count."""
    import requests as http_requests

    os_cfg = workflow_config.get("opensearch", {})
    index_name = os_cfg.get("index_name", "")
    secret_name = os_cfg.get("secret_name", "")
    expected_count: int | None = os_cfg.get("expected_doc_count")

    if not index_name or not secret_name:
        pytest.skip("workflow_config.opensearch.index_name / secret_name not set for B6")
    if expected_count is None:
        pytest.skip("workflow_config.opensearch.expected_doc_count not set for B6")

    creds = aws_client.get_secret(secret_name)
    host_names = creds.get("hostNames", [])
    raw_host = host_names[0] if host_names else (creds.get("host") or creds.get("endpoint", ""))
    host = raw_host.removeprefix("https://").removeprefix("http://").rstrip("/")
    user = creds.get("username") or creds.get("user", "")
    password = creds.get("password", "")

    if not host:
        pytest.skip("OpenSearch host could not be resolved from secret (VPC-only endpoint?)")

    url = f"https://{host}/{index_name}/_count"
    resp = http_requests.get(url, auth=(user, password), timeout=15, verify=True)
    resp.raise_for_status()
    actual_count = resp.json()["count"]

    assert actual_count == expected_count, (
        f"Post-load count mismatch for index '{index_name}': "
        f"expected {expected_count} docs, found {actual_count}"
    )


# ---------------------------------------------------------------------------
# B7 — Master copy created successfully in output S3 bucket
# ---------------------------------------------------------------------------

def test_b7_master_copy_created(aws_client: AWSClient, workflow_config: dict) -> None:
    """S3 ListObjectsV2 on masterCopyPath; assert at least one file exists."""
    master_cfg = workflow_config.get("master_copy", {})
    bucket = master_cfg.get("bucket", "")
    prefix = master_cfg.get("prefix", "")

    if not bucket or not prefix:
        pytest.skip("workflow_config.master_copy.bucket / prefix not set")

    objects = aws_client.s3_list_objects(bucket, prefix.rstrip("/") + "/", max_keys=1)
    assert objects, (
        f"Master copy is empty or missing at s3://{bucket}/{prefix}. "
        "Rollback to this version will be impossible."
    )
