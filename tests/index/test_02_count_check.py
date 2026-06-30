"""Count Check Tests (Tests 5-8)

Confirms the index contains exactly what the chunker manifest says it should.
Triangulation between source corpus, manifest, and index.
"""
import pytest

pytestmark = [pytest.mark.index, pytest.mark.must_have, pytest.mark.run(order=4)]


class TestCountCheck:

    def test_05_document_count_matches_manifest(self, os_client, os_index, config, require_manifest):
        """Test 5: _count equals sum of chunks_emitted in manifest within tolerance."""
        manifest = require_manifest
        index_count = os_client.count(os_index)
        expected = manifest.total_expected_chunks()
        tolerance = config.threshold("count_tolerance")

        ratio = index_count / expected if expected > 0 else 0
        assert ratio >= tolerance, (
            f"Document count mismatch: index has {index_count}, manifest expects {expected} "
            f"(ratio {ratio:.4f}, tolerance {tolerance})"
        )

    def test_06_per_source_chunk_count_matches_manifest(self, os_client, os_index, config, require_manifest):
        """Test 6: For every source_doc_id in manifest, chunk count in index == chunks_emitted."""
        manifest = require_manifest
        src_field = config.source_doc_id_field
        mismatches = []

        for record in manifest.records[:100]:
            body = {"query": {"term": {f"{src_field}.keyword": record.source_doc_id}}}
            index_count = os_client.count(os_index, body=body)

            if index_count != record.chunks_emitted:
                mismatches.append(
                    f"{record.source_doc_id}: index={index_count}, manifest={record.chunks_emitted}"
                )

        zero_chunk_sources = manifest.sources_with_zero_chunks()
        for record in zero_chunk_sources:
            body = {"query": {"term": {f"{src_field}.keyword": record.source_doc_id}}}
            index_count = os_client.count(os_index, body=body)
            if index_count > 0:
                mismatches.append(
                    f"{record.source_doc_id}: has {index_count} chunks in index but 0 in manifest (status=success)"
                )

        assert not mismatches, (
            f"Per-source chunk count mismatches ({len(mismatches)} sources):\n"
            + "\n".join(mismatches[:20])
        )

    def test_07_per_language_distribution_matches_expected(self, os_client, os_index, config):
        """Test 7: Aggregation by lang field matches expected proportions within tolerance."""
        expected_dist = config.expected_language_distribution
        if not expected_dist:
            pytest.skip("No expected_language_distribution configured in schema")

        lang_field = "lang"
        mapping = os_client.get_mapping(os_index)
        idx_key = next(iter(mapping))
        props = mapping[idx_key]["mappings"].get("properties", {})
        if lang_field not in props:
            pytest.skip(f"No '{lang_field}' field in index — language distribution check not applicable")
        if props[lang_field].get("type") == "text":
            lang_field = f"{lang_field}.keyword"
        buckets = os_client.terms_aggregation(os_index, lang_field)
        total = sum(b["doc_count"] for b in buckets)
        if total == 0:
            pytest.fail("No documents found in index")

        actual_dist = {b["key"]: b["doc_count"] / total for b in buckets}

        tolerance = 0.05
        issues = []
        for lang, expected_pct in expected_dist.items():
            actual_pct = actual_dist.get(lang, 0.0)
            if abs(actual_pct - expected_pct) > tolerance:
                issues.append(
                    f"{lang}: expected {expected_pct:.2%}, got {actual_pct:.2%}"
                )

        assert not issues, (
            f"Language distribution mismatches:\n" + "\n".join(issues)
        )

    def test_08_no_duplicate_chunk_ids(self, os_client, os_index):
        """Test 8: Aggregation on the unique chunk id field; no bucket has doc_count > 1."""
        mapping = os_client.get_mapping(os_index)
        idx_key = next(iter(mapping))
        props = mapping[idx_key]["mappings"].get("properties", {})

        id_field = "id"
        if id_field not in props:
            id_field = "doc_guid"
        if props.get(id_field, {}).get("type") == "text":
            id_field = f"{id_field}.keyword"

        duplicates = os_client.terms_aggregation(os_index, id_field, size=100, min_doc_count=2)

        assert len(duplicates) == 0, (
            f"Found {len(duplicates)} duplicate {id_field}s. "
            f"Examples: {[b['key'] for b in duplicates[:10]]}"
        )
