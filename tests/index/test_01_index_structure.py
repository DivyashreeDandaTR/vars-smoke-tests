"""Index Structure Tests (Tests 1-4)

Confirms the index was built with the mappings the rest of the pipeline assumes.
Wrong configuration here cascades into silent failures downstream.
"""
import pytest

pytestmark = [pytest.mark.index, pytest.mark.must_have, pytest.mark.run(order=3)]


def _extract_field_properties(mapping: dict, index: str) -> dict:
    """Navigate the mapping response to get field properties."""
    index_mapping = mapping.get(index)
    if index_mapping is None:
        index_mapping = next(iter(mapping.values()), mapping)
    if isinstance(index_mapping, dict) and "mappings" in index_mapping:
        return index_mapping["mappings"].get("properties", {})
    for key in index_mapping:
        inner = index_mapping[key]
        if isinstance(inner, dict) and "mappings" in inner:
            return inner["mappings"].get("properties", {})
    return {}


def _find_embedding_field(config) -> str:
    """Find the knn_vector field name from the schema's required_fields."""
    for field_name, field_spec in config.required_fields.items():
        if field_spec.get("type") in ("knn_vector", "knn_vector_field"):
            return field_name
    return "passage_embedding"


class TestIndexStructure:

    def test_01_required_fields_present_with_correct_types(self, os_client, os_index, config):
        """Test 1: All required fields from schema exist in the mapping with declared types."""
        mapping = os_client.get_mapping(os_index)
        properties = _extract_field_properties(mapping, os_index)

        missing = []
        wrong_type = []

        for field_name, field_spec in config.required_fields.items():
            if field_name not in properties:
                missing.append(field_name)
                continue
            expected_type = field_spec["type"]
            actual_type = properties[field_name].get("type", "")
            if expected_type == "object":
                if actual_type and actual_type != "object":
                    wrong_type.append(f"{field_name}: expected object, got {actual_type}")
            elif expected_type == "knn_vector":
                if actual_type not in ("knn_vector", "knn_vector_field"):
                    wrong_type.append(f"{field_name}: expected knn_vector, got {actual_type}")
            elif actual_type != expected_type:
                wrong_type.append(f"{field_name}: expected {expected_type}, got {actual_type}")

        assert not missing, f"Missing required fields in mapping: {missing}"
        assert not wrong_type, f"Fields with wrong type: {wrong_type}"

    def test_02_passage_embedding_knn_vector_config(self, os_client, os_index, config):
        """Test 2: The embedding field is knn_vector with correct dimension and similarity space."""
        if not config.has_embeddings:
            pytest.skip("No embedding field configured in schema")
        mapping = os_client.get_mapping(os_index)
        properties = _extract_field_properties(mapping, os_index)

        emb_field = _find_embedding_field(config)
        emb = properties.get(emb_field, {})
        assert emb.get("type") in ("knn_vector", "knn_vector_field"), (
            f"{emb_field} type is '{emb.get('type')}', expected knn_vector"
        )

        actual_dim = emb.get("dimension")
        expected_dim = config.embedding_dimension
        assert actual_dim == expected_dim, (
            f"Embedding dimension mismatch: index has {actual_dim}, config expects {expected_dim}"
        )

        method = emb.get("method", {})
        actual_space = method.get("space_type") or emb.get("space_type", "")
        if actual_space:
            assert actual_space == config.space_type, (
                f"Space type mismatch: index has '{actual_space}', config expects '{config.space_type}'"
            )

    def test_03_per_language_analyzers_on_passage_text(self, os_client, os_index, config):
        """Test 3: Every declared language has its analyzer mapping on passage_text."""
        mapping = os_client.get_mapping(os_index)
        properties = _extract_field_properties(mapping, os_index)

        passage_text = properties.get("passage_text", {})
        passage_fields = passage_text.get("fields", {})
        passage_analyzer = passage_text.get("analyzer", "standard")

        languages = config.languages
        if len(languages) <= 1:
            pytest.skip("Single-language index — per-language analyzer check not applicable")

        missing_analyzers = []
        for lang_code, lang_config in languages.items():
            expected_analyzer = lang_config.get("analyzer", "standard")
            found = False
            if passage_analyzer == expected_analyzer:
                found = True
            for sub_field_name, sub_field in passage_fields.items():
                if sub_field.get("analyzer") == expected_analyzer:
                    found = True
                    break
            if not found:
                missing_analyzers.append(f"{lang_code}: expected analyzer '{expected_analyzer}'")

        assert not missing_analyzers, (
            f"Missing per-language analyzers on passage_text: {missing_analyzers}"
        )

    def test_04_knn_enabled_and_hnsw_parameters(self, os_client, os_index, config):
        """Test 4: index.knn is enabled and HNSW parameters match build profile."""
        if not config.has_embeddings:
            pytest.skip("No embedding field configured in schema — KNN settings not applicable")
        settings = os_client.get_settings(os_index)

        index_settings = settings.get(os_index)
        if index_settings is None:
            index_settings = next(iter(settings.values()))
        if isinstance(index_settings, dict) and "settings" in index_settings:
            index_settings = index_settings["settings"]
        idx = index_settings.get("index", {})

        knn_enabled = idx.get("knn", "false")
        assert str(knn_enabled).lower() == "true", (
            f"index.knn is '{knn_enabled}', expected true"
        )

        expected_hnsw = config.hnsw_params
        if not expected_hnsw:
            return

        mapping = os_client.get_mapping(os_index)
        properties = _extract_field_properties(mapping, os_index)
        emb_field = _find_embedding_field(config)
        emb = properties.get(emb_field, {})
        method = emb.get("method", {})
        params = method.get("parameters", {})

        if "m" in expected_hnsw and "m" in params:
            assert int(params["m"]) == expected_hnsw["m"], (
                f"HNSW m mismatch: index has {params['m']}, expected {expected_hnsw['m']}"
            )
        if "ef_construction" in expected_hnsw and "ef_construction" in params:
            assert int(params["ef_construction"]) == expected_hnsw["ef_construction"], (
                f"HNSW ef_construction mismatch: index has {params['ef_construction']}, "
                f"expected {expected_hnsw['ef_construction']}"
            )
