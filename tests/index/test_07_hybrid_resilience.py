"""Hybrid Sanity and Resilience Tests (Tests 27-28)

Confirms lexical+vector fusion is additive, and that the index does not crash
on edge-case queries production traffic will send.
"""
import pytest

from vars_smoke.config import load_golden_queries

pytestmark = [pytest.mark.index, pytest.mark.must_have]


def _recall_at_k(result_ids: list[str], relevant_ids: list[str], k: int = 10) -> float:
    top_k = set(result_ids[:k])
    relevant = set(relevant_ids)
    if not relevant:
        return 1.0
    return len(top_k & relevant) / len(relevant)


class TestHybridResilience:

    @pytest.mark.requires_embedding_client
    def test_27_hybrid_recall_meets_or_exceeds_components(self, os_client, os_index, config, require_embedding_client):
        """Test 27: Hybrid Recall@10 >= max(lexical, ANN) across all languages."""
        all_queries = []
        for lang in config.languages:
            all_queries.extend(load_golden_queries(lang))

        if not all_queries:
            pytest.skip("No golden queries configured for hybrid comparison")

        failures = []
        for q in all_queries[:10]:
            relevant_ids = q.get("relevant_doc_ids", [])
            if not relevant_ids:
                continue

            # Lexical-only (BM25)
            lexical_body = {
                "query": {"match": {"passage_text": q["query"]}},
                "_source": ["source_doc_id"],
                "size": 10,
            }
            lexical_resp = os_client.search(os_index, lexical_body, size=10)
            lexical_ids = [h["_source"].get("source_doc_id", "") for h in lexical_resp["hits"]["hits"]]
            lexical_recall = _recall_at_k(lexical_ids, relevant_ids)

            # ANN-only (kNN)
            vector = require_embedding_client.embed(q["query"])
            ann_resp = os_client.knn_search(os_index, "passage_embedding", vector, k=10)
            ann_ids = [h["_source"].get("source_doc_id", "") for h in ann_resp["hits"]["hits"]]
            ann_recall = _recall_at_k(ann_ids, relevant_ids)

            # Hybrid (BM25 + kNN via bool should)
            hybrid_body = {
                "query": {
                    "bool": {
                        "should": [
                            {"match": {"passage_text": q["query"]}},
                            {"knn": {"passage_embedding": {"vector": vector, "k": 10}}},
                        ]
                    }
                },
                "_source": ["source_doc_id"],
                "size": 10,
            }
            hybrid_resp = os_client.search(os_index, hybrid_body, size=10)
            hybrid_ids = [h["_source"].get("source_doc_id", "") for h in hybrid_resp["hits"]["hits"]]
            hybrid_recall = _recall_at_k(hybrid_ids, relevant_ids)

            best_component = max(lexical_recall, ann_recall)
            if hybrid_recall < best_component:
                failures.append(
                    f"query='{q['query'][:50]}...': hybrid={hybrid_recall:.3f} < "
                    f"max(lexical={lexical_recall:.3f}, ann={ann_recall:.3f})"
                )

        assert not failures, (
            f"Hybrid recall is worse than components:\n" + "\n".join(failures)
        )

    def test_28_malformed_queries_return_valid_response(self, os_client, os_index, config):
        """Test 28: Edge-case queries return valid response (no 5xx, no timeout)."""
        dim = config.embedding_dimension
        edge_cases = [
            ("empty_query", {"query": {"match": {"passage_text": ""}}}),
            ("very_long_query", {"query": {"match": {"passage_text": "legal " * 2000}}}),
            ("special_chars", {"query": {"match": {"passage_text": "§ 1983 & <script>alert('xss')</script>"}}}),
            ("wrong_dim_vector", {
                "query": {
                    "knn": {
                        "passage_embedding": {
                            "vector": [0.1] * (dim + 1),
                            "k": 5,
                        }
                    }
                }
            }),
        ]

        for name, body in edge_cases:
            try:
                resp = os_client.search(os_index, body, size=5)
                assert "hits" in resp or "error" in resp, (
                    f"Edge case '{name}': response missing both 'hits' and 'error'"
                )
            except Exception as e:
                error_str = str(e)
                assert "5xx" not in error_str.lower() and "timeout" not in error_str.lower(), (
                    f"Edge case '{name}': got server error or timeout: {e}"
                )
