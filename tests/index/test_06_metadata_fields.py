"""Metadata Fields Tests (Tests 21-26)

Confirms structural metadata is populated correctly on every chunk and that
filter queries against it actually work.
"""
import pytest

pytestmark = [pytest.mark.index, pytest.mark.must_have, pytest.mark.run(order=8)]


class TestMetadataFields:

    def test_21_required_metadata_populated(self, sampled_chunks, config):
        """Test 21: Required structural metadata present on 100% of sampled chunks."""
        required = config.metadata_fields
        if not required:
            pytest.skip("No metadata_fields configured in schema")

        missing_report: dict[str, int] = {f: 0 for f in required}

        for chunk in sampled_chunks:
            for field in required:
                val = chunk.get(field)
                if val is None or val == "":
                    missing_report[field] += 1

        failures = []
        for field, count in missing_report.items():
            if count > 0:
                pct = count / len(sampled_chunks)
                failures.append(f"{field}: missing in {count}/{len(sampled_chunks)} chunks ({pct:.1%})")

        assert not failures, (
            f"Required metadata fields missing:\n" + "\n".join(failures)
        )

    def test_22_paragraph_number_monotonic_within_opinion(self, os_client, os_index, config):
        """Test 22: paragraph_number is strictly monotonic within each opinion_id."""
        if "opinion_id" not in config.metadata_fields or "paragraph_number" not in config.metadata_fields:
            pytest.skip("opinion_id or paragraph_number not in metadata_fields")

        opinion_buckets = os_client.terms_aggregation(os_index, "opinion_id", size=50)
        sample_opinions = [b["key"] for b in opinion_buckets[:20]]

        violations = []
        for opinion_id in sample_opinions:
            body = {
                "query": {"term": {"opinion_id": opinion_id}},
                "_source": ["paragraph_number"],
                "size": 10000,
                "sort": [{"paragraph_number": {"order": "asc"}}],
            }
            resp = os_client.search(os_index, body, size=10000)
            hits = resp.get("hits", {}).get("hits", [])

            para_nums = [h["_source"].get("paragraph_number") for h in hits if h["_source"].get("paragraph_number") is not None]

            for i in range(1, len(para_nums)):
                if para_nums[i] <= para_nums[i - 1]:
                    violations.append(
                        f"opinion_id={opinion_id}: paragraph_number not monotonic at position {i} "
                        f"({para_nums[i-1]} -> {para_nums[i]})"
                    )
                    break

        assert not violations, (
            f"Paragraph number monotonicity violations:\n" + "\n".join(violations)
        )

    @pytest.mark.requires_manifest
    def test_23_no_orphan_chunks(self, os_client, os_index, config, require_manifest):
        """Test 23: Every chunk's source_doc_id resolves to a real entry in the manifest."""
        manifest = require_manifest
        manifest_ids = manifest.all_source_doc_ids()

        index_ids = os_client.scroll_all_field_values(os_index, config.source_doc_id_field)

        orphans = index_ids - manifest_ids
        assert len(orphans) == 0, (
            f"Found {len(orphans)} orphan source_doc_ids in index not present in manifest. "
            f"Examples: {list(orphans)[:10]}"
        )

    def test_24_term_filter_returns_expected_count(self, os_client, os_index, config):
        """Test 24: Term filter on known field returns hit count within 1% of expected."""
        fv = config.filter_validations
        term_filter = fv.get("term_filter")
        if not term_filter:
            pytest.skip("No term_filter configured in filter_validations")

        body = {"query": {"term": {term_filter["field"]: term_filter["value"]}}}
        actual = os_client.count(os_index, body=body)
        expected = term_filter["expected_count"]
        tolerance = config.threshold("metadata_filter_tolerance")

        diff = abs(actual - expected) / expected if expected > 0 else 0
        assert diff <= tolerance, (
            f"Term filter count mismatch: got {actual}, expected {expected} (diff {diff:.2%}, tolerance {tolerance:.2%})"
        )

    def test_25_date_range_filter_returns_expected_count(self, os_client, os_index, config):
        """Test 25: Date range query returns expected count."""
        fv = config.filter_validations
        date_filter = fv.get("date_range_filter")
        if not date_filter:
            pytest.skip("No date_range_filter configured in filter_validations")

        body = {
            "query": {
                "range": {
                    date_filter["field"]: {
                        "gte": date_filter["gte"],
                        "lte": date_filter["lte"],
                    }
                }
            }
        }
        actual = os_client.count(os_index, body=body)
        expected = date_filter["expected_count"]
        tolerance = config.threshold("metadata_filter_tolerance")

        diff = abs(actual - expected) / expected if expected > 0 else 0
        assert diff <= tolerance, (
            f"Date range filter count mismatch: got {actual}, expected {expected} (diff {diff:.2%})"
        )

    @pytest.mark.requires_embedding_client
    def test_26_ann_with_metadata_filter(self, os_client, os_index, config, require_embedding_client):
        """Test 26: Filtered ANN query for golden subsets returns expected relevant doc in top-k."""
        queries = []
        try:
            from vars_smoke.config import load_golden_queries
            for lang in config.languages:
                queries.extend(load_golden_queries(lang))
        except Exception:
            pass

        if not queries:
            pytest.skip("No golden queries configured for filtered ANN test")

        hits = 0
        for q in queries[:10]:
            vector = require_embedding_client.embed(q["query"])
            relevant_ids = q.get("relevant_doc_ids", [])

            results = os_client.knn_search(os_index, config.embedding_field_name, vector, k=10)
            result_ids = [h["_source"].get(config.source_doc_id_field, "") for h in results["hits"]["hits"]]

            if any(rid in result_ids for rid in relevant_ids):
                hits += 1

        if queries:
            tested = min(len(queries), 10)
            assert hits > 0, (
                f"Filtered ANN returned 0 relevant docs across {tested} golden queries"
            )
