"""Semantic Meaning per Language Tests (Tests 17-20)

Aggregate retrieval metrics hide per-language collapse. These tests partition
every retrieval check by language.
"""
import pytest
from langdetect import detect, LangDetectException

from vars_smoke.config import load_golden_queries

pytestmark = [pytest.mark.index, pytest.mark.must_have, pytest.mark.run(order=7)]


def _compute_recall_at_k(results_doc_ids: list[str], relevant_doc_ids: list[str], k: int = 10) -> float:
    top_k = set(results_doc_ids[:k])
    relevant = set(relevant_doc_ids)
    if not relevant:
        return 1.0
    return len(top_k & relevant) / len(relevant)


def _compute_mrr_at_k(results_doc_ids: list[str], relevant_doc_ids: list[str], k: int = 10) -> float:
    relevant = set(relevant_doc_ids)
    for rank, doc_id in enumerate(results_doc_ids[:k], start=1):
        if doc_id in relevant:
            return 1.0 / rank
    return 0.0


class TestSemanticLanguage:

    def test_17_golden_recall_and_mrr_per_language(self, os_client, os_index, config):
        """Test 17: Every declared language clears per_language_recall_floor and mrr_floor."""
        if not config.has_passage_text:
            pytest.skip("No passage_text field configured in schema")
        recall_floor = config.threshold("per_language_recall_floor")
        mrr_floor = config.threshold("mrr_floor")
        failures = []

        for lang in config.languages:
            queries = load_golden_queries(lang)
            if not queries:
                continue

            recalls = []
            mrrs = []
            for q in queries:
                body = {
                    "query": {"match": {"passage_text": q["query"]}},
                    "_source": [config.source_doc_id_field],
                    "size": 10,
                }
                resp = os_client.search(os_index, body, size=10)
                result_ids = [h["_source"].get(config.source_doc_id_field, "") for h in resp["hits"]["hits"]]
                relevant_ids = q.get("relevant_doc_ids", [])

                recalls.append(_compute_recall_at_k(result_ids, relevant_ids))
                mrrs.append(_compute_mrr_at_k(result_ids, relevant_ids))

            avg_recall = sum(recalls) / len(recalls) if recalls else 0
            avg_mrr = sum(mrrs) / len(mrrs) if mrrs else 0

            if avg_recall < recall_floor:
                failures.append(f"{lang}: Recall@10 = {avg_recall:.3f} < floor {recall_floor}")
            if avg_mrr < mrr_floor:
                failures.append(f"{lang}: MRR@10 = {avg_mrr:.3f} < floor {mrr_floor}")

        if not any(load_golden_queries(lang) for lang in config.languages):
            pytest.skip("No golden queries configured for any language")

        assert not failures, (
            f"Per-language retrieval failures:\n" + "\n".join(failures)
        )

    def test_18_cross_lingual_alignment(self, os_client, os_index, config):
        """Test 18: Query in language A retrieves relevant document in language B."""
        if not config.has_passage_text:
            pytest.skip("No passage_text field configured in schema")
        queries = load_golden_queries("cross_lingual")
        if not queries:
            pytest.skip("No cross-lingual golden queries configured")

        hits = 0
        for q in queries:
            body = {
                "query": {"match": {"passage_text": q["query"]}},
                "_source": [config.source_doc_id_field],
                "size": 10,
            }
            resp = os_client.search(os_index, body, size=10)
            result_ids = [h["_source"].get(config.source_doc_id_field, "") for h in resp["hits"]["hits"]]
            relevant_ids = q.get("relevant_doc_ids", [])

            if any(rid in result_ids for rid in relevant_ids):
                hits += 1

        pass_rate = hits / len(queries) if queries else 0
        assert pass_rate >= 0.5, (
            f"Cross-lingual alignment: {hits}/{len(queries)} passed ({pass_rate:.2%})"
        )

    def test_19_language_detector_agrees_with_lang_field(self, sampled_chunks, config):
        """Test 19: langdetect on passage_text agrees with lang field. Disagreement < 5%."""
        if not config.has_passage_text:
            pytest.skip("No passage_text field configured in schema")
        tolerance = config.threshold("lang_detect_disagreement_tolerance")
        disagreements = 0
        checked = 0

        for chunk in sampled_chunks:
            text = chunk.get("passage_text", "")
            declared_lang = chunk.get("lang", "")
            if not text or not declared_lang or len(text) < 20:
                continue

            checked += 1
            try:
                detected = detect(text)
                if detected != declared_lang:
                    disagreements += 1
            except LangDetectException:
                pass

        if checked == 0:
            pytest.skip("No chunks with both passage_text and lang field")

        rate = disagreements / checked
        assert rate <= tolerance, (
            f"Language detection disagreement rate {rate:.2%} exceeds tolerance {tolerance:.2%} "
            f"({disagreements}/{checked} chunks)"
        )

    def test_20_analyze_per_language_produces_sensible_tokens(self, os_client, os_index, config):
        """Test 20: _analyze per language produces multi-character meaningful tokens."""
        sample_texts = {
            "en": "The court held that the defendant was liable for breach of contract.",
            "fr": "Le tribunal a jugé que le défendeur était responsable de la rupture du contrat.",
            "ja": "裁判所は被告が契約違反の責任を負うと判断した。",
            "zh": "法院认为被告应承担违约责任。",
            "ar": "رأت المحكمة أن المدعى عليه مسؤول عن خرق العقد.",
        }

        failures = []
        for lang_code, lang_config in config.languages.items():
            analyzer = lang_config.get("analyzer", "standard")
            text = sample_texts.get(lang_code, f"Sample text for {lang_code} analysis test.")

            try:
                result = os_client.analyze(os_index, analyzer, text)
                tokens = result.get("tokens", [])

                if not tokens:
                    failures.append(f"{lang_code} ({analyzer}): produced zero tokens")
                    continue

                token_texts = [t["token"] for t in tokens]
                single_char = sum(1 for t in token_texts if len(t) <= 1)

                if lang_code not in ("ja", "zh") and single_char > len(token_texts) * 0.5:
                    failures.append(
                        f"{lang_code} ({analyzer}): {single_char}/{len(token_texts)} tokens are single-char"
                    )
            except Exception as e:
                failures.append(f"{lang_code} ({analyzer}): _analyze failed: {e}")

        assert not failures, (
            f"Analyzer issues:\n" + "\n".join(failures)
        )
