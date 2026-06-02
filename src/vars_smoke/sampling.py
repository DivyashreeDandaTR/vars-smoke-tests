from __future__ import annotations

import logging
from typing import Any

from vars_smoke.clients.opensearch_client import OpenSearchClient

logger = logging.getLogger(__name__)


def sample_random_chunks(
    client: OpenSearchClient,
    index: str,
    n: int = 500,
    source_fields: list[str] | None = None,
) -> list[dict[str, Any]]:
    chunks = client.sample_random_chunks(index, n=n, source_fields=source_fields)
    logger.info("Sampled %d random chunks from %s", len(chunks), index)
    return chunks


def sample_per_language(
    client: OpenSearchClient,
    index: str,
    languages: list[str],
    lang_field: str = "lang",
    n_per_lang: int = 20,
) -> dict[str, list[dict[str, Any]]]:
    result = client.sample_per_language(index, lang_field, languages, n_per_lang)
    for lang, chunks in result.items():
        logger.info("Sampled %d chunks for language '%s'", len(chunks), lang)
    return result
