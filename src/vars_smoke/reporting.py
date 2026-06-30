from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPORTS_DIR = Path(__file__).resolve().parent.parent.parent / "reports"


def save_json_report(index_name: str, results: dict[str, Any]) -> Path:
    REPORTS_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    path = REPORTS_DIR / f"{index_name}_{timestamp}.json"

    report = {
        "index": index_name,
        "timestamp": timestamp,
        "summary": {
            "total": results.get("total", 0),
            "passed": results.get("passed", 0),
            "failed": results.get("failed", 0),
            "skipped": results.get("skipped", 0),
        },
        "tests": results.get("tests", []),
    }

    with open(path, "w") as f:
        json.dump(report, f, indent=2, default=str)

    return path


# ---------------------------------------------------------------------------
# Test metadata registry — maps test node IDs to display metadata
# ---------------------------------------------------------------------------

TEST_REGISTRY: list[dict[str, str]] = [
    # Suite A: Infrastructure Pre-Flight
    {"id": "A1", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "Golden AMI Lambda returns valid AMI", "desc": "Invokes the get-latest-golden-ami Lambda and checks the response contains a valid AMI ID (ami-[0-9a-f]+). EMR clusters are launched using this golden AMI. If the Lambda is broken or returns an invalid AMI, cluster creation fails at the very start of a workflow.", "file": "tests/infra/test_preflight.py", "node_match": "test_a1_golden_ami_lambda", "priority": "must-have"},
    {"id": "A2", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "Bootstrap scripts exist in S3", "desc": "Runs S3 HeadObject on each bootstrap script URI and asserts ContentLength > 0. Bootstrap scripts run on every EMR node at startup to install dependencies and configure Spark. If a script is missing or empty, the cluster starts but jobs fail with cryptic errors.", "file": "tests/infra/test_preflight.py", "node_match": "test_a2_bootstrap_scripts", "priority": "must-have"},
    {"id": "A3", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "Spark JAR (CodeObjectKey) exists", "desc": "S3 HeadObject on the main Scala Spark application JAR. Without it, the EMR step submission fails immediately. This catches deployment issues where CI/CD didn't upload the artifact, wrong version path, or artifact bucket permissions changed.", "file": "tests/infra/test_preflight.py", "node_match": "test_a3_spark_jar", "priority": "must-have"},
    {"id": "A4", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "Python code package exists", "desc": "S3 HeadObject for dependencies.zip, requirements.tar.gz, and PySpark driver scripts. PySpark jobs need both the driver and Python dependencies shipped to the cluster. Missing any of these causes ModuleNotFoundError or FileNotFoundError at runtime.", "file": "tests/infra/test_preflight.py", "node_match": "test_a4_python_code", "priority": "must-have"},
    {"id": "A5", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "IAM roles valid and assumable", "desc": "Calls IAM GetRole for the EMR service role and EC2 instance profile role. EMR needs both roles to launch. If either is deleted, renamed, or has its trust policy broken, RunJobFlow fails with access denied. Common breakage after IAM policy reviews.", "file": "tests/infra/test_preflight.py", "node_match": "test_a5_iam_roles", "priority": "must-have"},
    {"id": "A6", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "Private subnets have available IPs", "desc": "Calls EC2 DescribeSubnets and asserts each has > 50 available IP addresses. EMR clusters need IPs for every node. If a subnet is nearly exhausted by other services (ECS, Lambda ENIs, other clusters), cluster creation fails with InsufficientFreeAddressesInSubnet.", "file": "tests/infra/test_preflight.py", "node_match": "test_a6_private_subnets", "priority": "must-have"},
    {"id": "A7", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "SageMaker models exist", "desc": "Calls SageMaker DescribeModel for each configured model. The pipeline uses SageMaker Batch Transform to generate embeddings. If the model is deleted or renamed, Batch Transform jobs fail. Catches model lifecycle issues where someone cleaned up 'unused' models.", "file": "tests/infra/test_preflight.py", "node_match": "test_a7_sagemaker", "priority": "must-have"},
    {"id": "A8", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "ECR images pullable", "desc": "Calls ECR DescribeImages to verify container images exist and are pullable. If EMR or Batch Transform uses custom Docker containers, this verifies images haven't been deleted or tags overwritten. Skipped when no ECR images are configured.", "file": "tests/infra/test_preflight.py", "node_match": "test_a8_ecr_images", "priority": "must-have"},
    {"id": "A9", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "OpenSearch clusters reachable", "desc": "Reads credentials from Secrets Manager, sends GET /_cluster/health to each OpenSearch endpoint, and asserts health is green or yellow. Falls back to DNS resolution for VPC-only endpoints. OpenSearch is the final destination for all indexed data; if it's down, the entire load step fails.", "file": "tests/infra/test_preflight.py", "node_match": "test_a9_opensearch", "priority": "must-have"},
    {"id": "A10", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "Metadata JSON files readable", "desc": "Reads metadata.json files from S3 and asserts required keys (lastSuccessPath, newPath, deltaPath) exist and are non-empty. These files coordinate the delta processing pipeline. lastSuccessPath points to the previous output, newPath is the current run location, deltaPath is where delta comparison writes. Corruption here breaks the pipeline.", "file": "tests/infra/test_preflight.py", "node_match": "test_a10_metadata_json", "priority": "must-have"},
    {"id": "A11", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "read-json Lambda exists and responds", "desc": "Invokes the read-json Lambda with a test payload pointing to a real S3 path and asserts no errorMessage. This Lambda is used by Step Functions workflows to read configuration and metadata JSON files. If broken, workflows can't read their own configuration and fail at the orchestration layer.", "file": "tests/infra/test_preflight.py", "node_match": "test_a11_read_json", "priority": "must-have"},
    {"id": "A12", "suite": "A", "suite_name": "Infrastructure Pre-Flight", "name": "activity-result-message-sender Lambda exists", "desc": "Calls Lambda GetFunction and asserts the function exists with State=Active. This Lambda sends completion notifications back to the orchestrator after each workflow step. If missing or inactive, Step Functions activities hang indefinitely waiting for a callback that never comes.", "file": "tests/infra/test_preflight.py", "node_match": "test_a12_activity_result", "priority": "must-have"},

    # Suite B: Data Integrity
    {"id": "B1", "suite": "B", "suite_name": "Data Integrity", "name": "Spark job output non-empty & schema matches", "desc": "Asserts non-empty .parquet files exist at the spark_output S3 prefix. If expected_columns are configured, verifies they exist in the Parquet schema via footer-only byte-range reads. Catches silent Spark failures where the job 'succeeds' but produces empty or malformed output.", "file": "tests/data_integrity/test_data_integrity.py", "node_match": "test_b1_spark_job", "priority": "must-have"},
    {"id": "B2", "suite": "B", "suite_name": "Data Integrity", "name": "Delta compare produces subfolders", "desc": "S3 ListObjectsV2 for adds/, updates/, deletes/ subfolders under the delta_compare prefix. The delta compare step identifies what changed between the current and previous run. If any subfolder is missing, downstream steps can't apply incremental updates correctly.", "file": "tests/data_integrity/test_data_integrity.py", "node_match": "test_b2_delta_compare", "priority": "must-have"},
    {"id": "B3", "suite": "B", "suite_name": "Data Integrity", "name": "Combined output count matches", "desc": "Asserts the combined/ output has at least as many data files as adds/ + updates/. The combined output merges new and updated records for loading into OpenSearch. If it's empty or undersized, records are silently lost during the load step.", "file": "tests/data_integrity/test_data_integrity.py", "node_match": "test_b3_combined_output", "priority": "must-have"},
    {"id": "B4", "suite": "B", "suite_name": "Data Integrity", "name": "Batch Transform output has valid embeddings", "desc": "Asserts non-empty data files at the batch_transform prefix. If Parquet output, also verifies the embedding field exists in the schema. Catches Batch Transform failures where the job completes but produces no output, or output missing the embedding column entirely.", "file": "tests/data_integrity/test_data_integrity.py", "node_match": "test_b4_batch_transform", "priority": "must-have"},
    {"id": "B5", "suite": "B", "suite_name": "Data Integrity", "name": "OpenSearch pre-load count validation", "desc": "Compares the staged record count from S3 against the current OpenSearch index doc count before loading. Asserts current < staged. Prevents double-loading scenarios where the index already contains this data from a previous failed-then-retried run.", "file": "tests/data_integrity/test_data_integrity.py", "node_match": "test_b5_opensearch_preload", "priority": "must-have"},
    {"id": "B6", "suite": "B", "suite_name": "Data Integrity", "name": "OpenSearch post-load count matches", "desc": "After the load step, GETs /_count on the index and compares with expected_doc_count. Asserts an exact match. Catches partial loads where some bulk requests failed silently, or duplicate loads that inflated the count.", "file": "tests/data_integrity/test_data_integrity.py", "node_match": "test_b6_opensearch_postload", "priority": "must-have"},
    {"id": "B7", "suite": "B", "suite_name": "Data Integrity", "name": "Master copy created successfully", "desc": "S3 ListObjectsV2 on the masterCopyPath and asserts at least one file exists. The master copy is the golden snapshot used for rollback. If it's missing, a failed future run cannot be rolled back and manual intervention is required.", "file": "tests/data_integrity/test_data_integrity.py", "node_match": "test_b7_master_copy", "priority": "must-have"},

    # Suite Index: Index Structure (1-4)
    {"id": "1", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Index Structure", "name": "Required fields present with correct types", "desc": "Verifies all required fields from the index schema (passage_text, passage_embedding, doc_guid, source_doc_id, lang) exist in the OpenSearch mapping with the correct declared types (text, knn_vector, keyword). Wrong configuration here cascades into silent failures downstream.", "file": "tests/index/test_01_index_structure.py", "node_match": "test_01_required_fields", "priority": "must-have"},
    {"id": "2", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Index Structure", "name": "passage_embedding knn_vector config", "desc": "Confirms passage_embedding is knn_vector type with correct dimension (e.g., 768) and similarity space (l2/cosine). A dimension mismatch means queries return garbage results. A space_type mismatch means similarity scores are computed incorrectly, degrading ranking quality.", "file": "tests/index/test_01_index_structure.py", "node_match": "test_02_passage_embedding", "priority": "must-have"},
    {"id": "3", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Index Structure", "name": "Per-language analyzers on passage_text", "desc": "Verifies every declared language has its analyzer mapped on the passage_text field or sub-fields (e.g., french analyzer for 'fr', kuromoji for 'ja'). Without proper analyzers, BM25 lexical search degrades significantly for non-English content.", "file": "tests/index/test_01_index_structure.py", "node_match": "test_03_per_language_analyzers", "priority": "must-have"},
    {"id": "4", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Index Structure", "name": "KNN enabled & HNSW parameters", "desc": "Asserts index.knn=true is set and HNSW parameters (m, ef_construction) match the build profile. If knn is disabled, vector search silently returns no results. Wrong HNSW parameters affect recall/latency trade-off at query time.", "file": "tests/index/test_01_index_structure.py", "node_match": "test_04_knn_enabled", "priority": "must-have"},

    # Count Checks (5-8)
    {"id": "5", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Count Checks", "name": "Document count matches manifest", "desc": "Compares the OpenSearch _count against the sum of chunks_emitted in the chunker manifest within a configurable tolerance (default 99.9%). A significant shortfall means chunks were lost during indexing. Excess means duplicates were introduced.", "file": "tests/index/test_02_count_check.py", "node_match": "test_05_document_count", "priority": "must-have"},
    {"id": "6", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Count Checks", "name": "Per-source chunk count matches manifest", "desc": "For each source_doc_id in the manifest (first 100), verifies the chunk count in the index matches chunks_emitted. Also checks zero-chunk sources have no stale data. Catches per-document indexing failures that aggregate counts would miss.", "file": "tests/index/test_02_count_check.py", "node_match": "test_06_per_source", "priority": "must-have"},
    {"id": "7", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Count Checks", "name": "Per-language distribution matches expected", "desc": "Aggregates documents by lang field and compares against expected proportions within 5% tolerance. Detects scenarios where an entire language was dropped during processing (e.g., French content not indexed) or a language filter was misconfigured.", "file": "tests/index/test_02_count_check.py", "node_match": "test_07_per_language_distribution", "priority": "must-have"},
    {"id": "8", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Count Checks", "name": "No duplicate doc_guids", "desc": "Aggregates on doc_guid and asserts no bucket has doc_count > 1. Duplicate doc_guids mean the same chunk was indexed twice, inflating search results and wasting storage. Common cause: retry logic without deduplication.", "file": "tests/index/test_02_count_check.py", "node_match": "test_08_no_duplicate", "priority": "must-have"},

    # Embedding Field (9-11)
    {"id": "9", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Embedding Field", "name": "Sample vectors correct dim & finite norm", "desc": "Samples 500 random chunks and verifies each passage_embedding has the correct dimension, contains only finite values (no NaN/Inf), and has a non-zero L2 norm. Zero vectors or wrong dimensions cause kNN search to return incorrect or empty results.", "file": "tests/index/test_03_embedding_field.py", "node_match": "test_09_sample_vectors", "priority": "must-have"},
    {"id": "10", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Embedding Field", "name": "Self-recall returns self at rank 1", "desc": "Re-embeds 20 random chunks via SageMaker, runs kNN search, and asserts the original chunk is returned at rank 1 with >= 95% success rate. This is the highest-signal test for detecting embedding pipeline bugs (wrong model version, truncated text, stale vectors).", "file": "tests/index/test_03_embedding_field.py", "node_match": "test_10_self_recall", "priority": "must-have"},
    {"id": "11", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Embedding Field", "name": "Per-language self-recall", "desc": "Runs the self-recall test independently for every declared language and asserts each meets the 95% floor. Aggregate metrics hide per-language collapse where one language's embeddings are completely broken while others are fine.", "file": "tests/index/test_03_embedding_field.py", "node_match": "test_11_per_language_self_recall", "priority": "must-have"},

    # Passage Content (12-16)
    {"id": "12", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Passage Content", "name": "Content coverage ratio", "desc": "For 50 source documents, compares the sum of chunk text length against the original stripped XML text length. Asserts the ratio is between 0.95 and 1.10. Detects chunking bugs that silently drop content (ratio < 0.95) or duplicate content (ratio > 1.10).", "file": "tests/index/test_04_passage_content.py", "node_match": "test_12_content_coverage", "priority": "must-have"},
    {"id": "13", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Passage Content", "name": "No XML tag leakage", "desc": "Regex-scans 500 sampled chunks for residual XML tags, entity references (&lt;, &amp;), and namespace prefixes. XML leakage degrades embedding quality (model encodes markup noise) and produces ugly snippets in search results.", "file": "tests/index/test_04_passage_content.py", "node_match": "test_13_no_xml", "priority": "must-have"},
    {"id": "14", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Passage Content", "name": "Round-trip retrievability", "desc": "Samples 50 chunks, extracts a distinctive 6-word phrase from each, runs a match_phrase query, and asserts the original chunk appears in the top 3 results. Tests that content is both indexed and retrievable via lexical search. Pass rate must exceed 96%.", "file": "tests/index/test_04_passage_content.py", "node_match": "test_14_round_trip", "priority": "must-have"},
    {"id": "15", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Passage Content", "name": "Citations not split across chunks", "desc": "Examines chunk boundaries for 20 source documents and detects legal citations (e.g., '123 F.3d 456', '2024 WL 123456') that span across two consecutive chunks. Split citations break citation linking and produce incomplete search snippets.", "file": "tests/index/test_04_passage_content.py", "node_match": "test_15_citations", "priority": "must-have"},
    {"id": "16", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Passage Content", "name": "No chunk exceeds embedding context window", "desc": "Tokenizes every sampled chunk using the configured tokenizer (cl100k_base) and asserts the token count is below the embedding model's context window (default 512). Oversized chunks get silently truncated by the embedding model, losing end-of-chunk content from the vector representation.", "file": "tests/index/test_04_passage_content.py", "node_match": "test_16_no_chunk_exceeds", "priority": "must-have"},

    # Semantic Language (17-20)
    {"id": "17", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Semantic Language", "name": "Golden Recall@10 & MRR@10 per language", "desc": "Runs golden query sets per language, computes Recall@10 and MRR@10, and asserts each language meets the configured floors. Golden queries are curated question-answer pairs with known relevant documents. Catches language-specific retrieval regressions after reindexing.", "file": "tests/index/test_05_semantic_language.py", "node_match": "test_17_golden_recall", "priority": "must-have"},
    {"id": "18", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Semantic Language", "name": "Cross-lingual alignment", "desc": "Queries in one language (e.g., English) and asserts relevant documents in another language (e.g., French) appear in the top 10 results. Verifies the multilingual embedding model produces aligned vector representations across languages. >= 50% pass rate required.", "file": "tests/index/test_05_semantic_language.py", "node_match": "test_18_cross_lingual", "priority": "must-have"},
    {"id": "19", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Semantic Language", "name": "Language detector agrees with lang field", "desc": "Runs langdetect on passage_text and compares with the declared lang field. Disagreement must be < 5%. High disagreement means the language tagging pipeline is broken, which causes wrong analyzers to be applied and degrades search quality for affected documents.", "file": "tests/index/test_05_semantic_language.py", "node_match": "test_19_language_detector", "priority": "must-have"},
    {"id": "20", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Semantic Language", "name": "_analyze per language produces sensible tokens", "desc": "Calls the OpenSearch _analyze endpoint with sample text for each language and verifies tokens are meaningful (not > 50% single-character for non-CJK languages). Catches misconfigured analyzers that tokenize everything into single characters, destroying term-level matching.", "file": "tests/index/test_05_semantic_language.py", "node_match": "test_20_analyze", "priority": "must-have"},

    # Metadata Fields (21-26)
    {"id": "21", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Metadata Fields", "name": "Required metadata populated", "desc": "Checks that required structural metadata fields (source_doc_id, lang, case_id, opinion_id, etc.) are present and non-empty on 100% of sampled chunks. Missing metadata means filter queries fail silently, returning incomplete result sets.", "file": "tests/index/test_06_metadata_fields.py", "node_match": "test_21_required_metadata", "priority": "must-have"},
    {"id": "22", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Metadata Fields", "name": "paragraph_number monotonic within opinion", "desc": "Verifies paragraph_number is strictly increasing within each opinion_id for 20 sampled opinions. Non-monotonic paragraph numbers break passage ordering in the UI and can cause citation rendering errors when chunks are reassembled for display.", "file": "tests/index/test_06_metadata_fields.py", "node_match": "test_22_paragraph_number", "priority": "must-have"},
    {"id": "23", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Metadata Fields", "name": "No orphan chunks", "desc": "Scrolls all source_doc_id values in the index and verifies each exists in the chunker manifest. Orphan chunks (present in index but not in manifest) indicate stale data from a previous run that wasn't cleaned up, or a partial re-index that left behind old records.", "file": "tests/index/test_06_metadata_fields.py", "node_match": "test_23_no_orphan", "priority": "must-have"},
    {"id": "24", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Metadata Fields", "name": "Term filter returns expected count", "desc": "Runs a term filter query on a known field/value pair and asserts the hit count is within 1% of expected. Validates that keyword fields are correctly indexed and searchable. A large deviation means the field was mapped as text instead of keyword, or data is missing.", "file": "tests/index/test_06_metadata_fields.py", "node_match": "test_24_term_filter", "priority": "must-have"},
    {"id": "25", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Metadata Fields", "name": "Date range filter returns expected count", "desc": "Runs a date range query and asserts the result count is within tolerance. Validates that date fields are correctly parsed and indexed. Catches format mismatches where dates are stored as strings instead of date type, causing range queries to miss records.", "file": "tests/index/test_06_metadata_fields.py", "node_match": "test_25_date_range", "priority": "must-have"},
    {"id": "26", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Metadata Fields", "name": "ANN with metadata filter", "desc": "Runs kNN vector search with metadata filters using golden queries and asserts at least one relevant document appears in the top-k. Tests the combination of semantic search with structured filters, which is the primary production query pattern.", "file": "tests/index/test_06_metadata_fields.py", "node_match": "test_26_ann_with_metadata", "priority": "must-have"},

    # Hybrid Resilience (27-28)
    {"id": "27", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Hybrid Resilience", "name": "Hybrid recall meets or exceeds components", "desc": "Compares Hybrid Recall@10 (BM25 + kNN via bool/should) against individual lexical and ANN recall for golden queries. Hybrid must be >= max(lexical, ANN). If hybrid is worse, the fusion logic is destructive rather than additive, indicating a scoring or normalization bug.", "file": "tests/index/test_07_hybrid_resilience.py", "node_match": "test_27_hybrid_recall", "priority": "must-have"},
    {"id": "28", "suite": "IX", "suite_name": "Index Validation", "subgroup": "Hybrid Resilience", "name": "Malformed queries return valid response", "desc": "Sends edge-case queries (empty query, 2000-word query, special chars like XSS payloads, wrong-dimension vector) and asserts valid responses with no 5xx errors or timeouts. Ensures the index handles production traffic edge cases gracefully without crashing.", "file": "tests/index/test_07_hybrid_resilience.py", "node_match": "test_28_malformed", "priority": "must-have"},

    # Suite C: Orchestrator
    {"id": "C1", "suite": "C", "suite_name": "Orchestrator", "name": "Novus API reachable", "desc": "HTTP GET to the Novus API endpoint and asserts a 200 response containing a non-empty Practice Area GUID list. The orchestrator uses these GUIDs to determine which practice areas to process. If the API is down, workflow execution cannot determine its scope.", "file": "tests/orchestrator/test_orchestrator.py", "node_match": "test_c1_novus", "priority": "must-have"},
    {"id": "C2", "suite": "C", "suite_name": "Orchestrator", "name": "case-keycite sub-workflows receive correct input", "desc": "Inspects the Step Functions state machine definition for case-keycite and confirms that runDatetime and correlationId are forwarded to Case Metadata and Case Passage child state machine invocations. Missing parameters cause child workflows to fail or produce untracked output.", "file": "tests/orchestrator/test_orchestrator.py", "node_match": "test_c2_case_keycite", "priority": "must-have"},
    {"id": "C3", "suite": "C", "suite_name": "Orchestrator", "name": "statute-workflow sub-workflows trigger correctly", "desc": "Verifies Statute Passage and Statute Metadata Step Functions state machines exist and are in ACTIVE status. If a state machine is DELETING or doesn't exist, the parent orchestrator will fail when it tries to invoke the child workflow.", "file": "tests/orchestrator/test_orchestrator.py", "node_match": "test_c3_statute", "priority": "must-have"},
    {"id": "C4", "suite": "C", "suite_name": "Orchestrator", "name": "regulation-workflow sub-workflows trigger correctly", "desc": "Verifies Regulation Passage and Regulation Metadata Step Functions state machines exist and are in ACTIVE status. Same rationale as C3 but for the regulation content type workflow.", "file": "tests/orchestrator/test_orchestrator.py", "node_match": "test_c4_regulation", "priority": "must-have"},

    # Suite D-G: Nice-to-Have (Phase 2)
    {"id": "D1", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Performance & Resources", "name": "EC2 instance type availability", "desc": "Calls ec2:DescribeInstanceTypeOfferings for required instance types (m6a.4xlarge, m6a.8xlarge). Detects capacity issues in the target AZ before cluster launch fails. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_d1_ec2_instance", "priority": "nice-to-have"},
    {"id": "D2", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Performance & Resources", "name": "SageMaker service quota", "desc": "Verifies enough ml.g4dn.xlarge capacity exists for max concurrent Batch Transform jobs. Prevents quota-exceeded failures mid-pipeline. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_d2_sagemaker", "priority": "nice-to-have"},
    {"id": "D3", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Performance & Resources", "name": "S3 bucket lifecycle policies", "desc": "Checks s3:GetBucketLifecycleConfiguration on temp buckets to ensure old intermediate data is being cleaned up automatically. Prevents storage cost creep. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_d3_s3_bucket", "priority": "nice-to-have"},
    {"id": "D4", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Performance & Resources", "name": "EMR cluster cost estimation", "desc": "Estimates max hourly cost given the current scaling configuration (instance types, counts, spot vs on-demand). Alerts if a config change would significantly increase costs. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_d4_emr_cluster", "priority": "nice-to-have"},
    {"id": "D5", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Performance & Resources", "name": "Spark shuffle partition validation", "desc": "Compares configured spark.sql.shuffle.partitions against data size to detect over/under-partitioning. Too few partitions cause OOM; too many cause excessive small-file overhead. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_d5_spark_shuffle", "priority": "nice-to-have"},
    {"id": "E1", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Cross-Workflow Consistency", "name": "OpenSearch index identifier consistency", "desc": "Compares QA and Prod OpenSearch index identifiers across all workflows to detect environment-specific config drift that could cause data to land in the wrong index. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_e1_opensearch_index", "priority": "nice-to-have"},
    {"id": "E2", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Cross-Workflow Consistency", "name": "Bootstrap script version consistency", "desc": "Verifies all workflows use the same EMR release label and bootstrap scripts. Version skew between workflows causes subtle runtime differences and hard-to-debug failures. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_e2_bootstrap", "priority": "nice-to-have"},
    {"id": "E3", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Cross-Workflow Consistency", "name": "Correlation ID propagation", "desc": "Verifies correlationId flows through all sub-workflows end-to-end. Without it, tracing a failed run across multiple state machines and log groups becomes extremely difficult. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_e3_correlation", "priority": "nice-to-have"},
    {"id": "E4", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Cross-Workflow Consistency", "name": "S3 cleanup Lambda validation", "desc": "Invokes the s3-cleanup-old-runs Lambda with a dry-run flag and verifies it correctly identifies runs to delete based on number_of_runs_to_leave. Prevents accidental deletion of active run data. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_e4_s3_cleanup", "priority": "nice-to-have"},
    {"id": "F1", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Disaster Recovery", "name": "Rollback data generation", "desc": "Runs the RollbackCurrentLoadDriver on a test dataset and verifies rollback artifacts are produced correctly. Validates that disaster recovery is actually functional before you need it. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_f1_rollback", "priority": "nice-to-have"},
    {"id": "F2", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Disaster Recovery", "name": "Previous master copy intact", "desc": "Verifies the prior run's master copy still exists in S3 before the current run overwrites it. If missing, rollback to the previous version is impossible. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_f2_previous_master", "priority": "nice-to-have"},
    {"id": "F3", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Disaster Recovery", "name": "GCS notification retry handling", "desc": "Simulates an activity-result-message-sender Lambda failure and verifies the retry mechanism fires correctly. Tests that transient failures don't cause workflows to hang indefinitely. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_f3_gcs_notification", "priority": "nice-to-have"},
    {"id": "G1", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Content Validation", "name": "Primary key uniqueness", "desc": "Checks that id or sentence_id columns have no duplicates in output Parquet files. Duplicates cause double-indexing and inflate search results. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_g1_primary_key", "priority": "nice-to-have"},
    {"id": "G2", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Content Validation", "name": "Embedding dimension consistency", "desc": "Verifies all vectors in a Batch Transform output batch have the same dimension. Dimension mismatches within a batch indicate a corrupted model or input parsing error. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_g2_embedding", "priority": "nice-to-have"},
    {"id": "G3", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Content Validation", "name": "No null passage_text", "desc": "Asserts filter(col('passage_text').isNull).count() == 0 in output data. Null passage text produces zero-vectors from the embedding model and wastes index space with unsearchable records. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_g3_no_null", "priority": "nice-to-have"},
    {"id": "G4", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Content Validation", "name": "RAS event bucket accessibility", "desc": "S3 ListObjectsV2 on ras-event-* buckets to verify the pipeline can read RAS event data. If bucket permissions changed, event-driven workflows fail silently. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_g4_ras_event", "priority": "nice-to-have"},
    {"id": "G5", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Content Validation", "name": "OpenAI LLM proxy connectivity", "desc": "HTTP GET to the internal LLM proxy endpoints and asserts 200. Used by downstream features that leverage LLMs for synopsis generation or query expansion. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_g5_openai", "priority": "nice-to-have"},
    {"id": "G6", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Content Validation", "name": "GCS entitlement endpoint reachable", "desc": "HTTP GET to the GCS entitlement endpoint and asserts 200. Entitlement checks determine which content is accessible. If unreachable, content may be incorrectly restricted or exposed. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_g6_gcs_entitlement", "priority": "nice-to-have"},
    {"id": "G7", "suite": "P2", "suite_name": "Phase 2: Nice-to-Have", "subgroup": "Content Validation", "name": "Report email recipients non-empty", "desc": "Validates that QaReportRecipients and ProdWLReportRecipients configs are non-empty. If empty, pipeline completion/failure notifications go nowhere and failures are only discovered when someone manually checks. Phase 2: not yet implemented.", "file": "tests/nice_to_have/test_nice_to_have.py", "node_match": "test_g7_report_email", "priority": "nice-to-have"},
]


# ---------------------------------------------------------------------------
# Triage hints — actionable next-step for each failing test
# ---------------------------------------------------------------------------

TRIAGE_HINTS: dict[str, str] = {
    "1": "Check the index schema YAML — a required field may have been renamed or removed from the mapping template.",
    "2": "Verify the embedding model dimension matches the index template. If you changed models, rebuild the index.",
    "3": "Add per-language sub-field analyzers to the index template (e.g., 'brazilian' for pt, 'kuromoji' for ja).",
    "4": "Check the index template for index.knn=true and correct HNSW m/ef_construction values.",
    "5": "Document count gap means chunks were lost during bulk indexing. Check for bulk API errors in the indexing logs.",
    "6": "Some source documents have a different chunk count than expected. Check the chunker logs for partial failures on those doc IDs.",
    "7": "A language is over- or under-represented. Check if the chunker is filtering or mistagging documents by language.",
    "8": "Duplicate chunk IDs found. Check bulk indexing retry logic — retries without deduplication cause this.",
    "9": "Some vectors are zero, NaN, or wrong dimension. Check the embedding service logs for errors during indexing.",
    "10": "Self-recall failure means the embedding model at query time differs from index time, or vectors were corrupted during indexing.",
    "11": "A specific language fails self-recall. The multilingual model may be weak on that language, or those chunks were embedded with a different model.",
    "12": "Content coverage is out of range. Ratio < 0.95 means the chunker dropped content; > 1.10 means duplicate text.",
    "13": "XML tags leaked into passage_text. Fix the chunker's XML stripping logic — residual tags degrade BM25 and embedding quality.",
    "14": "Round-trip retrievability is low. Check if the analyzer tokenizes the query language correctly (e.g., use 'brazilian' analyzer for Portuguese).",
    "15": "Legal citations are split across chunk boundaries. Adjust the chunker to keep citation patterns within a single chunk.",
    "16": "Chunks exceed the embedding model's context window. Reduce max chunk size in the chunker config, or use a model with a larger context window.",
    "17": "Per-language recall is below the floor. Check golden queries are up-to-date and the analyzer is correct for that language.",
    "18": "Cross-lingual retrieval failed. The embedding model may not produce aligned vectors across the tested language pair.",
    "19": "Language detection disagrees with the lang field. The chunker may be inheriting xml:lang incorrectly from parent elements.",
    "20": "The analyzer produces mostly single-character tokens. Verify the correct analyzer is declared and actually firing for that language.",
    "21": "Required metadata fields are missing on some chunks. Check the upstream pipeline for null handling on those fields.",
    "22": "Paragraph numbers are not monotonic. The chunker or indexing step is reordering or duplicating paragraphs.",
    "23": "Orphan chunks found — source_doc_ids in the index that aren't in the manifest. A previous re-index may have left stale data.",
    "24": "Term filter count is off. Verify the field is mapped as keyword (not text) and the expected_count in the schema is current.",
    "25": "Date range filter count is off. Verify the date field is mapped as 'date' type (not text/keyword) in the index template.",
    "26": "Filtered ANN returned no relevant docs. Check that metadata filter fields are keyword-typed and golden query doc IDs are correct.",
    "27": "Hybrid recall is worse than individual components. Check fusion weights, RRF parameters, or score normalization config.",
    "28": "The index crashed on an edge-case query. Check OpenSearch logs for the specific query pattern that caused the error.",
}


def _match_result(node_id: str, registry_entry: dict) -> bool:
    return registry_entry["node_match"] in node_id.lower()


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# ---------------------------------------------------------------------------
# Previous run comparison
# ---------------------------------------------------------------------------

_PREV_REPORT_PATTERN = re.compile(
    r'<div class="test-id">([^<]+)</div>.*?class="status status-(pass|fail|skip|notrun)"',
    re.DOTALL,
)


def _parse_previous_report(index_name: str) -> dict[str, str] | None:
    """Find the most recent prior report for the same index and extract test outcomes."""
    if not index_name or not REPORTS_DIR.exists():
        return None
    prefix = f"test_report_{index_name}_"
    candidates = sorted(
        [p for p in REPORTS_DIR.glob(f"{prefix}*.html") if p.name != "latest_report.html"],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if len(candidates) < 2:
        return None
    prev_path = candidates[1]
    try:
        content = prev_path.read_text(encoding="utf-8")
    except Exception:
        return None
    outcomes: dict[str, str] = {}
    for m in _PREV_REPORT_PATTERN.finditer(content):
        test_id = m.group(1).strip()
        status = m.group(2)
        outcomes[test_id] = status
    return outcomes if outcomes else None


# ---------------------------------------------------------------------------
# HTML report generation
# ---------------------------------------------------------------------------

def generate_html_report(
    test_results: list[dict[str, Any]],
    duration: float,
    index_name: str = "",
    environment: str = "",
    os_index: str = "",
) -> Path:
    REPORTS_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now(timezone.utc)

    # Parse previous report for comparison
    prev_outcomes = _parse_previous_report(index_name)

    result_map: dict[str, dict] = {}
    for r in test_results:
        for entry in TEST_REGISTRY:
            if _match_result(r["nodeid"], entry):
                result_map[entry["id"]] = r
                break

    passed = sum(1 for r in test_results if r["outcome"] == "passed")
    failed = sum(1 for r in test_results if r["outcome"] == "failed")
    skipped = sum(1 for r in test_results if r["outcome"] == "skipped")
    errored = sum(1 for r in test_results if r["outcome"] == "error")
    total_run = len(test_results)

    suites_order = [
        ("A", "Infrastructure Pre-Flight", "Tests A1-A12: Validate AWS dependencies before workflow execution.", "rgba(45, 212, 191, 0.15)", "var(--teal)"),
        ("B", "Data Integrity", "Tests B1-B7: Validate data flow after each processing step.", "rgba(251, 146, 60, 0.15)", "var(--orange)"),
        ("IX", "Index Validation", "Tests 1-28: End-to-end index quality validation.", "rgba(56, 189, 248, 0.15)", "var(--accent)"),
        ("C", "Orchestrator", "Tests C1-C4: Validate orchestrator workflows.", "rgba(244, 114, 182, 0.15)", "var(--pink)"),
        ("P2", "Phase 2: Nice-to-Have", "Tests D-G: Performance, consistency, DR, content validation.", "rgba(251, 191, 36, 0.15)", "var(--yellow)"),
    ]

    # --- Helper functions ---

    def _status_html(entry: dict) -> str:
        r = result_map.get(entry["id"])
        if r is None:
            return '<span class="status status-notrun">&#9711; Not Run</span>'
        outcome = r["outcome"]
        if outcome == "passed":
            return '<span class="status status-pass">&#10003; Passed</span>'
        elif outcome == "failed":
            return '<span class="status status-fail">&#10007; Failed</span>'
        elif outcome == "skipped":
            return '<span class="status status-skip">&#8211; Skipped</span>'
        elif outcome == "error":
            return '<span class="status status-fail">&#10007; Error</span>'
        return f'<span class="status status-notrun">&#9711; {_escape(outcome)}</span>'

    def _delta_badge(entry: dict) -> str:
        if prev_outcomes is None:
            return ""
        tid = entry["id"]
        prev = prev_outcomes.get(tid)
        r = result_map.get(tid)
        curr = r["outcome"] if r else None
        if prev == "pass" and curr == "failed":
            return '<span class="delta delta-regression">REGRESSION</span>'
        if prev == "fail" and curr == "passed":
            return '<span class="delta delta-fixed">FIXED</span>'
        if prev is None and curr == "failed":
            return '<span class="delta delta-new-fail">NEW FAIL</span>'
        return ""

    def _failure_row(entry: dict) -> str:
        r = result_map.get(entry["id"])
        if not r or r["outcome"] not in ("failed", "error") or not r.get("message"):
            return ""
        msg = _escape(r["message"])
        hint = TRIAGE_HINTS.get(entry["id"], "")
        hint_html = f'<div class="triage-hint">&#9432; <strong>What to do:</strong> {_escape(hint)}</div>' if hint else ""
        preview = msg[:200]
        if len(msg) > 200:
            rest = msg[200:]
            return (
                f'<details class="failure-details"><summary class="failure-msg">{preview}&#8230;</summary>'
                f'<div class="failure-msg failure-full">{rest}</div></details>'
                f'{hint_html}'
            )
        return f'<div class="failure-msg">{msg}</div>{hint_html}'

    def _skip_reason_row(entry: dict) -> str:
        r = result_map.get(entry["id"])
        if not r or r["outcome"] != "skipped":
            return ""
        reason = r.get("skip_reason", "")
        if not reason:
            return ""
        reason = reason.removeprefix("Skipped: ").strip()
        return f'<div class="skip-reason">&#8505; {_escape(reason)}</div>'

    def _duration_html(entry: dict) -> str:
        r = result_map.get(entry["id"])
        if r is None:
            return '<span class="dur">-</span>'
        d = r.get("duration", 0)
        if d < 1:
            return f'<span class="dur">{d*1000:.0f}ms</span>'
        return f'<span class="dur">{d:.1f}s</span>'

    def _mini_bar(stats: dict) -> str:
        total = stats["total"]
        if total == 0:
            return ""
        sp = stats["passed"] / total * 100
        sf = stats["failed"] / total * 100
        ss = stats["skipped"] / total * 100
        sn = stats.get("not_run", 0) / total * 100
        parts = []
        if sp > 0:
            parts.append(f'<div class="mb-seg mb-pass" style="width:{sp:.1f}%"></div>')
        if sf > 0:
            parts.append(f'<div class="mb-seg mb-fail" style="width:{max(sf, 3):.1f}%"></div>')
        if ss > 0:
            parts.append(f'<div class="mb-seg mb-skip" style="width:{ss:.1f}%"></div>')
        if sn > 0:
            parts.append(f'<div class="mb-seg mb-notrun" style="width:{sn:.1f}%"></div>')
        return f'<div class="mini-bar">{"".join(parts)}</div>'

    # --- Compute stats ---

    suite_tests: dict[str, list[dict]] = {}
    for entry in TEST_REGISTRY:
        suite_tests.setdefault(entry["suite"], []).append(entry)

    suite_stats: dict[str, dict] = {}
    for suite_key, entries in suite_tests.items():
        sp = sf = ss = sn = 0
        for e in entries:
            r = result_map.get(e["id"])
            if r is None:
                sn += 1
            elif r["outcome"] == "passed":
                sp += 1
            elif r["outcome"] in ("failed", "error"):
                sf += 1
            elif r["outcome"] == "skipped":
                ss += 1
        suite_stats[suite_key] = {"passed": sp, "failed": sf, "skipped": ss, "not_run": sn, "total": len(entries)}

    pass_pct = (passed / total_run * 100) if total_run else 0
    fail_pct = (failed / total_run * 100) if total_run else 0
    skip_pct = (skipped / total_run * 100) if total_run else 0

    # --- Promotion verdict ---
    total_failures = failed + errored
    if total_failures > 0:
        verdict_class = "verdict-blocked"
        verdict_icon = "&#10007;"
        verdict_label = "BLOCKED"
        verdict_detail = f"Index blocked from promotion: {total_failures} test{'s' if total_failures != 1 else ''} failed"
    elif skipped > total_run * 0.5:
        verdict_class = "verdict-incomplete"
        verdict_icon = "&#9888;"
        verdict_label = "INCOMPLETE"
        verdict_detail = f"{skipped} of {total_run} tests skipped &mdash; results inconclusive"
    else:
        verdict_class = "verdict-pass"
        verdict_icon = "&#10003;"
        verdict_label = "PASS"
        verdict_detail = f"All {passed} executed tests passed &mdash; index is safe to promote"

    # --- Previous run comparison summary ---
    comparison_html = ""
    if prev_outcomes:
        fixed = 0
        regressions = 0
        for entry in TEST_REGISTRY:
            tid = entry["id"]
            prev = prev_outcomes.get(tid)
            r = result_map.get(tid)
            curr = r["outcome"] if r else None
            if prev == "pass" and curr == "failed":
                regressions += 1
            elif prev == "fail" and curr == "passed":
                fixed += 1
        parts = []
        if fixed:
            parts.append(f'<span class="cmp-fixed">+{fixed} fixed</span>')
        if regressions:
            parts.append(f'<span class="cmp-regression">-{regressions} regression{"s" if regressions != 1 else ""}</span>')
        if not parts:
            parts.append('<span class="cmp-same">no change</span>')
        comparison_html = f'<div class="comparison">vs previous run: {" &bull; ".join(parts)}</div>'

    # --- Build HTML ---

    html_parts = [_HTML_HEAD]

    # Header
    html_parts.append(f"""
<div class="container">
  <div class="header">
    <h1>VARS Smoke Test Report</h1>
    <div class="subtitle">Auto-generated after pytest run &mdash; {_escape(timestamp.strftime("%Y-%m-%d %H:%M:%S UTC"))}</div>
    <div class="meta-row">
      <span class="meta-pill">Duration: <strong>{duration:.1f}s</strong></span>
      <span class="meta-pill">Total Run: <strong>{total_run}</strong></span>
      <span class="meta-pill">Passed: <strong>{passed}</strong></span>
      <span class="meta-pill">Failed: <strong>{total_failures}</strong></span>
      <span class="meta-pill">Skipped: <strong>{skipped}</strong></span>
    </div>
  </div>
""")

    # Index identity banner
    if index_name or os_index or environment:
        html_parts.append('  <div class="index-banner">\n    <h3>Index Under Test</h3>\n    <div class="ib-grid">\n')
        if index_name:
            html_parts.append(f'      <div class="ib-item"><span class="ib-label">Schema</span><span class="ib-value">{_escape(index_name)}</span></div>\n')
        if os_index:
            html_parts.append(f'      <div class="ib-item"><span class="ib-label">OpenSearch Index</span><span class="ib-value">{_escape(os_index)}</span></div>\n')
        if environment:
            html_parts.append(f'      <div class="ib-item"><span class="ib-label">Environment</span><span class="ib-value">{_escape(environment.upper())}</span></div>\n')
        html_parts.append('    </div>\n  </div>\n')

    # Promotion verdict
    html_parts.append(f"""
  <div class="verdict {verdict_class}">
    <div class="verdict-icon">{verdict_icon}</div>
    <div class="verdict-text">
      <div class="verdict-label">{verdict_label}</div>
      <div class="verdict-detail">{verdict_detail}</div>
      {comparison_html}
    </div>
  </div>
""")

    # Summary cards
    html_parts.append(f"""
  <div class="summary-grid">
    <div class="summary-card">
      <div class="number num-pass">{passed}</div>
      <div class="label">Passed</div>
    </div>
    <div class="summary-card">
      <div class="number num-fail">{total_failures}</div>
      <div class="label">Failed</div>
    </div>
    <div class="summary-card">
      <div class="number num-skip">{skipped}</div>
      <div class="label">Skipped</div>
    </div>
    <div class="summary-card">
      <div class="number num-total">{len(TEST_REGISTRY)}</div>
      <div class="label">Total Test Cases</div>
    </div>
    <div class="summary-card">
      <div class="number num-total">{total_run}</div>
      <div class="label">Tests Executed</div>
    </div>
  </div>

  <div class="coverage-bar-wrapper">
    <h3>Test Run Results</h3>
    <div class="coverage-bar">
      {"" if not pass_pct else f'<div class="seg seg-pass" style="width:{pass_pct:.1f}%">{passed}</div>'}
      {"" if not fail_pct else f'<div class="seg seg-fail" style="width:{max(fail_pct, 3):.1f}%">{total_failures}</div>'}
      {"" if not skip_pct else f'<div class="seg seg-skip" style="width:{skip_pct:.1f}%">{skipped}</div>'}
    </div>
    <div class="coverage-legend">
      <span class="legend-pass">{passed} Passed</span>
      <span class="legend-fail">{total_failures} Failed</span>
      <span class="legend-skip">{skipped} Skipped</span>
    </div>
  </div>
""")

    # Suites
    for suite_key, suite_name, suite_desc, bg_color, fg_color in suites_order:
        entries = suite_tests.get(suite_key, [])
        if not entries:
            continue
        stats = suite_stats.get(suite_key, {})
        icon = suite_key if suite_key != "P2" else "P2"
        has_failures = stats.get("failed", 0) > 0

        badge_html = ""
        if stats["passed"] == stats["total"]:
            badge_html = '<span class="badge badge-pass">ALL PASSED</span>'
        elif stats.get("failed", 0) > 0:
            badge_html = f'<span class="badge badge-fail">{stats["failed"]} FAILED</span>'

        is_open = "open" if has_failures else ""

        html_parts.append(f"""
  <div class="suite {is_open}" id="suite-{suite_key.lower()}">
    <div class="suite-header" onclick="this.parentElement.classList.toggle('open')">
      <div class="left">
        <div class="suite-icon" style="background: {bg_color}; color: {fg_color};">{_escape(icon)}</div>
        <div>
          <h2>{_escape(suite_name)}</h2>
          <div class="suite-desc">{_escape(suite_desc)}</div>
        </div>
      </div>
      <div class="right">
        {_mini_bar(stats)}
        {badge_html}
        <span class="badge badge-count">{stats['passed']}/{stats['total']} passed</span>
        <span class="chevron">&#9662;</span>
      </div>
    </div>
    <div class="suite-body">
""")

        current_subgroup = None
        for entry in entries:
            subgroup = entry.get("subgroup", "")
            if subgroup and subgroup != current_subgroup:
                current_subgroup = subgroup
                html_parts.append(f'<div class="subgroup-header">{_escape(subgroup)}</div>')

            html_parts.append(f"""
      <div class="test-row">
        <div class="test-id">{_escape(entry["id"])}</div>
        <div class="test-info">
          <div class="test-name">{_escape(entry["name"])} {_delta_badge(entry)}</div>
          <div class="test-desc">{_escape(entry["desc"])}</div>
          {_skip_reason_row(entry)}
          {_failure_row(entry)}
        </div>
        <div class="test-status">{_status_html(entry)}</div>
        <div class="test-dur">{_duration_html(entry)}</div>
        <div class="test-file">{_escape(entry["file"])}</div>
      </div>
""")

        html_parts.append("    </div>\n  </div>\n")

    # Footer
    html_parts.append(f"""
  <div class="footer">
    VARS Smoke Test Report &bull; {_escape(timestamp.strftime("%Y-%m-%d %H:%M:%S UTC"))} &bull;
    {passed} passed, {total_failures} failed, {skipped} skipped of {total_run} executed &bull;
    {duration:.1f}s total
  </div>
</div>
</body>
</html>
""")

    html = "".join(html_parts)

    name_suffix = f"_{index_name}" if index_name else ""
    report_path = REPORTS_DIR / f"test_report{name_suffix}_{timestamp.strftime('%Y%m%d_%H%M%S')}.html"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(html)

    latest_path = REPORTS_DIR / "latest_report.html"
    with open(latest_path, "w", encoding="utf-8") as f:
        f.write(html)

    return report_path


_HTML_HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>VARS Smoke Test Report</title>
<style>
  :root {
    --bg: #0f172a;
    --surface: #1e293b;
    --surface2: #334155;
    --border: #475569;
    --text: #e2e8f0;
    --text-dim: #94a3b8;
    --accent: #38bdf8;
    --green: #4ade80;
    --yellow: #fbbf24;
    --red: #f87171;
    --purple: #a78bfa;
    --orange: #fb923c;
    --teal: #2dd4bf;
    --pink: #f472b6;
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.6;
    padding: 2rem;
  }
  .container { max-width: 1400px; margin: 0 auto; }
  .header {
    text-align: center;
    margin-bottom: 1.5rem;
    padding: 2.5rem 2rem;
    background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
    border: 1px solid var(--border);
    border-radius: 16px;
  }
  .header h1 {
    font-size: 2.2rem;
    font-weight: 700;
    background: linear-gradient(135deg, var(--accent), var(--purple));
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin-bottom: 0.5rem;
  }
  .header .subtitle { color: var(--text-dim); font-size: 1rem; }
  .header .meta-row { display: flex; justify-content: center; gap: 2rem; margin-top: 1.2rem; flex-wrap: wrap; }
  .meta-pill { background: var(--surface2); padding: 0.4rem 1rem; border-radius: 20px; font-size: 0.85rem; color: var(--text-dim); }
  .meta-pill strong { color: var(--text); }

  /* Index identity banner */
  .index-banner { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 1.2rem 1.5rem; margin-bottom: 1.5rem; }
  .index-banner h3 { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--text-dim); margin-bottom: 0.8rem; }
  .ib-grid { display: flex; gap: 2.5rem; flex-wrap: wrap; }
  .ib-item { display: flex; flex-direction: column; gap: 2px; }
  .ib-label { font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--text-dim); }
  .ib-value { font-size: 1rem; font-weight: 600; color: var(--accent); font-family: 'Cascadia Code', 'Fira Code', monospace; }

  /* Promotion verdict */
  .verdict { display: flex; align-items: center; gap: 1.2rem; padding: 1.2rem 1.8rem; border-radius: 12px; margin-bottom: 1.5rem; }
  .verdict-icon { font-size: 2.2rem; line-height: 1; flex-shrink: 0; }
  .verdict-label { font-size: 1.3rem; font-weight: 800; letter-spacing: 0.04em; }
  .verdict-detail { font-size: 0.9rem; margin-top: 2px; }
  .verdict-pass { background: rgba(74, 222, 128, 0.12); border: 1px solid rgba(74, 222, 128, 0.3); }
  .verdict-pass .verdict-icon, .verdict-pass .verdict-label { color: var(--green); }
  .verdict-pass .verdict-detail { color: var(--green); opacity: 0.85; }
  .verdict-blocked { background: rgba(248, 113, 113, 0.12); border: 1px solid rgba(248, 113, 113, 0.3); }
  .verdict-blocked .verdict-icon, .verdict-blocked .verdict-label { color: var(--red); }
  .verdict-blocked .verdict-detail { color: var(--red); opacity: 0.85; }
  .verdict-incomplete { background: rgba(251, 191, 36, 0.12); border: 1px solid rgba(251, 191, 36, 0.3); }
  .verdict-incomplete .verdict-icon, .verdict-incomplete .verdict-label { color: var(--yellow); }
  .verdict-incomplete .verdict-detail { color: var(--yellow); opacity: 0.85; }

  /* Comparison line */
  .comparison { font-size: 0.82rem; margin-top: 4px; color: var(--text-dim); }
  .cmp-fixed { color: var(--green); font-weight: 600; }
  .cmp-regression { color: var(--red); font-weight: 600; }
  .cmp-same { color: var(--text-dim); }

  /* Delta badges on test rows */
  .delta { font-size: 0.65rem; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 6px; vertical-align: middle; text-transform: uppercase; letter-spacing: 0.04em; }
  .delta-regression { background: rgba(248, 113, 113, 0.2); color: var(--red); }
  .delta-fixed { background: rgba(74, 222, 128, 0.2); color: var(--green); }
  .delta-new-fail { background: rgba(248, 113, 113, 0.2); color: var(--red); }

  .summary-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; margin-bottom: 2.5rem; }
  .summary-card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 1.5rem; text-align: center; }
  .summary-card .number { font-size: 2.5rem; font-weight: 800; line-height: 1; margin-bottom: 0.3rem; }
  .summary-card .label { color: var(--text-dim); font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.05em; }
  .num-pass { color: var(--green); }
  .num-fail { color: var(--red); }
  .num-skip { color: var(--yellow); }
  .num-total { color: var(--accent); }
  .coverage-bar-wrapper { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 1.5rem 2rem; margin-bottom: 2.5rem; }
  .coverage-bar-wrapper h3 { margin-bottom: 1rem; font-size: 1rem; color: var(--text-dim); }
  .coverage-bar { height: 32px; border-radius: 8px; overflow: hidden; display: flex; background: var(--surface2); }
  .coverage-bar .seg { display: flex; align-items: center; justify-content: center; font-size: 0.8rem; font-weight: 700; color: #000; min-width: 30px; }
  .seg-pass { background: var(--green); }
  .seg-fail { background: var(--red); }
  .seg-skip { background: var(--yellow); }
  .coverage-legend { display: flex; gap: 1.5rem; margin-top: 0.8rem; font-size: 0.8rem; color: var(--text-dim); flex-wrap: wrap; }
  .coverage-legend span::before { content: ''; display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: middle; }
  .legend-pass::before { background: var(--green); }
  .legend-fail::before { background: var(--red); }
  .legend-skip::before { background: var(--yellow); }
  .suite { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; margin-bottom: 1.5rem; overflow: hidden; }
  .suite-header { padding: 1.2rem 1.5rem; display: flex; align-items: center; justify-content: space-between; cursor: pointer; user-select: none; border-bottom: 1px solid var(--border); transition: background 0.15s; }
  .suite-header:hover { background: var(--surface2); }
  .suite-header .left { display: flex; align-items: center; gap: 0.8rem; }
  .suite-header .suite-icon { width: 36px; height: 36px; border-radius: 8px; display: flex; align-items: center; justify-content: center; font-size: 1rem; font-weight: 700; flex-shrink: 0; }
  .suite-header h2 { font-size: 1.1rem; font-weight: 600; }
  .suite-header .suite-desc { font-size: 0.8rem; color: var(--text-dim); margin-top: 2px; }
  .suite-header .right { display: flex; align-items: center; gap: 0.8rem; }
  .badge { padding: 0.2rem 0.7rem; border-radius: 12px; font-size: 0.75rem; font-weight: 600; }
  .badge-pass { background: rgba(74, 222, 128, 0.15); color: var(--green); }
  .badge-fail { background: rgba(248, 113, 113, 0.15); color: var(--red); }
  .badge-count { background: var(--surface2); color: var(--text-dim); }
  .chevron { transition: transform 0.2s; color: var(--text-dim); font-size: 1.2rem; }
  .suite.open .chevron { transform: rotate(180deg); }
  .suite-body { display: none; }
  .suite.open .suite-body { display: block; }

  /* Mini progress bars in suite headers */
  .mini-bar { width: 120px; height: 8px; border-radius: 4px; overflow: hidden; display: flex; background: var(--surface2); flex-shrink: 0; }
  .mb-seg { height: 100%; }
  .mb-pass { background: var(--green); }
  .mb-fail { background: var(--red); }
  .mb-skip { background: var(--yellow); }
  .mb-notrun { background: var(--surface2); }

  .subgroup-header { padding: 0.7rem 1.5rem 0.3rem; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--accent); font-weight: 600; background: rgba(0,0,0,0.15); }
  .test-row { display: grid; grid-template-columns: 50px 1fr 130px 70px 260px; align-items: start; padding: 0.7rem 1.5rem; border-bottom: 1px solid rgba(71, 85, 105, 0.3); gap: 0.5rem; }
  .test-row:last-child { border-bottom: none; }
  .test-row:hover { background: rgba(56, 189, 248, 0.03); }
  .test-id { font-family: 'Cascadia Code', 'Fira Code', monospace; font-weight: 600; color: var(--accent); }
  .test-name { font-weight: 500; font-size: 0.9rem; }
  .test-desc { color: var(--text-dim); font-size: 0.8rem; margin-top: 2px; }

  /* Failure messages — expandable */
  .failure-msg { margin-top: 6px; padding: 6px 10px; background: rgba(248, 113, 113, 0.1); border-left: 3px solid var(--red); border-radius: 4px; font-family: 'Cascadia Code', 'Fira Code', monospace; font-size: 0.75rem; color: var(--red); white-space: pre-wrap; word-break: break-word; }
  .failure-details { margin-top: 6px; }
  .failure-details summary { cursor: pointer; padding: 6px 10px; background: rgba(248, 113, 113, 0.1); border-left: 3px solid var(--red); border-radius: 4px; font-family: 'Cascadia Code', 'Fira Code', monospace; font-size: 0.75rem; color: var(--red); white-space: pre-wrap; word-break: break-word; list-style: none; }
  .failure-details summary::after { content: ' [show full error]'; color: var(--text-dim); font-style: italic; }
  .failure-details[open] summary::after { content: ''; }
  .failure-full { border-top: 1px dashed rgba(248, 113, 113, 0.3); max-height: 300px; overflow-y: auto; }

  /* Triage hints */
  .triage-hint { margin-top: 4px; padding: 5px 10px; background: rgba(56, 189, 248, 0.08); border-left: 3px solid var(--accent); border-radius: 4px; font-size: 0.78rem; color: var(--accent); }

  /* Skip reasons */
  .skip-reason { margin-top: 4px; padding: 4px 10px; background: rgba(251, 191, 36, 0.08); border-left: 3px solid var(--yellow); border-radius: 4px; font-size: 0.75rem; color: var(--yellow); }

  .test-file { font-family: 'Cascadia Code', 'Fira Code', monospace; font-size: 0.75rem; color: var(--text-dim); }
  .status { display: inline-flex; align-items: center; gap: 4px; padding: 0.15rem 0.6rem; border-radius: 10px; font-size: 0.78rem; font-weight: 600; white-space: nowrap; }
  .status-pass { background: rgba(74, 222, 128, 0.15); color: var(--green); }
  .status-fail { background: rgba(248, 113, 113, 0.15); color: var(--red); }
  .status-skip { background: rgba(251, 191, 36, 0.15); color: var(--yellow); }
  .status-notrun { background: rgba(148, 163, 184, 0.15); color: var(--text-dim); }
  .dur { font-size: 0.78rem; color: var(--text-dim); font-family: 'Cascadia Code', 'Fira Code', monospace; }
  .footer { text-align: center; margin-top: 3rem; padding: 1.5rem; color: var(--text-dim); font-size: 0.8rem; border-top: 1px solid var(--border); }
  @media (max-width: 900px) {
    body { padding: 1rem; }
    .test-row { grid-template-columns: 40px 1fr 100px; }
    .test-dur, .test-file { display: none; }
    .meta-row { flex-direction: column; align-items: center; }
    .mini-bar { display: none; }
  }
</style>
</head>
<body>
"""
