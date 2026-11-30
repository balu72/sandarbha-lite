from unittest.mock import Mock

import pytest

from src.core_services.community_detection_service import CommunityDetectionService
from src.infrastructure.config import SandarbhaConfig


def _binding(value, value_type="uri"):
    return {"type": value_type, "value": value}


def _relationship(rel_id, subject, obj, confidence=None):
    binding = {
        "rel": _binding(f"http://sandarbha.io/relationship/{rel_id}"),
        "subject": _binding(f"http://sandarbha.io/entity/{subject}"),
        "object": _binding(f"http://sandarbha.io/entity/{obj}"),
    }
    if confidence is not None:
        binding["confidence"] = _binding(str(confidence), "literal")
    return binding


def _client(entities, relationships):
    client = Mock()
    client.config = SandarbhaConfig()

    def query_side_effect(query):
        if "SELECT DISTINCT ?entity" in query:
            bindings = [{"entity": _binding(uri)} for uri in entities]
        else:
            bindings = relationships
        return {"results": {"bindings": bindings}}

    client.query.side_effect = query_side_effect
    client._escape.side_effect = lambda value: value
    return client


def test_leiden_refines_a_coarse_community_into_subcommunities():
    entities = [f"http://sandarbha.io/entity/{name}" for name in "abcdef"]
    relationships = []
    rel_id = 0
    for group in ("abc", "def"):
        for index, subject in enumerate(group):
            for obj in group[index + 1 :]:
                relationships.append(_relationship(rel_id, subject, obj, 1.0))
                rel_id += 1
    relationships.append(_relationship(rel_id, "c", "d", 0.01))
    client = _client(entities, relationships)

    result = CommunityDetectionService(client).detect_communities(
        resolution=0.001,
        refinement_factor=10,
        max_depth=1,
        min_community_size=3,
        seed=7,
    )

    assert result["algorithm"] == "leiden"
    assert result["graph"] == {
        "entity_count": 6,
        "relationship_count": 7,
        "edge_count": 7,
    }
    assert result["stages"][0]["community_count"] == 1
    assert result["stages"][1]["community_count"] == 2
    children = [
        community
        for community in result["communities"]
        if community["level"] == 1
    ]
    child_members = [set(community["entity_uris"]) for community in children]
    assert child_members == [
        {f"http://sandarbha.io/entity/{name}" for name in "abc"},
        {f"http://sandarbha.io/entity/{name}" for name in "def"},
    ]
    assert all(community["parent_id"] == "0" for community in children)


def test_relationship_weights_are_combined_and_isolates_are_reported():
    client = _client(
        [
            "http://sandarbha.io/entity/a",
            "http://sandarbha.io/entity/b",
            "http://sandarbha.io/entity/isolated",
        ],
        [
            _relationship(1, "a", "b", 0.3),
            _relationship(2, "b", "a", 0.4),
        ],
    )
    service = CommunityDetectionService(client)

    result = service.detect_communities(max_depth=0)

    graph, relationship_count = service._build_graph(
        [
            "http://sandarbha.io/entity/a",
            "http://sandarbha.io/entity/b",
        ],
        [
            _relationship(1, "a", "b", 0.3),
            _relationship(2, "b", "a", 0.4),
        ],
        max_entities=10,
    )
    assert relationship_count == 2
    assert graph.ecount() == 1
    assert graph.es["weight"] == pytest.approx([0.7])
    assert result["graph"]["edge_count"] == 1
    assert result["isolated_entities"] == ["http://sandarbha.io/entity/isolated"]


def test_invalid_parameters_are_rejected_before_querying():
    client = _client([], [])

    with pytest.raises(ValueError, match="resolution"):
        CommunityDetectionService(client).detect_communities(resolution=0)

    client.query.assert_not_called()


def test_graph_size_limit_fails_instead_of_returning_partial_data():
    client = _client(
        ["http://sandarbha.io/entity/a", "http://sandarbha.io/entity/b"],
        [],
    )

    with pytest.raises(ValueError, match="max_entities"):
        CommunityDetectionService(client).detect_communities(max_entities=1)

    assert client.query.call_count == 1
