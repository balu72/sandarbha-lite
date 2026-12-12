from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts.export_sandarbha_data import export_data, write_export
from src.infrastructure.config import SandarbhaConfig


def _binding(subject, predicate, obj, object_type="literal"):
    return {
        "subject": {"type": "uri", "value": subject},
        "predicate": {
            "type": "uri",
            "value": f"http://sandarbha.io/ontology#{predicate}",
        },
        "object": {"type": object_type, "value": obj},
    }


def _sdk(query_side_effect):
    client = Mock()
    client._escape.side_effect = lambda value: value
    client.query.side_effect = query_side_effect
    client.graph_uri = "http://sandarbha.io/tenants/test"
    return SimpleNamespace(
        client=client,
        config=SandarbhaConfig(dataset="sandarbha"),
        tenant_id="test",
    )


def test_export_pages_and_groups_entities_and_reified_relationships():
    entity_rows = [
        _binding("http://sandarbha.io/entity/a", "name", "Acme"),
        _binding(
            "http://sandarbha.io/entity/a",
            "entityType",
            "Organization",
        ),
        _binding(
            "http://sandarbha.io/entity/b",
            "name",
            "Beta",
        ),
    ]
    relationship_rows = [
        _binding(
            "http://sandarbha.io/relationship/1",
            "subject",
            "http://sandarbha.io/entity/a",
            "uri",
        ),
        _binding(
            "http://sandarbha.io/relationship/1",
            "object",
            "http://sandarbha.io/entity/b",
            "uri",
        ),
    ]

    def query_side_effect(query):
        if "sa:entityType" in query:
            rows = entity_rows
        else:
            rows = relationship_rows
        offset = int(query.rsplit("OFFSET ", 1)[1])
        limit = int(query.rsplit("LIMIT ", 1)[1].split()[0])
        return {
            "results": {
                "bindings": rows[offset : offset + limit],
            }
        }

    sdk = _sdk(query_side_effect)

    exported = export_data(sdk, page_size=2, max_triples=10)

    assert exported["scope"]["tenant_id"] == "test"
    assert exported["counts"] == {
        "entities": 2,
        "entity_triples": 3,
        "relationships": 1,
        "relationship_triples": 2,
        "total_triples": 5,
    }
    assert len(exported["entities"]["http://sandarbha.io/entity/a"]) == 2
    assert exported["relationships"]["http://sandarbha.io/relationship/1"][0][
        "object"
    ]["type"] == "uri"
    assert sdk.client.query.call_count == 4


def test_export_rejects_graph_larger_than_limit():
    rows = [
        _binding("http://sandarbha.io/entity/a", "name", "A"),
        _binding("http://sandarbha.io/entity/a", "description", "B"),
    ]
    sdk = _sdk(lambda query: {"results": {"bindings": rows}})

    with pytest.raises(ValueError, match="exceeds max_triples"):
        export_data(sdk, page_size=2, max_triples=1)


def test_write_export_creates_parent_directory_and_json(tmp_path):
    output = tmp_path / "nested" / "export.json"
    data = {"entities": {}, "relationships": {}}

    write_export(output, data)

    assert output.exists()
    assert output.read_text(encoding="utf-8").endswith("\n")
    assert '"entities"' in output.read_text(encoding="utf-8")
