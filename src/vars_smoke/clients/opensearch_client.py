from __future__ import annotations

import json
import logging
from typing import Any

from opensearchpy import OpenSearch, RequestsHttpConnection

logger = logging.getLogger(__name__)


class OpenSearchClient:
    def __init__(self, host: str, port: int, user: str, password: str, use_ssl: bool = True, verify_certs: bool = True):
        self._client = OpenSearch(
            hosts=[{"host": host, "port": port}],
            http_auth=(user, password),
            use_ssl=use_ssl,
            verify_certs=verify_certs,
            connection_class=RequestsHttpConnection,
            timeout=60,
        )

    @classmethod
    def from_config(cls, config) -> OpenSearchClient:
        host = config.os_host
        port = config.os_port
        user = config.os_user
        password = config.os_password

        if not user or not password or not host:
            secret = cls._get_secret(
                config.os_secret_name,
                config.settings.get("aws", {}).get("region", "us-east-1"),
            )
            if not user or not password:
                user = secret.get("username") or secret["user"]
                password = secret["password"]
            if not host:
                host_names = secret.get("hostNames", [])
                if host_names:
                    raw = host_names[0]
                    host = raw.replace("https://", "").replace("http://", "").rstrip("/")
                else:
                    raise ValueError("OpenSearch host not configured. Set OPENSEARCH_HOST env var or config.")

        return cls(
            host=host,
            port=port,
            user=user,
            password=password,
            use_ssl=config.settings["opensearch"].get("use_ssl", True),
            verify_certs=config.settings["opensearch"].get("verify_certs", True),
        )

    @staticmethod
    def _get_secret(secret_name: str, region: str) -> dict:
        import boto3

        client = boto3.client("secretsmanager", region_name=region)
        resp = client.get_secret_value(SecretId=secret_name)
        return json.loads(resp["SecretString"])

    def cluster_health(self) -> dict:
        return self._client.cluster.health()

    def get_mapping(self, index: str) -> dict:
        return self._client.indices.get_mapping(index=index)

    def get_settings(self, index: str) -> dict:
        return self._client.indices.get_settings(index=index)

    def count(self, index: str, body: dict | None = None) -> int:
        resp = self._client.count(index=index, body=body or {})
        return resp["count"]

    def search(self, index: str, body: dict, size: int = 10) -> dict:
        return self._client.search(index=index, body=body, size=size)

    def knn_search(self, index: str, field: str, vector: list[float], k: int = 10, filters: dict | None = None) -> dict:
        query: dict[str, Any] = {
            "knn": {
                field: {
                    "vector": vector,
                    "k": k,
                }
            }
        }
        if filters:
            query["knn"][field]["filter"] = filters
        return self._client.search(index=index, body={"query": query}, size=k)

    def analyze(self, index: str, analyzer: str, text: str) -> dict:
        return self._client.indices.analyze(index=index, body={"analyzer": analyzer, "text": text})

    def sample_random_chunks(self, index: str, n: int = 500, source_fields: list[str] | None = None) -> list[dict]:
        body: dict[str, Any] = {
            "query": {"function_score": {"query": {"match_all": {}}, "random_score": {}}},
            "size": n,
        }
        if source_fields:
            body["_source"] = source_fields
        resp = self._client.search(index=index, body=body)
        return [hit["_source"] for hit in resp["hits"]["hits"]]

    def sample_per_language(self, index: str, lang_field: str, languages: list[str], n_per_lang: int = 20) -> dict[str, list[dict]]:
        result: dict[str, list[dict]] = {}
        for lang in languages:
            body = {
                "query": {
                    "function_score": {
                        "query": {"term": {lang_field: lang}},
                        "random_score": {},
                    }
                },
                "size": n_per_lang,
            }
            resp = self._client.search(index=index, body=body)
            result[lang] = [hit["_source"] for hit in resp["hits"]["hits"]]
        return result

    def terms_aggregation(self, index: str, field: str, size: int = 10000, min_doc_count: int = 1) -> list[dict]:
        body = {
            "size": 0,
            "aggs": {
                "field_agg": {
                    "terms": {"field": field, "size": size, "min_doc_count": min_doc_count}
                }
            },
        }
        resp = self._client.search(index=index, body=body)
        return resp["aggregations"]["field_agg"]["buckets"]

    def scroll_all_field_values(self, index: str, field: str, scroll: str = "2m", size: int = 5000) -> set[str]:
        values: set[str] = set()
        body = {"query": {"match_all": {}}, "_source": [field], "size": size}
        resp = self._client.search(index=index, body=body, scroll=scroll)
        scroll_id = resp["_scroll_id"]
        while True:
            hits = resp["hits"]["hits"]
            if not hits:
                break
            for hit in hits:
                val = hit["_source"].get(field)
                if val is not None:
                    values.add(str(val))
            resp = self._client.scroll(scroll_id=scroll_id, scroll=scroll)
            scroll_id = resp["_scroll_id"]
        self._client.clear_scroll(scroll_id=scroll_id)
        return values
