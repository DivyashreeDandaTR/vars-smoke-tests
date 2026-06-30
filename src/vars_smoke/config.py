from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"


def load_settings(environment: str) -> dict[str, Any]:
    with open(CONFIG_DIR / "settings.yaml") as f:
        raw = yaml.safe_load(f)

    env_cfg = raw.get("environments", {}).get(environment)
    if not env_cfg:
        raise ValueError(f"Unknown environment '{environment}'. Available: {list(raw['environments'])}")

    env_cfg["defaults"] = raw.get("defaults", {})
    return env_cfg


def load_index_schema(index_name: str) -> dict[str, Any]:
    schema_path = CONFIG_DIR / "index_schemas" / f"{index_name}.yaml"
    if not schema_path.exists():
        raise FileNotFoundError(f"No index schema found at {schema_path}")

    with open(schema_path) as f:
        return yaml.safe_load(f)


def load_golden_queries(language: str) -> list[dict[str, Any]]:
    path = CONFIG_DIR / "golden_queries" / f"{language}.yaml"
    if not path.exists():
        return []
    with open(path) as f:
        data = yaml.safe_load(f)
    return data.get("queries") or []


class SmokeTestConfig:
    def __init__(self, environment: str, index_name: str, manifest_path: str | None = None):
        self.environment = environment
        self.index_name = index_name
        self.manifest_path = manifest_path

        self.settings = load_settings(environment)
        self.schema = load_index_schema(index_name)
        self.defaults = self.settings.get("defaults", {})

    @property
    def os_host(self) -> str:
        return os.environ.get("OPENSEARCH_HOST", self.settings["opensearch"]["host"])

    @property
    def os_port(self) -> int:
        return int(os.environ.get("OPENSEARCH_PORT", self.settings["opensearch"]["port"]))

    @property
    def os_user(self) -> str | None:
        return os.environ.get("OPENSEARCH_USER")

    @property
    def os_password(self) -> str | None:
        return os.environ.get("OPENSEARCH_PASSWORD")

    @property
    def os_secret_name(self) -> str:
        return self.settings["opensearch"]["secret_manager_name"]

    @property
    def os_index(self) -> str:
        return self.schema.get("index_name") or self.schema.get("alias") or ""

    @property
    def required_fields(self) -> dict[str, dict]:
        return self.schema.get("required_fields", {})

    @property
    def metadata_fields(self) -> list[str]:
        return self.schema.get("metadata_fields", [])

    @property
    def hnsw_params(self) -> dict[str, int]:
        return self.schema.get("hnsw", {})

    @property
    def languages(self) -> dict[str, dict]:
        return self.schema.get("languages", {})

    @property
    def embedding_config(self) -> dict:
        return self.schema.get("embedding_model", {})

    @property
    def has_embeddings(self) -> bool:
        return any(
            spec.get("type") in ("knn_vector", "knn_vector_field")
            for spec in self.required_fields.values()
        )

    @property
    def has_passage_text(self) -> bool:
        return "passage_text" in self.required_fields

    @property
    def embedding_field_name(self) -> str:
        for name, spec in self.required_fields.items():
            if spec.get("type") in ("knn_vector", "knn_vector_field"):
                return name
        return "passage_embedding"

    @property
    def _embedding_field_spec(self) -> dict:
        for spec in self.required_fields.values():
            if spec.get("type") in ("knn_vector", "knn_vector_field"):
                return spec
        return {}

    @property
    def embedding_dimension(self) -> int:
        return self._embedding_field_spec.get("dimension", 768)

    @property
    def space_type(self) -> str:
        return self._embedding_field_spec.get("space_type", "l2")

    @property
    def source_doc_id_field(self) -> str:
        return self.schema.get("source_doc_id_field", "source_doc_id")

    @property
    def expected_language_distribution(self) -> dict[str, float]:
        return self.schema.get("expected_language_distribution", {})

    @property
    def filter_validations(self) -> dict:
        return self.schema.get("filter_validations", {})

    def threshold(self, key: str) -> float:
        return self.defaults.get("thresholds", {}).get(key, 0.0)

    def sampling_param(self, key: str) -> int:
        return self.defaults.get("sampling", {}).get(key, 500)
