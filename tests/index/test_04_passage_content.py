"""Passage vs Source Content Tests (Tests 12-16)

The most important category for an XML-chunked pipeline. Verifies the chunking step
preserved the semantics of the source documents.
"""
import re

import pytest
import tiktoken

pytestmark = [pytest.mark.index, pytest.mark.must_have, pytest.mark.run(order=6)]

XML_TAG_PATTERN = re.compile(
    r"<[a-zA-Z][^>]*>"    # opening/self-closing tags
    r"|</[a-zA-Z][^>]*>"  # closing tags
    r"|&(?:lt|gt|amp|quot|apos|nbsp);"  # common entity references
    r"|xmlns:[a-zA-Z]+"   # namespace prefixes
)

CITATION_PATTERN = re.compile(
    r"\d+\s+[A-Z][a-z]*\.?\s*(?:2d|3d|4th)?\s*\d+"  # e.g., "123 F.3d 456"
    r"|§\s*\d+[\.\-]\d+"                              # e.g., "§ 1983"
    r"|\d{4}\s+WL\s+\d+"                              # e.g., "2024 WL 123456"
)


class TestPassageContent:

    @pytest.mark.requires_manifest
    def test_12_content_coverage_ratio(self, os_client, os_index, config, require_manifest):
        """Test 12: Sum of chunk text per source / stripped XML text length between 0.95 and 1.10."""
        if not config.has_passage_text:
            pytest.skip("No passage_text field configured in schema")
        manifest = require_manifest
        coverage_min = config.threshold("content_coverage_min")
        coverage_max = config.threshold("content_coverage_max")

        sample_sources = manifest.records[:50]
        failures = []

        for record in sample_sources:
            if record.source_text_length == 0:
                continue

            body = {
                "query": {"term": {f"{config.source_doc_id_field}.keyword": record.source_doc_id}},
                "_source": ["passage_text"],
                "size": 10000,
            }
            resp = os_client.search(os_index, body, size=10000)
            hits = resp.get("hits", {}).get("hits", [])

            total_chunk_len = sum(len(h["_source"].get("passage_text", "")) for h in hits)
            ratio = total_chunk_len / record.source_text_length

            if ratio < coverage_min or ratio > coverage_max:
                failures.append(
                    f"{record.source_doc_id}: ratio={ratio:.3f} "
                    f"(chunks_len={total_chunk_len}, source_len={record.source_text_length})"
                )

        assert not failures, (
            f"Content coverage ratio out of range [{coverage_min}, {coverage_max}] "
            f"for {len(failures)} sources:\n" + "\n".join(failures[:10])
        )

    def test_13_no_xml_tag_leakage(self, sampled_chunks, config):
        """Test 13: Regex against 500 sampled chunks finds no residual XML tags."""
        if not config.has_passage_text:
            pytest.skip("No passage_text field configured in schema")
        leaks = []

        for i, chunk in enumerate(sampled_chunks):
            text = chunk.get("passage_text", "")
            matches = XML_TAG_PATTERN.findall(text)
            if matches:
                leaks.append(f"chunk {i}: found {matches[:3]}")

        assert not leaks, (
            f"XML tag leakage found in {len(leaks)} chunks:\n" + "\n".join(leaks[:10])
        )

    def test_14_round_trip_retrievability(self, os_client, os_index, config):
        """Test 14: Sample 50 chunks, extract distinctive phrase, match_phrase must return self in top 3."""
        if not config.has_passage_text:
            pytest.skip("No passage_text field configured in schema")
        n = config.sampling_param("round_trip_sample_size")
        pass_rate = config.threshold("round_trip_pass_rate")
        min_pass = int(n * pass_rate)

        chunks = os_client.sample_random_chunks(
            os_index, n=n, source_fields=["passage_text", "doc_guid"]
        )

        hits = 0
        for chunk in chunks:
            text = chunk.get("passage_text", "")
            guid = chunk.get("doc_guid", "")
            if not text or not guid:
                continue

            words = text.split()
            if len(words) < 8:
                hits += 1
                continue

            start = len(words) // 3
            phrase = " ".join(words[start : start + 6])

            body = {
                "query": {"match_phrase": {"passage_text": phrase}},
                "_source": ["doc_guid"],
                "size": 3,
            }
            resp = os_client.search(os_index, body, size=3)
            top_guids = [h["_source"].get("doc_guid") for h in resp.get("hits", {}).get("hits", [])]

            if guid in top_guids:
                hits += 1

        assert hits >= min_pass, (
            f"Round-trip retrievability: {hits}/{n} passed (need {min_pass})"
        )

    def test_15_citations_not_split_across_chunks(self, os_client, os_index, config, require_manifest):
        """Test 15: Citation spans lie wholly within a single chunk."""
        if not config.has_passage_text:
            pytest.skip("No passage_text field configured in schema")
        manifest = require_manifest
        sample_sources = manifest.records[:20]
        split_citations = []

        for record in sample_sources:
            body = {
                "query": {"term": {f"{config.source_doc_id_field}.keyword": record.source_doc_id}},
                "_source": ["passage_text", "doc_guid"],
                "size": 10000,
                "sort": [{"paragraph_number": {"order": "asc", "unmapped_type": "integer"}}],
            }
            resp = os_client.search(os_index, body, size=10000)
            hits = resp.get("hits", {}).get("hits", [])

            for i in range(len(hits) - 1):
                current_text = hits[i]["_source"].get("passage_text", "")
                next_text = hits[i + 1]["_source"].get("passage_text", "")

                if len(current_text) < 5:
                    continue

                tail = current_text[-50:]
                head = next_text[:50:]

                boundary = tail + " " + head
                citations_at_boundary = CITATION_PATTERN.findall(boundary)

                tail_citations = CITATION_PATTERN.findall(tail)
                head_citations = CITATION_PATTERN.findall(head)

                if len(citations_at_boundary) > len(tail_citations) + len(head_citations):
                    split_citations.append(
                        f"{record.source_doc_id} chunks {i}-{i+1}: "
                        f"citation split at boundary: ...{tail[-30:]}|{head[:30:]}..."
                    )

        assert not split_citations, (
            f"Citations split across chunk boundaries ({len(split_citations)}):\n"
            + "\n".join(split_citations[:10])
        )

    def test_16_no_chunk_exceeds_embedding_context_window(self, sampled_chunks, config):
        """Test 16: Max token count is below embedding model context limit for every chunk."""
        if not config.has_passage_text:
            pytest.skip("No passage_text field configured in schema")
        emb_config = config.embedding_config
        context_window = emb_config.get("context_window", 512)
        tokenizer_name = emb_config.get("tokenizer", "cl100k_base")

        try:
            enc = tiktoken.get_encoding(tokenizer_name)
        except Exception:
            enc = tiktoken.get_encoding("cl100k_base")

        oversized = []
        for i, chunk in enumerate(sampled_chunks):
            text = chunk.get("passage_text", "")
            token_count = len(enc.encode(text))
            if token_count > context_window:
                oversized.append(
                    f"chunk {i}: {token_count} tokens (limit {context_window})"
                )

        assert not oversized, (
            f"{len(oversized)} chunks exceed embedding context window:\n"
            + "\n".join(oversized[:10])
        )
