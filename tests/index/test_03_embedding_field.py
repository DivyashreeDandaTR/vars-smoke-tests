"""Embedding Field Tests (Tests 9-11)

Confirms vectors are well-formed and that the embedding model used at query time
is the same one used at indexing time. Self-recall is the highest-signal test for
detecting embedding pipeline bugs.
"""
import random

import numpy as np
import pytest

pytestmark = [pytest.mark.index, pytest.mark.must_have, pytest.mark.run(order=5)]


class TestEmbeddingField:

    def test_09_sample_vectors_correct_dim_and_finite_norm(self, os_client, os_index, config):
        """Test 9: Random sample of 500 chunks all have correct dim, finite, non-zero L2 norm."""
        if not config.has_embeddings:
            pytest.skip("No embedding field configured in schema")
        n = config.sampling_param("random_sample_size")
        chunks = os_client.sample_random_chunks(os_index, n=n, source_fields=[config.embedding_field_name])
        expected_dim = config.embedding_dimension

        bad_dim = []
        bad_norm = []

        for i, chunk in enumerate(chunks):
            vec = chunk.get(config.embedding_field_name)
            if vec is None:
                bad_norm.append(f"chunk {i}: {config.embedding_field_name} is null")
                continue

            if len(vec) != expected_dim:
                bad_dim.append(f"chunk {i}: dim={len(vec)}, expected={expected_dim}")
                continue

            arr = np.array(vec, dtype=np.float64)
            if not np.all(np.isfinite(arr)):
                bad_norm.append(f"chunk {i}: contains NaN or Inf")
                continue

            norm = np.linalg.norm(arr)
            if norm == 0.0:
                bad_norm.append(f"chunk {i}: L2 norm is zero (zero vector)")

        assert not bad_dim, f"Vectors with wrong dimension:\n" + "\n".join(bad_dim[:10])
        assert not bad_norm, f"Vectors with bad norm:\n" + "\n".join(bad_norm[:10])

    @pytest.mark.requires_embedding_client
    def test_10_self_recall_returns_self_at_rank_1(self, os_client, os_index, config, require_embedding_client):
        """Test 10: Re-embed 20 random chunks, kNN query must return self at rank 1. >= 95% pass."""
        n = config.sampling_param("self_recall_sample_size")
        floor = config.threshold("self_recall_floor")

        chunks = os_client.sample_random_chunks(
            os_index, n=n, source_fields=["passage_text", "doc_guid"]
        )

        hits = 0
        for chunk in chunks:
            text = chunk.get("passage_text", "")
            expected_guid = chunk.get("doc_guid", "")
            if not text or not expected_guid:
                continue

            vector = require_embedding_client.embed(text)
            results = os_client.knn_search(os_index, config.embedding_field_name, vector, k=1)
            top_hits = results.get("hits", {}).get("hits", [])

            if top_hits and top_hits[0]["_source"].get("doc_guid") == expected_guid:
                hits += 1

        recall = hits / len(chunks) if chunks else 0
        assert recall >= floor, (
            f"Self-recall {recall:.2%} is below floor {floor:.2%} ({hits}/{len(chunks)} chunks)"
        )

    @pytest.mark.requires_embedding_client
    def test_11_per_language_self_recall(self, os_client, os_index, config, require_embedding_client, sampled_chunks_per_language):
        """Test 11: Every declared language meets the 95% self-recall floor."""
        floor = config.threshold("self_recall_floor")
        failures = []

        for lang, chunks in sampled_chunks_per_language.items():
            if not chunks:
                failures.append(f"{lang}: no chunks sampled")
                continue

            hits = 0
            for chunk in chunks:
                text = chunk.get("passage_text", "")
                expected_guid = chunk.get("doc_guid", "")
                if not text or not expected_guid:
                    continue

                vector = require_embedding_client.embed(text)
                results = os_client.knn_search(os_index, config.embedding_field_name, vector, k=1)
                top_hits = results.get("hits", {}).get("hits", [])

                if top_hits and top_hits[0]["_source"].get("doc_guid") == expected_guid:
                    hits += 1

            recall = hits / len(chunks) if chunks else 0
            if recall < floor:
                failures.append(f"{lang}: recall {recall:.2%} < floor {floor:.2%}")

        assert not failures, (
            f"Per-language self-recall failures:\n" + "\n".join(failures)
        )
