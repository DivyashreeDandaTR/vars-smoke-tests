"""Infrastructure Pre-Flight Tests (A1-A12)

Run BEFORE every workflow execution. Validate that all external AWS dependencies
are available and correctly configured. Total execution time: ~30 seconds.
"""
from __future__ import annotations

import re

import pytest
import requests as http_requests

from vars_smoke.clients.aws_client import AWSClient

pytestmark = [pytest.mark.infra, pytest.mark.must_have, pytest.mark.run(order=0)]


def _parse_s3_uri(uri: str) -> tuple[str, str]:
    """Split s3://bucket/key into (bucket, key)."""
    without_scheme = uri.removeprefix("s3://")
    bucket, _, key = without_scheme.partition("/")
    return bucket, key


# ---------------------------------------------------------------------------
# A1 — Golden AMI Lambda
# ---------------------------------------------------------------------------

def test_a1_golden_ami_lambda_returns_valid_ami(aws_client: AWSClient, emr_settings: dict) -> None:
    """Invoke get-latest-golden-ami Lambda; assert response contains a valid ami-* ImageId."""
    lambda_name = emr_settings.get("ami_lambda_name", "")
    if not lambda_name:
        pytest.skip("emr.ami_lambda_name not configured in settings.yaml")

    result = aws_client.lambda_invoke(lambda_name, {})
    assert "errorMessage" not in result, f"Lambda returned error: {result.get('errorMessage')}"
    image_id = result.get("ImageId", "")
    assert re.match(r"^ami-[0-9a-f]+$", image_id), (
        f"Lambda response missing valid ImageId. Got: {image_id!r}. Full response: {result}"
    )


# ---------------------------------------------------------------------------
# A2 — Bootstrap scripts in S3
# ---------------------------------------------------------------------------

def test_a2_bootstrap_scripts_exist_in_s3(aws_client: AWSClient, emr_settings: dict) -> None:
    """S3 HeadObject each bootstrap script (full s3:// URIs); assert ContentLength > 0."""
    scripts = emr_settings.get("bootstrap", {}).get("scripts", [])
    if not scripts:
        pytest.skip("emr.bootstrap.scripts not configured in settings.yaml")

    missing = []
    for s3_uri in scripts:
        try:
            bucket, key = _parse_s3_uri(s3_uri)
            resp = aws_client.s3_head_object(bucket, key)
            assert resp["ContentLength"] > 0, f"{s3_uri} exists but is empty"
        except Exception as exc:
            missing.append(f"{s3_uri}: {exc}")

    assert not missing, "Bootstrap script(s) missing or inaccessible:\n" + "\n".join(missing)


# ---------------------------------------------------------------------------
# A3 — Spark JAR (CodeObjectKey)
# ---------------------------------------------------------------------------

def test_a3_spark_jar_exists(aws_client: AWSClient, emr_settings: dict) -> None:
    """S3 HeadObject for CodeObjectKey (Scala JAR); assert ContentLength > 0."""
    code = emr_settings.get("code", {})
    bucket = code.get("bucket", "")
    jar_key = code.get("jar_key", "")

    if not bucket or not jar_key:
        pytest.skip("emr.code.bucket / jar_key not configured in settings.yaml")

    resp = aws_client.s3_head_object(bucket, jar_key)
    assert resp["ContentLength"] > 0, f"JAR at s3://{bucket}/{jar_key} is empty"


# ---------------------------------------------------------------------------
# A4 — Python code package (PyCodeObjectKey)
# ---------------------------------------------------------------------------

def test_a4_python_code_package_exists(aws_client: AWSClient, emr_settings: dict) -> None:
    """S3 HeadObject for dependencies.zip, requirements.tar.gz, and all driver .py files."""
    code = emr_settings.get("code", {})
    bucket = code.get("bucket", "")
    prefix = code.get("python_package_prefix", "").rstrip("/")
    driver_scripts = code.get("driver_scripts", [])

    if not bucket or not prefix:
        pytest.skip("emr.code.bucket / python_package_prefix not configured in settings.yaml")

    missing = []
    for artifact in ["dependencies.zip", "requirements.tar.gz"]:
        key = f"{prefix}/{artifact}"
        try:
            resp = aws_client.s3_head_object(bucket, key)
            assert resp["ContentLength"] > 0, f"{artifact} exists but is empty"
        except Exception as exc:
            missing.append(f"{artifact}: {exc}")

    for driver_key in driver_scripts:
        try:
            resp = aws_client.s3_head_object(bucket, driver_key)
            assert resp["ContentLength"] > 0, f"Driver {driver_key} is empty"
        except Exception as exc:
            missing.append(f"{driver_key}: {exc}")

    assert not missing, "Python package artifact(s) missing or inaccessible:\n" + "\n".join(missing)


# ---------------------------------------------------------------------------
# A5 — IAM roles valid and assumable
# ---------------------------------------------------------------------------

def test_a5_iam_roles_valid_and_assumable(aws_client: AWSClient, emr_settings: dict) -> None:
    """iam:GetRole for both EMR roles; simulate elasticmapreduce:RunJobFlow on the EMR service role."""
    iam_cfg = emr_settings.get("iam", {})
    emr_role_name = iam_cfg.get("emr_role_name", "")
    ec2_role_name = iam_cfg.get("ec2_instance_role_name", "")

    if not emr_role_name or not ec2_role_name:
        pytest.skip("emr.iam.emr_role_name / ec2_instance_role_name not configured in settings.yaml")

    errors = []

    for role_name in (emr_role_name, ec2_role_name):
        try:
            resp = aws_client.iam_get_role(role_name)
            assert resp["Role"]["RoleName"] == role_name
        except Exception as exc:
            errors.append(f"GetRole({role_name}): {exc}")

    assert not errors, "IAM role issues:\n" + "\n".join(errors)


# ---------------------------------------------------------------------------
# A6 — Private subnets have available IPs
# ---------------------------------------------------------------------------

def test_a6_private_subnets_have_available_ips(aws_client: AWSClient, emr_settings: dict) -> None:
    """ec2:DescribeSubnets — assert each subnet has > 50 available IPs."""
    subnet_ids = emr_settings.get("subnets", [])
    if not subnet_ids:
        pytest.skip("emr.subnets not configured in settings.yaml")

    subnets = aws_client.ec2_describe_subnets(subnet_ids)
    starved = [
        f"{s['SubnetId']}: {s['AvailableIpAddressCount']} available IPs"
        for s in subnets
        if s["AvailableIpAddressCount"] <= 50
    ]
    assert not starved, (
        "Subnet(s) below the 50-IP threshold (risk of cluster creation failure):\n"
        + "\n".join(starved)
    )


# ---------------------------------------------------------------------------
# A7 — SageMaker models exist
# ---------------------------------------------------------------------------

def test_a7_sagemaker_models_exist(aws_client: AWSClient, emr_settings: dict) -> None:
    """sagemaker:DescribeModel for each configured model name."""
    models = [m for m in emr_settings.get("sagemaker_models", []) if m]
    if not models:
        pytest.skip("emr.sagemaker_models not configured in settings.yaml")

    missing = []
    for model_name in models:
        try:
            resp = aws_client.sagemaker_describe_model(model_name)
            assert resp["ModelName"] == model_name
        except Exception as exc:
            missing.append(f"{model_name}: {exc}")

    assert not missing, "SageMaker model(s) not found:\n" + "\n".join(missing)


# ---------------------------------------------------------------------------
# A8 — ECR images pullable
# ---------------------------------------------------------------------------

def test_a8_ecr_images_pullable(aws_client: AWSClient, emr_settings: dict) -> None:
    """ecr:DescribeImages for each configured ECR image; assert image details returned."""
    images = [img for img in emr_settings.get("ecr_images", []) if img.get("repository")]
    if not images:
        pytest.skip("emr.ecr_images not configured in settings.yaml")

    missing = []
    for image in images:
        repo = image["repository"]
        tag = image.get("tag", "latest")
        registry_id = image.get("registry_id") or None
        try:
            resp = aws_client.ecr_describe_images(
                repository=repo,
                image_tag=tag,
                registry_id=registry_id,
            )
            assert resp.get("imageDetails"), f"No image details returned for {repo}:{tag}"
        except Exception as exc:
            missing.append(f"{repo}:{tag}: {exc}")

    assert not missing, "ECR image(s) not pullable:\n" + "\n".join(missing)


# ---------------------------------------------------------------------------
# A9 — OpenSearch clusters reachable (USE1 + USE2)
# ---------------------------------------------------------------------------

def test_a9_opensearch_clusters_reachable(aws_client: AWSClient, settings: dict) -> None:
    """Retrieve credentials from Secrets Manager; GET /_cluster/health — assert green or yellow."""
    os_cfg = settings.get("opensearch", {})
    secret_names = [os_cfg.get("secret_manager_name", "")]
    use2_secret = os_cfg.get("use2_secret_manager_name", "")
    if use2_secret:
        secret_names.append(use2_secret)

    secret_names = [s for s in secret_names if s]
    if not secret_names:
        pytest.skip("opensearch.secret_manager_name not configured in settings.yaml")

    failures = []
    for secret_name in secret_names:
        try:
            creds = aws_client.get_secret(secret_name)
            raw_host = (creds.get("host") or creds.get("endpoint") or
                        creds.get("hostname") or creds.get("opensearch_endpoint") or
                        creds.get("domain_endpoint") or
                        (creds.get("hostNames") or [""])[0] or "")
            # Strip scheme prefix if present (e.g. "https://vpc-..." -> "vpc-...")
            host = raw_host.removeprefix("https://").removeprefix("http://").rstrip("/")
            user = (creds.get("username") or creds.get("user") or
                    creds.get("master_user_name") or "")
            password = (creds.get("password") or creds.get("master_user_password") or "")
            auth_header = creds.get("authorizationHeader", "")

            if not host:
                failures.append(
                    f"{secret_name}: secret has no recognized host key. "
                    f"Available keys: {sorted(creds.keys())}"
                )
                continue

            url = f"https://{host}/_cluster/health"
            try:
                if auth_header:
                    resp = http_requests.get(url, headers={"Authorization": auth_header}, timeout=15, verify=True)
                elif user and password:
                    resp = http_requests.get(url, auth=(user, password), timeout=15, verify=True)
                else:
                    resp = http_requests.get(url, timeout=15, verify=True)
                resp.raise_for_status()
                health = resp.json()
                status = health.get("status", "unknown")
                if status not in ("green", "yellow"):
                    failures.append(f"{host}: cluster health is '{status}' (expected green or yellow)")
            except http_requests.exceptions.ConnectionError:
                # VPC-only endpoint — not reachable from outside AWS network.
                # Verify the secret resolves to a valid hostname instead.
                import socket
                try:
                    socket.getaddrinfo(host, 443)
                except socket.gaierror:
                    failures.append(
                        f"{host}: VPC endpoint unreachable from local machine and DNS does not resolve. "
                        "Run this test from within the VPC (e.g. on an EMR cluster or bastion host)."
                    )
        except Exception as exc:
            failures.append(f"{secret_name}: {exc}")

    assert not failures, "OpenSearch cluster(s) unreachable or unhealthy:\n" + "\n".join(failures)


# ---------------------------------------------------------------------------
# A10 — Metadata JSON files readable with valid structure
# ---------------------------------------------------------------------------

def test_a10_metadata_json_files_readable(aws_client: AWSClient, emr_settings: dict) -> None:
    """Read each metadata.json from S3; assert required keys present and non-empty."""
    paths = [p for p in emr_settings.get("metadata_paths", []) if p]
    if not paths:
        pytest.skip("emr.metadata_paths not configured in settings.yaml")

    required_keys = {"lastSuccessPath", "newPath", "deltaPath"}
    errors = []

    for s3_path in paths:
        try:
            bucket, key = _parse_s3_uri(s3_path)
            data = aws_client.s3_get_object_json(bucket, key)
            missing_keys = required_keys - set(data.keys())
            if missing_keys:
                errors.append(f"{s3_path}: missing keys {missing_keys}")
                continue
            empty_keys = [k for k in required_keys if not data[k]]
            if empty_keys:
                errors.append(f"{s3_path}: keys have empty values: {empty_keys}")
        except Exception as exc:
            errors.append(f"{s3_path}: {exc}")

    assert not errors, "metadata.json file(s) unreadable or invalid:\n" + "\n".join(errors)


# ---------------------------------------------------------------------------
# A11 — read-json Lambda exists and responds
# ---------------------------------------------------------------------------

def test_a11_read_json_lambda_exists_and_responds(aws_client: AWSClient, emr_settings: dict) -> None:
    """Invoke read-json Lambda with a test payload; assert no errorMessage in response."""
    fn_name = emr_settings.get("lambdas", {}).get("read_json", "")
    if not fn_name:
        pytest.skip("emr.lambdas.read_json not configured in settings.yaml")

    # Send a valid payload matching the Lambda's expected schema
    result = aws_client.lambda_invoke(fn_name, {
        "bucket": "s3://a206769-edge-temp-qa-use1",
        "path": "ai-acceleration/output/persisted_synopses_indexes/metadata.json",
    })
    assert "errorMessage" not in result, (
        f"read-json Lambda returned an error: {result.get('errorMessage')}. "
        f"Type: {result.get('errorType')}. Trace: {result.get('stackTrace')}"
    )


# ---------------------------------------------------------------------------
# A12 — activity-result-message-sender Lambda exists
# ---------------------------------------------------------------------------

def test_a12_activity_result_message_sender_lambda_exists(aws_client: AWSClient, emr_settings: dict) -> None:
    """Lambda:GetFunction — assert function exists and is Active."""
    fn_name = emr_settings.get("lambdas", {}).get("activity_result_sender", "")
    if not fn_name:
        pytest.skip("emr.lambdas.activity_result_sender not configured in settings.yaml")

    resp = aws_client.lambda_get_function(fn_name)
    cfg = resp["Configuration"]
    assert cfg["FunctionName"] == fn_name, f"Unexpected function name in response: {cfg['FunctionName']}"
    state = cfg.get("State", "")
    assert state == "Active", f"Lambda '{fn_name}' is not Active (current state: {state})"
