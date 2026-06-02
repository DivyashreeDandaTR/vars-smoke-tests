from __future__ import annotations

import json
import logging
from typing import Any

import boto3

logger = logging.getLogger(__name__)


class EmbeddingClient:
    def __init__(self, endpoint_name: str, region: str = "us-east-1"):
        self.endpoint_name = endpoint_name
        self._runtime = boto3.client("sagemaker-runtime", region_name=region)

    def embed(self, text: str) -> list[float]:
        resp = self._runtime.invoke_endpoint(
            EndpointName=self.endpoint_name,
            ContentType="application/json",
            Body=json.dumps({"text": text}),
        )
        result = json.loads(resp["Body"].read())
        if isinstance(result, list):
            return result
        if isinstance(result, dict):
            return result.get("embedding") or result.get("vector") or result.get("embeddings", [])
        raise ValueError(f"Unexpected embedding response format: {type(result)}")

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]
