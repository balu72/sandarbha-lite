from unittest.mock import Mock

import pytest

from src.core_services.conflict_detection_service import ConflictDetectionService
from src.core_services.entity_resolution_service import EntityResolutionService
from src.core_services.retrieval_service import RetrievalService
from src.infrastructure.config import SandarbhaConfig


def _binding(value, value_type="uri"):
    return {"type": value_type, "value": value}


def _relationship(rel, subject, predicate, obj):
    return {
        "rel": _binding(rel),
        "subject": _binding(subject),
        "predicate": _binding(predicate),
        "object": _binding(obj),
    }


def test_entity_resolution_ranks_same_type_name_matches_without_merging():
    client = Mock()
    client.config = SandarbhaConfig()
    client.get_entity.return_value = {"name": "Acme, Inc.", "entityType": "Organization"}
    client.query.return_value = {"results": {"bindings": [
        {
            "candidate": _binding("http://sandarbha.io/entity/exact"),
            "name": _binding("ACME Inc", "literal"),
            "type": _binding("Organization", "literal"),
        },
        {
            "candidate": _binding("http://sandarbha.io/entity/similar"),
            "name": _binding("Acmx Inc", "literal"),
            "type": _binding("Organization", "literal"),
        },
    ]}}
    client._escape.side_effect = lambda value: value

    candidates = EntityResolutionService(client).find_candidates(
        "acme", threshold=0.7
    )

    assert [item["uri"] for item in candidates] == [
        "http://sandarbha.io/entity/exact",
        "http://sandarbha.io/entity/similar",
    ]
    assert candidates[0]["match_score"] == 1.0
    assert candidates[0]["match_reason"] == "normalized_name_similarity"
    client.update.assert_not_called()


def test_entity_resolution_rejects_invalid_input_before_querying():
    client = Mock()
    client.config = SandarbhaConfig()
    service = EntityResolutionService(client)

    with pytest.raises(ValueError, match="unsupported characters"):
        service.find_candidates("bad>id")
    with pytest.raises(ValueError, match="threshold"):
        service.find_candidates("valid-id", threshold=1.1)
    client.query.assert_not_called()


def test_conflict_detection_returns_distinct_candidate_claim_pairs():
    client = Mock()
    client.config = SandarbhaConfig()
    client.query.return_value = {"results": {"bindings": [{
        "subject": _binding("http://sandarbha.io/entity/a"),
        "predicate": _binding("http://sandarbha.io/ontology#status"),
        "rel1": _binding("http://sandarbha.io/relationship/1"),
        "object1": _binding("active", "literal"),
        "confidence1": _binding("0.8", "literal"),
        "rel2": _binding("http://sandarbha.io/relationship/2"),
        "object2": _binding("inactive", "literal"),
    }]}}

    conflicts = ConflictDetectionService(client).detect_conflicts("a")

    assert len(conflicts) == 1
    assert conflicts[0]["conflict_type"] == "same_subject_predicate_different_object"
    assert conflicts[0]["claims"][0]["object"]["value"] == "active"
    assert conflicts[0]["claims"][0]["confidence"] == "0.8"
    assert conflicts[0]["claims"][1]["object"]["value"] == "inactive"
    assert "FILTER(?subject = <http://sandarbha.io/entity/a>)" in client.query.call_args.args[0]


def test_retrieval_traverses_multiple_hops_and_deduplicates_relationships():
    client = Mock()
    root = "http://sandarbha.io/entity/a"
    middle = "http://sandarbha.io/entity/b"
    end = "http://sandarbha.io/entity/c"
    first = _relationship(
        "http://sandarbha.io/relationship/1", root,
        "http://sandarbha.io/ontology#knows", middle,
    )
    second = _relationship(
        "http://sandarbha.io/relationship/2", middle,
        "http://sandarbha.io/ontology#knows", end,
    )

    def query_side_effect(query):
        if f"VALUES ?focus {{ <{root}> }}" in query:
            bindings = [first]
        else:
            bindings = [first, second]
        return {"results": {"bindings": bindings}}

    client.query.side_effect = query_side_effect

    neighborhood = RetrievalService(client).get_neighborhood(root, depth=2)

    assert neighborhood["depth"] == 2
    assert neighborhood["entities"] == [root, middle, end]
    assert [rel["rel_uri"] for rel in neighborhood["relationships"]] == [
        "http://sandarbha.io/relationship/1",
        "http://sandarbha.io/relationship/2",
    ]
    assert neighborhood["relationships"][0]["context"]["confidence"] == 1.0
    assert client.query.call_count == 2


@pytest.mark.parametrize(
    ("uri", "depth", "limit"),
    [
        ("not-a-uri", 1, 100),
        ("http://example.org/entity/a", 6, 100),
        ("http://example.org/entity/a", 1.5, 100),
        ("http://example.org/entity/a", 1, 0),
        ("http://example.org/entity/a", 1, 1.5),
    ],
)
def test_retrieval_rejects_unsafe_uri_and_out_of_bounds(uri, depth, limit):
    client = Mock()

    with pytest.raises(ValueError):
        RetrievalService(client).get_neighborhood(uri, depth=depth, limit=limit)

    client.query.assert_not_called()
