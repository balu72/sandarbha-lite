from unittest.mock import Mock

from src.api import create_app


def test_health_endpoint_does_not_require_fuseki():
    client = create_app().test_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_create_entity_requires_a_name():
    sdk = Mock()
    client = create_app(sdk=sdk).test_client()

    response = client.post("/api/entities", json={"entityType": "Person"})

    assert response.status_code == 400
    sdk.entities.create_entity.assert_not_called()


def test_reasoning_route_passes_optional_reference_point():
    sdk = Mock()
    sdk.reasoning.ask.return_value = {"answer": "Acme is a supplier."}
    client = create_app(sdk=sdk).test_client()

    response = client.post(
        "/api/reasoning/ask",
        json={
            "question": "What is Acme?",
            "entities": ["http://sandarbha.io/entity/acme"],
            "reference_point": [12.9, 77.6],
            "record_trace": False,
        },
    )

    assert response.status_code == 200
    assert response.get_json()["answer"] == "Acme is a supplier."
    assert sdk.reasoning.ask.call_args.kwargs["reference_point"] == (12.9, 77.6)

def test_reasoning_route_validates_and_passes_retrieval_depth():
    sdk = Mock()
    sdk.reasoning.ask.return_value = {"answer": "Acme is connected to Beta."}
    client = create_app(sdk=sdk).test_client()

    response = client.post(
        "/api/reasoning/ask",
        json={
            "question": "What is Acme connected to?",
            "entities": ["http://sandarbha.io/entity/acme"],
            "retrieval_depth": 3,
        },
    )

    assert response.status_code == 200
    assert sdk.reasoning.ask.call_args.kwargs["retrieval_depth"] == 3

    invalid = client.post(
        "/api/reasoning/ask",
        json={
            "question": "What is Acme connected to?",
            "entities": ["http://sandarbha.io/entity/acme"],
            "retrieval_depth": 6,
        },
    )
    assert invalid.status_code == 400
    assert sdk.reasoning.ask.call_count == 1


def test_new_graph_intelligence_routes_return_candidate_results():
    sdk = Mock()
    sdk.entity_resolution.find_candidates.return_value = [{"uri": "candidate"}]
    sdk.conflicts.detect_conflicts.return_value = [{"subject": "entity"}]
    sdk.retrieval.get_neighborhood.return_value = {"relationships": []}
    client = create_app(sdk=sdk).test_client()

    candidates = client.get("/api/entities/acme/resolution-candidates")
    conflicts = client.get("/api/conflicts?entity_id=acme")
    neighborhood = client.get(
        "/api/retrieval/neighborhood/http://sandarbha.io/entity/acme?depth=2"
    )

    assert candidates.status_code == 200
    assert candidates.get_json()["candidate_only"] is True
    assert conflicts.status_code == 200
    assert conflicts.get_json()["candidate_only"] is True
    assert neighborhood.status_code == 200
    sdk.entity_resolution.find_candidates.assert_called_once_with(
        "acme", threshold=0.85, limit=20, scan_limit=10000
    )
    sdk.conflicts.detect_conflicts.assert_called_once_with(entity_id="acme", limit=100)
    sdk.retrieval.get_neighborhood.assert_called_once_with(
        "http://sandarbha.io/entity/acme", depth=2, limit=100
    )


def test_community_detection_route_passes_parameters_to_service():
    sdk = Mock()
    sdk.communities.detect_communities.return_value = {"communities": []}
    client = create_app(sdk=sdk).test_client()

    response = client.post(
        "/api/communities/detect",
        json={"resolution": 0.5, "max_depth": 1, "seed": 12},
    )

    assert response.status_code == 200
    assert response.get_json() == {"communities": []}
    sdk.communities.detect_communities.assert_called_once_with(
        resolution=0.5,
        max_depth=1,
        seed=12,
    )


def test_community_detection_route_requires_an_object_body():
    sdk = Mock()
    client = create_app(sdk=sdk).test_client()

    response = client.post("/api/communities/detect", json=[])

    assert response.status_code == 400
    sdk.communities.detect_communities.assert_not_called()


def test_resolution_candidates_route_rejects_scan_limit_overflow():
    sdk = Mock()
    client = create_app(sdk=sdk).test_client()

    response = client.get(
        "/api/entities/acme/resolution-candidates?scan_limit=100001"
    )

    assert response.status_code == 400
    sdk.entity_resolution.find_candidates.assert_not_called()


def test_retrieval_route_rejects_depth_outside_supported_range():
    sdk = Mock()
    client = create_app(sdk=sdk).test_client()

    response = client.get(
        "/api/retrieval/neighborhood/http://sandarbha.io/entity/acme?depth=6"
    )

    assert response.status_code == 400
    sdk.retrieval.get_neighborhood.assert_not_called()


def test_query_endpoint_rejects_updates():
    sdk = Mock()
    client = create_app(sdk=sdk).test_client()

    response = client.post(
        "/api/query",
        json={"query": "DELETE WHERE { ?s ?p ?o }"},
    )

    assert response.status_code == 400
    sdk.query.execute_raw.assert_not_called()


def test_entity_intent_endpoint_uses_intent_service():
    sdk = Mock()
    sdk.intent.set_intent.return_value = True
    client = create_app(sdk=sdk).test_client()

    response = client.put(
        "/api/entities/project-1/intent",
        json={"intent": "risk analysis", "goal": "assess exposure", "task_type": "risk_assessment"},
    )

    assert response.status_code == 200
    sdk.intent.set_intent.assert_called_once_with(
        entity_id="project-1",
        intent="risk analysis",
        goal="assess exposure",
        task_type="risk_assessment",
    )


def test_provenance_source_endpoint_validates_reliability():
    sdk = Mock()
    client = create_app(sdk=sdk).test_client()

    response = client.post(
        "/api/provenance/sources",
        json={"name": "Registry", "source_type": "official", "reliability": 1.1},
    )

    assert response.status_code == 400
    sdk.provenance.add_source.assert_not_called()


def test_provenance_source_endpoint_returns_source_uri():
    sdk = Mock()
    sdk.provenance.add_source.return_value = "http://sandarbha.io/entity/src-1"
    client = create_app(sdk=sdk).test_client()

    response = client.post(
        "/api/provenance/sources",
        json={"name": "Registry", "source_type": "official", "reliability": 0.95},
    )

    assert response.status_code == 201
    assert response.get_json()["uri"] == "http://sandarbha.io/entity/src-1"


def test_provenance_link_rejects_invalid_uri():
    sdk = Mock()
    client = create_app(sdk=sdk).test_client()

    response = client.post(
        "/api/provenance/links",
        json={"target_uri": "http://example.org/>", "source_uri": "http://example.org/source"},
    )

    assert response.status_code == 400
    sdk.provenance.link_to_source.assert_not_called()
