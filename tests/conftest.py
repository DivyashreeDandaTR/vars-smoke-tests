from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from vars_smoke.config import SmokeTestConfig, load_settings
from vars_smoke.clients.opensearch_client import OpenSearchClient
from vars_smoke.clients.embedding_client import EmbeddingClient
from vars_smoke.clients.aws_client import AWSClient
from vars_smoke.manifest import ChunkerManifest
from vars_smoke.sampling import sample_random_chunks, sample_per_language


def pytest_addoption(parser):
    parser.addoption("--index-name", default=None, help="Index schema name (e.g., canada_french, cases_synopsis)")
    parser.addoption("--environment", default="qa", help="Environment: qa or prod")
    parser.addoption("--manifest-path", default=None, help="Path to chunker manifest (local file or s3:// URI)")
    parser.addoption("--os-index", default=None, help="Override the OpenSearch index name from schema")
    parser.addoption(
        "--workflow-config",
        default=None,
        help="Path to a workflow run config YAML for data integrity tests (B1-B7)",
    )


# ---------------------------------------------------------------------------
# Environment-level fixtures (no index schema required)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def settings(request) -> dict[str, Any]:
    """Raw environment settings dict (no index schema required)."""
    return load_settings(request.config.getoption("--environment"))


@pytest.fixture(scope="session")
def aws_client(settings) -> AWSClient:
    region = settings.get("aws", {}).get("region", "us-east-1")
    return AWSClient(region=region)


@pytest.fixture(scope="session")
def emr_settings(settings) -> dict[str, Any]:
    emr = settings.get("emr", {})
    if not emr:
        pytest.skip("No 'emr' section configured in settings.yaml for this environment.")
    return emr


@pytest.fixture(scope="session")
def orchestrator_settings(settings) -> dict[str, Any]:
    orch = settings.get("orchestrator", {})
    if not orch:
        pytest.skip("No 'orchestrator' section configured in settings.yaml for this environment.")
    return orch


@pytest.fixture(scope="session")
def workflow_config(request) -> dict[str, Any]:
    """Per-run workflow config YAML used by data integrity tests (B1-B7)."""
    path = request.config.getoption("--workflow-config")
    if not path:
        pytest.skip("--workflow-config not provided. Skipping workflow data integrity tests.")
    config_path = Path(path)
    if not config_path.exists():
        pytest.fail(f"Workflow config file not found: {config_path}")
    with open(config_path) as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------------------
# Index-level fixtures (require --index-name)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def config(request) -> SmokeTestConfig:
    index_name = request.config.getoption("--index-name")
    if not index_name:
        pytest.skip("--index-name not provided. Skipping index-schema-dependent tests.")
    cfg = SmokeTestConfig(
        environment=request.config.getoption("--environment"),
        index_name=index_name,
        manifest_path=request.config.getoption("--manifest-path"),
    )
    os_index_override = request.config.getoption("--os-index")
    if os_index_override:
        cfg.schema["index_name"] = os_index_override
    return cfg


@pytest.fixture(scope="session")
def os_client(config) -> OpenSearchClient:
    return OpenSearchClient.from_config(config)


@pytest.fixture(scope="session")
def os_index(config) -> str:
    idx = config.os_index
    if not idx:
        pytest.fail("No OpenSearch index configured. Set index_name or alias in schema, or use --os-index.")
    return idx


@pytest.fixture(scope="session")
def manifest(config) -> ChunkerManifest | None:
    if not config.manifest_path:
        return None
    return ChunkerManifest.load(config.manifest_path)


@pytest.fixture(scope="session")
def require_manifest(manifest):
    if manifest is None:
        pytest.skip("Manifest not provided (use --manifest-path). Skipping manifest-dependent tests.")
    return manifest


@pytest.fixture(scope="session")
def embedding_client(config) -> EmbeddingClient | None:
    endpoint = config.settings.get("sagemaker", {}).get("endpoint_name")
    if not endpoint:
        return None
    region = config.settings.get("aws", {}).get("region", "us-east-1")
    return EmbeddingClient(endpoint_name=endpoint, region=region)


@pytest.fixture(scope="session")
def require_embedding_client(embedding_client):
    if embedding_client is None:
        pytest.skip("Embedding client not configured (set sagemaker.endpoint_name). Skipping embedding-dependent tests.")
    return embedding_client


@pytest.fixture(scope="session")
def sampled_chunks(os_client, os_index, config) -> list[dict]:
    n = config.sampling_param("random_sample_size")
    return sample_random_chunks(os_client, os_index, n=n)


@pytest.fixture(scope="session")
def sampled_chunks_per_language(os_client, os_index, config) -> dict[str, list[dict]]:
    languages = list(config.languages.keys())
    if not languages:
        return {}
    return sample_per_language(os_client, os_index, languages)
