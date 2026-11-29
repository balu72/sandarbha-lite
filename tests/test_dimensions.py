import json
import re
from datetime import datetime, timezone
from unittest.mock import MagicMock, Mock

import pytest

from src.core_services.entity_service import EntityService
from src.core_services.intent_service import IntentService
from src.core_services.provenance_service import ProvenanceService
from src.core_services.reasoning_service import ReasoningEngine
from src.core_services.relationship_service import RelationshipService
from src.infrastructure.config import SandarbhaConfig


def test_entity_creation_persists_intent_and_provenance_source():
    client = Mock()
    client.config = SandarbhaConfig(username=None, password=None)
    client._escape.side_effect = lambda value: value.replace('"', '\\"')

    EntityService(client).create_entity({
        "id": "project-1",
        "name": "Project One",
        "provenance": {
            "source": "official registry",
            "extractionMethod": "manual",
            "sourceUri": "http://sandarbha.io/entity/source-1",
        },
        "intent": {
            "intent": "risk analysis",
            "goal": "assess supply-chain exposure",
            "taskType": "risk_assessment",
        },
    })

    update = client.update.call_args.args[0]
    assert 'sa:source "official registry"' in update
    assert '<http://sandarbha.io/entity/source-1>' in update
    assert 'sa:intent "risk analysis"' in update
    assert 'sa:goal "assess supply-chain exposure"' in update
    assert 'sa:taskType "risk_assessment"' in update


def test_intent_context_formats_stored_intent_for_reasoning():
    client = Mock()
    client.query.return_value = {
        "results": {
            "bindings": [{
                "e": {"value": "http://sandarbha.io/entity/project-1"},
                "name": {"value": "Project One"},
                "intent": {"value": "risk analysis"},
                "goal": {"value": "assess exposure"},
                "taskType": {"value": "risk_assessment"},
            }]
        }
    }

    context = IntentService(client).get_intent_context_for_llm([
        "http://sandarbha.io/entity/project-1"
    ])

    assert context.startswith("ENTITY INTENT CONTEXT:")
    assert "Project One" in context
    assert "risk analysis" in context
    assert "assess exposure" in context
    assert "risk_assessment" in context


def test_provenance_source_escapes_literals_and_stores_url_as_anyuri():
    client = Mock()
    client.config = SandarbhaConfig()
    client._escape.side_effect = lambda value: value.replace('"', '\\"')
    client.update.return_value = True

    source_uri = ProvenanceService(client).add_source(
        name='Registry "A"',
        source_type="official",
        url="https://example.org/registry",
        reliability=0.95,
    )

    update = client.update.call_args.args[0]
    assert source_uri.startswith(client.config.entity_prefix + "src_")
    assert 'sa:sourceName "Registry \\"A\\""' in update
    assert 'sa:sourceUrl "https://example.org/registry"^^xsd:anyURI' in update
    assert 'sa:sourceReliability "0.95"^^xsd:float' in update


def test_provenance_source_rejects_out_of_range_reliability():
    client = Mock()
    client.config = SandarbhaConfig()

    with pytest.raises(ValueError, match="between 0 and 1"):
        ProvenanceService(client).add_source("Registry", "official", reliability=1.5)

    client.update.assert_not_called()


def test_relationship_creation_persists_provenance():
    client = Mock()
    client.config = SandarbhaConfig()
    client._escape.side_effect = lambda value: value.replace('"', '\\"')

    RelationshipService(client).create_relationship({
        "subject": "project-1",
        "predicate": "supplies",
        "object": "vendor-1",
        "provenance": {
            "source": "official registry",
            "extractionMethod": "manual review",
            "sourceUri": "http://sandarbha.io/entity/src-1",
        },
    })

    update = client.update.call_args.args[0]
    assert 'sa:source "official registry"' in update
    assert 'sa:extractionMethod "manual review"' in update
    assert '<http://sandarbha.io/entity/src-1>' in update


def test_extraction_metadata_uses_current_utc_time():
    client = Mock()
    client._escape.side_effect = lambda value: value
    before = datetime.now(timezone.utc)

    ProvenanceService(client).set_extraction_metadata(
        "http://sandarbha.io/relationship/rel-1",
        "manual review",
    )

    after = datetime.now(timezone.utc)
    update = client.update.call_args.args[0]
    timestamp = re.search(r'sa:extractedAt "([^"]+)"\^\^xsd:dateTime', update).group(1)
    extracted_at = datetime.fromisoformat(timestamp)
    assert before <= extracted_at <= after


def test_reasoning_prompt_includes_entity_intent_and_linked_source():
    client = Mock()
    client.config = SandarbhaConfig(openai_api_key="test")
    client.get_entity.return_value = {
        "name": "Project One",
        "entityType": "Project",
    }

    def query_result(query):
        if "SELECT ?e ?name ?intent ?goal ?taskType" in query:
            return {"results": {"bindings": [{
                "e": {"value": "http://sandarbha.io/entity/project-1"},
                "name": {"value": "Project One"},
                "intent": {"value": "risk analysis"},
                "goal": {"value": "assess exposure"},
                "taskType": {"value": "risk_assessment"},
            }]}}
        if "SELECT ?e ?name ?srcName ?srcType ?reliability ?url" in query:
            return {"results": {"bindings": [{
                "e": {"value": "http://sandarbha.io/entity/project-1"},
                "name": {"value": "Project One"},
                "srcName": {"value": "Registry"},
                "srcType": {"value": "official"},
                "reliability": {"value": "0.95"},
            }]}}
        return {"results": {"bindings": []}}

    client.query.side_effect = query_result
    engine = ReasoningEngine(client)
    engine.openai = MagicMock()
    engine.openai.chat.completions.create.return_value.choices[0].message.content = json.dumps({
        "answer": "Project One is under assessment.",
        "explanation": "Based on the available context.",
        "relevant_fact_uris": [],
        "confidence_score": 0.9,
        "sufficiency": "Sufficient",
    })

    result = engine.ask(
        question="What is Project One for?",
        entity_context_uris=["http://sandarbha.io/entity/project-1"],
        record_trace=False,
        follow_dependencies=False,
    )

    prompt = engine.openai.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    assert result["answer"] == "Project One is under assessment."
    assert "ENTITY INTENT CONTEXT" in prompt
    assert "risk analysis" in prompt
    assert "PROVENANCE & SOURCE RELIABILITY" in prompt
    assert "Registry (official)" in prompt
