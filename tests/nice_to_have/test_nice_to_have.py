"""Nice to Have Smoke Tests (D1-G7)

Performance, cross-workflow consistency, disaster recovery, and content-specific validation.
Non-blocking — for observability and edge case detection.
"""
from __future__ import annotations

import logging
import re

import pytest
import requests as http_requests

from vars_smoke.clients.aws_client import AWSClient

pytestmark = [pytest.mark.nice_to_have, pytest.mark.run(order=10)]

logger = logging.getLogger(__name__)


# --- D: Performance & Resource Checks ---


def test_d1_ec2_instance_type_availability(
    aws_client: AWSClient, nice_to_have_settings: dict
) -> None:
    """ec2:DescribeInstanceTypeOfferings for configured EMR instance types."""
    instance_types = nice_to_have_settings.get("instance_types", [])
    if not instance_types:
        pytest.skip("nice_to_have.instance_types not configured in settings.yaml")

    offerings = aws_client.ec2_describe_instance_type_offerings(instance_types)
    available = {o["InstanceType"] for o in offerings}
    missing = set(instance_types) - available
    assert not missing, (
        f"EC2 instance type(s) not available in region: {sorted(missing)}. "
        f"Available: {sorted(available)}"
    )


def test_d2_sagemaker_service_quota(
    aws_client: AWSClient, nice_to_have_settings: dict
) -> None:
    """Verify enough ml.g4dn.xlarge capacity for max concurrent Batch Transform."""
    quota_code = nice_to_have_settings.get("sagemaker_quota_code", "")
    min_capacity = nice_to_have_settings.get("sagemaker_min_capacity", 70)
    if not quota_code:
        pytest.skip("nice_to_have.sagemaker_quota_code not configured in settings.yaml")

    try:
        resp = aws_client.service_quotas_get("sagemaker", quota_code)
    except Exception as exc:
        if "NoSuchResource" in type(exc).__name__ or "NoSuchResource" in str(exc):
            pytest.skip(
                f"SageMaker quota code '{quota_code}' not found in this account/region. "
                "Verify the quota code in nice_to_have.sagemaker_quota_code."
            )
        raise

    quota = resp["Quota"]
    value = quota.get("Value", 0)
    assert value >= min_capacity, (
        f"SageMaker quota '{quota.get('QuotaName', quota_code)}' is {value}, "
        f"below the required minimum of {min_capacity} for concurrent Batch Transform jobs"
    )


def test_d3_s3_bucket_lifecycle_policies(
    aws_client: AWSClient, settings: dict
) -> None:
    """s3:GetBucketLifecycleConfiguration on temp bucket; assert lifecycle rules exist."""
    temp_bucket = settings.get("aws", {}).get("s3_temp_bucket", "")
    if not temp_bucket:
        pytest.skip("aws.s3_temp_bucket not configured in settings.yaml")

    try:
        rules = aws_client.s3_get_bucket_lifecycle(temp_bucket)
    except Exception as exc:
        if "NoSuchLifecycleConfiguration" in str(exc):
            pytest.fail(
                f"Temp bucket '{temp_bucket}' has no lifecycle configuration. "
                "Stale intermediate data will accumulate over time."
            )
        raise

    enabled_rules = [r for r in rules if r.get("Status") == "Enabled"]
    assert enabled_rules, (
        f"Temp bucket '{temp_bucket}' has {len(rules)} lifecycle rule(s) but none are enabled"
    )


def test_d4_emr_cluster_cost_estimation(
    emr_settings: dict, nice_to_have_settings: dict
) -> None:
    """Estimate max hourly EMR cost from scaling config and log the result."""
    hourly_rates = nice_to_have_settings.get("emr_hourly_rates", {})
    if not hourly_rates:
        pytest.skip("nice_to_have.emr_hourly_rates not configured in settings.yaml")

    total_hourly = 0.0
    details = []
    for instance_type, rate in hourly_rates.items():
        count = 1
        cost = rate * count
        total_hourly += cost
        details.append(f"  {instance_type}: ${rate:.3f}/hr × {count} = ${cost:.3f}/hr")

    logger.info(
        "EMR cost estimate (per-instance rates, no scaling):\n%s\n  Total: $%.3f/hr",
        "\n".join(details),
        total_hourly,
    )


def test_d5_spark_shuffle_partition_validation(
    workflow_config: dict,
) -> None:
    """Compare configured spark.sql.shuffle.partitions with data size heuristic."""
    spark_cfg = workflow_config.get("spark_output", {})
    partitions = workflow_config.get("spark_shuffle_partitions")
    if partitions is None:
        pytest.skip("workflow_config.spark_shuffle_partitions not set")

    expected_columns = spark_cfg.get("expected_columns", [])
    col_count = len(expected_columns) if expected_columns else 10

    if partitions < 200 and col_count > 20:
        pytest.fail(
            f"spark.sql.shuffle.partitions={partitions} may be too low for a wide schema "
            f"({col_count} columns). Consider 2000+ for large datasets to avoid OOM."
        )


# --- E: Cross-Workflow Consistency ---


def test_e1_opensearch_index_identifier_consistency(settings: dict) -> None:
    """Compare QA and Prod OpenSearch secret names; flag unexpected divergence."""
    os_cfg = settings.get("opensearch", {})
    secret_use1 = os_cfg.get("secret_manager_name", "")
    secret_use2 = os_cfg.get("use2_secret_manager_name", "")

    if not secret_use1:
        pytest.skip("opensearch.secret_manager_name not configured")

    if not secret_use2:
        pytest.skip("opensearch.use2_secret_manager_name not configured — single-region setup")

    date_pattern = re.compile(r"\d{4}-\d{2}-\d{2}")
    use1_dates = date_pattern.findall(secret_use1)
    use2_dates = date_pattern.findall(secret_use2)

    if use1_dates and use2_dates and use1_dates != use2_dates:
        logger.warning(
            "OpenSearch secret names contain different date identifiers: "
            "USE1=%s, USE2=%s. Verify this is intentional.",
            use1_dates,
            use2_dates,
        )


def test_e2_bootstrap_script_version_consistency(emr_settings: dict) -> None:
    """Verify all bootstrap scripts use a consistent naming convention."""
    scripts = emr_settings.get("bootstrap", {}).get("scripts", [])
    if not scripts:
        pytest.skip("emr.bootstrap.scripts not configured in settings.yaml")

    versions = set()
    for script in scripts:
        match = re.search(r"emr-bootstrap-(v\d+(?:\.\d+)?)", script)
        if match:
            versions.add(match.group(1))

    if len(versions) > 1:
        pytest.fail(
            f"Multiple bootstrap script versions detected: {sorted(versions)}. "
            f"Scripts: {scripts}. This may cause inconsistent cluster behavior."
        )


def test_e3_correlation_id_propagation(
    aws_client: AWSClient, orchestrator_settings: dict
) -> None:
    """Verify correlationId is referenced in all configured Step Functions definitions."""
    sfn_cfg = orchestrator_settings.get("step_functions", {})
    arns = {k: v for k, v in sfn_cfg.items() if v and k.endswith("_arn")}
    if not arns:
        pytest.skip("No step function ARNs configured in orchestrator settings")

    missing_correlation = []
    for label, arn in arns.items():
        try:
            resp = aws_client.sfn_describe_state_machine(arn)
            definition = resp.get("definition", "")
            if "correlationId" not in definition:
                missing_correlation.append(f"{label} ({arn})")
        except Exception as exc:
            missing_correlation.append(f"{label} ({arn}): error — {exc}")

    if missing_correlation:
        logger.warning(
            "correlationId not found in state machine definition(s):\n  %s",
            "\n  ".join(missing_correlation),
        )


def test_e4_s3_cleanup_lambda_validation(
    aws_client: AWSClient, nice_to_have_settings: dict
) -> None:
    """Invoke s3-cleanup-old-runs with dry-run; verify it respects number_of_runs_to_leave."""
    fn_name = nice_to_have_settings.get("s3_cleanup_lambda", "")
    if not fn_name:
        pytest.skip("nice_to_have.s3_cleanup_lambda not configured in settings.yaml")

    runs_to_leave = nice_to_have_settings.get("number_of_runs_to_leave", 3)
    result = aws_client.lambda_invoke(fn_name, {"dryRun": True})
    assert "errorMessage" not in result, (
        f"s3-cleanup Lambda returned error: {result.get('errorMessage')}"
    )

    actual_runs_to_leave = result.get("number_of_runs_to_leave")
    if actual_runs_to_leave is not None:
        assert actual_runs_to_leave == runs_to_leave, (
            f"s3-cleanup Lambda number_of_runs_to_leave={actual_runs_to_leave}, "
            f"expected {runs_to_leave}"
        )


# --- F: Disaster Recovery / Rollback ---


def test_f1_rollback_data_generation(
    aws_client: AWSClient, workflow_config: dict
) -> None:
    """Verify rollback artifacts exist in S3 (validates rollback readiness)."""
    os_cfg = workflow_config.get("opensearch", {})
    index_name = os_cfg.get("index_name", "")
    master_cfg = workflow_config.get("master_copy", {})
    bucket = master_cfg.get("bucket", "")
    prefix = master_cfg.get("prefix", "").rstrip("/")

    if not bucket or not prefix or not index_name:
        pytest.skip("workflow_config.master_copy / opensearch.index_name not configured for rollback check")

    rollback_prefix = f"{prefix}/rollback/"
    objects = aws_client.s3_list_objects(bucket, rollback_prefix, max_keys=1)
    if not objects:
        logger.warning(
            "No rollback artifacts found at s3://%s/%s. "
            "RollbackCurrentLoadDriver may not have been run for this index.",
            bucket,
            rollback_prefix,
        )


def test_f2_previous_master_copy_intact(
    aws_client: AWSClient, workflow_config: dict
) -> None:
    """Verify the prior run's master copy exists before current run overwrites it."""
    master_cfg = workflow_config.get("master_copy", {})
    bucket = master_cfg.get("bucket", "")
    prefix = master_cfg.get("prefix", "").rstrip("/")

    if not bucket or not prefix:
        pytest.skip("workflow_config.master_copy.bucket / prefix not set")

    objects = aws_client.s3_list_objects(bucket, prefix + "/", max_keys=1)
    assert objects, (
        f"Previous master copy not found at s3://{bucket}/{prefix}/. "
        "If the current run fails, manual recovery will be impossible."
    )


def test_f3_gcs_notification_retry_handling(
    aws_client: AWSClient, emr_settings: dict
) -> None:
    """Inspect activity-result-message-sender Lambda config for retry settings."""
    fn_name = emr_settings.get("lambdas", {}).get("activity_result_sender", "")
    if not fn_name:
        pytest.skip("emr.lambdas.activity_result_sender not configured")

    resp = aws_client.lambda_get_function(fn_name)

    event_invoke = resp.get("EventInvokeConfig", {})
    max_retries = event_invoke.get("MaximumRetryAttempts")

    if max_retries is not None and max_retries < 1:
        logger.warning(
            "activity-result-message-sender Lambda '%s' has MaximumRetryAttempts=%d. "
            "GCS notifications have limited retry — verify this is acceptable.",
            fn_name,
            max_retries,
        )


# --- G: Content-Specific Validation ---


def test_g1_primary_key_uniqueness(
    os_client, os_index: str, config
) -> None:
    """Check id/sentence_id for duplicates via terms aggregation."""
    pk_field = None
    for field in ("id", "sentence_id", "doc_guid"):
        if field in config.required_fields:
            pk_field = field
            break

    if pk_field is None:
        pytest.skip("No primary key field (id, sentence_id, doc_guid) in required_fields")

    body = {
        "size": 0,
        "aggs": {
            "dup_check": {
                "terms": {"field": pk_field, "min_doc_count": 2, "size": 10}
            }
        },
    }
    resp = os_client.search(os_index, body)
    buckets = resp["aggregations"]["dup_check"]["buckets"]
    assert not buckets, (
        f"Duplicate {pk_field} values found (showing first {len(buckets)}): "
        + ", ".join(f"{b['key']} ({b['doc_count']}x)" for b in buckets)
    )


def test_g2_embedding_dimension_consistency(
    os_client, os_index: str, config, sampled_chunks: list[dict]
) -> None:
    """Verify all sampled embedding vectors have the same dimension."""
    field = config.embedding_field_name
    if not config.has_embeddings:
        pytest.skip("No embedding field in index schema")

    expected_dim = config.embedding_dimension
    mismatched = []
    for i, chunk in enumerate(sampled_chunks[:50]):
        vec = chunk.get("_source", {}).get(field)
        if vec is None:
            continue
        if len(vec) != expected_dim:
            mismatched.append(f"doc[{i}]: dim={len(vec)} (expected {expected_dim})")

    assert not mismatched, (
        f"Embedding dimension inconsistency in field '{field}':\n"
        + "\n".join(mismatched[:10])
    )


def test_g3_no_null_passage_text(os_client, os_index: str, config) -> None:
    """Query for documents with null/missing passage_text; assert count == 0."""
    if not config.has_passage_text:
        pytest.skip("No passage_text field in index schema")

    body = {
        "query": {"bool": {"must_not": {"exists": {"field": "passage_text"}}}},
    }
    null_count = os_client.count(os_index, body)
    assert null_count == 0, (
        f"{null_count} document(s) have null/missing passage_text in index '{os_index}'. "
        "These will appear as empty search results to end users."
    )


def test_g4_ras_event_bucket_accessibility(
    aws_client: AWSClient, nice_to_have_settings: dict
) -> None:
    """S3 ListObjectsV2 on RAS event buckets; assert accessible."""
    buckets = nice_to_have_settings.get("ras_event_buckets", [])
    if not buckets:
        pytest.skip("nice_to_have.ras_event_buckets not configured in settings.yaml")

    inaccessible = []
    for bucket in buckets:
        try:
            aws_client.s3_list_objects(bucket, "", max_keys=1)
        except Exception as exc:
            inaccessible.append(f"{bucket}: {exc}")

    assert not inaccessible, (
        "RAS event bucket(s) inaccessible (cross-account IAM may have changed):\n"
        + "\n".join(inaccessible)
    )


def test_g5_openai_llm_proxy_connectivity(nice_to_have_settings: dict) -> None:
    """HTTP GET to LLM proxy endpoint; assert 200."""
    endpoint = nice_to_have_settings.get("llm_proxy_endpoint", "")
    if not endpoint:
        pytest.skip("nice_to_have.llm_proxy_endpoint not configured in settings.yaml")

    try:
        resp = http_requests.get(endpoint, timeout=15)
    except Exception as exc:
        pytest.fail(f"LLM proxy unreachable at {endpoint}: {exc}")

    assert resp.status_code == 200, (
        f"LLM proxy returned HTTP {resp.status_code} (expected 200). URL: {endpoint}"
    )


def test_g6_gcs_entitlement_endpoint_reachable(nice_to_have_settings: dict) -> None:
    """HTTP GET to GCS entitlement endpoint; assert 200."""
    endpoint = nice_to_have_settings.get("gcs_entitlement_endpoint", "")
    if not endpoint:
        pytest.skip("nice_to_have.gcs_entitlement_endpoint not configured in settings.yaml")

    try:
        resp = http_requests.get(endpoint, timeout=15)
    except Exception as exc:
        pytest.fail(f"GCS entitlement endpoint unreachable at {endpoint}: {exc}")

    assert resp.status_code == 200, (
        f"GCS entitlement endpoint returned HTTP {resp.status_code}. URL: {endpoint}"
    )


def test_g7_report_email_recipients_nonempty(
    workflow_config: dict, nice_to_have_settings: dict
) -> None:
    """Validate report recipient config keys are non-empty strings."""
    recipient_keys = nice_to_have_settings.get("report_recipients_keys", [])
    if not recipient_keys:
        pytest.skip("nice_to_have.report_recipients_keys not configured")

    empty_keys = []
    for key in recipient_keys:
        value = workflow_config.get(key, "")
        if not value or not str(value).strip():
            empty_keys.append(key)

    if empty_keys:
        pytest.fail(
            f"Report recipient config key(s) are empty: {empty_keys}. "
            "Reports will not be delivered."
        )
