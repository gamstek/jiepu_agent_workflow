"""Model-facing S3 schemas can omit repeated labels without changing validation."""

from copy import deepcopy

import pytest

from macfin.orchestration.llm.model_client import normalize_scaffold_response_schema
from macfin.orchestration.core.real_nodes import ScaffoldChoice, ScaffoldKGChoice
from macfin.orchestration.scaffold.scaffold_local_review import ScaffoldLocalReview, ScaffoldKGRankingReview


@pytest.mark.parametrize("contract", [ScaffoldChoice, ScaffoldKGChoice, ScaffoldLocalReview, ScaffoldKGRankingReview])
def test_normalized_schema_preserves_required_fields_and_reference_shapes(contract):
    raw = contract.model_json_schema()
    original = deepcopy(raw)
    normalized = normalize_scaffold_response_schema(raw)

    assert raw == original
    assert normalized["title"] == raw["title"]
    assert normalized.get("required") == raw.get("required")
    assert normalized["additionalProperties"] == raw["additionalProperties"]
    assert normalized["properties"].keys() == raw["properties"].keys()
    assert normalized["$defs"].keys() == raw["$defs"].keys()
    assert normalize_scaffold_response_schema(normalized) == normalized

    if "PeakAssignment" in normalized["$defs"]:
        fields = normalized["$defs"]["PeakAssignment"]["properties"]
        original_fields = raw["$defs"]["PeakAssignment"]["properties"]
        assert fields["loss_candidate_id"]["anyOf"] == original_fields["loss_candidate_id"]["anyOf"]
        assert fields["loss_candidate_id"]["description"] == original_fields["loss_candidate_id"]["description"]
        assert "title" not in fields["loss_candidate_id"] and "default" not in fields["loss_candidate_id"]
        assert fields["region"]["default"] == "unknown"


def test_normalization_does_not_rewrite_custom_labels_or_data_annotations():
    field = {"title": "Readable name", "type": "array", "minItems": 1, "default": [],
             "items": {"type": "object", "required": ["title", "default"], "properties": {
                 "title": {"title": "Title", "type": "string"},
                 "default": {"title": "Default", "description": "Name is literal", "type": "boolean", "default": False},
             }},
             "examples": [{"title": "This is example data", "default": []}]}
    schema = {"title": "ScaffoldChoice", "properties": {"some_field": field}}

    normalized = normalize_scaffold_response_schema(schema)["properties"]["some_field"]

    assert normalized["title"] == "Readable name"
    assert normalized["minItems"] == 1
    assert normalized["items"]["required"] == ["title", "default"]
    assert normalized["items"]["properties"]["title"] == {"type": "string"}
    assert normalized["items"]["properties"]["default"] == {
        "description": "Name is literal", "type": "boolean", "default": False,
    }
    assert normalized["examples"] == field["examples"]
    assert "default" not in normalized
