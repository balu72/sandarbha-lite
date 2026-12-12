import json
from unittest.mock import Mock

import pytest

from scripts.generate_synthetic_dataset import (
    generate_dataset,
    write_dataset,
)
from scripts.evaluate_entity_resolution import load_labeled_pairs
from scripts.load_labeled_pairs_to_fuseki import (
    load_entities,
    load_relationships,
    load_entities as load_labeled_entities,
    read_entities,
    read_relationships,
)


def test_synthetic_dataset_is_reproducible_and_keeps_labels_separate():
    first_entities, first_relationships, first_labels = generate_dataset(
        entity_count=5,
        seed=17,
    )
    second_entities, second_relationships, second_labels = generate_dataset(
        entity_count=5,
        seed=17,
    )

    assert first_entities == second_entities
    assert first_relationships == second_relationships
    assert first_labels == second_labels
    assert len(first_entities) == 20
    assert first_relationships
    assert len(first_labels) >= 15
    assert {row["is_match"] for row in first_labels} == {"true", "false"}
    assert len({entity["id"] for entity in first_entities}) == len(first_entities)
    assert all(
        "identity_group" not in entity["properties"]
        and "record_variant" not in entity["properties"]
        for entity in first_entities
    )
    assert all(
        not any(key in entity for key in ("is_match", "match_label"))
        for entity in first_entities
    )


def test_generated_label_csv_can_be_used_by_evaluator(tmp_path):
    entities, relationships, labels = generate_dataset(entity_count=5, seed=8)

    _, relationships_path, labels_path = write_dataset(
        tmp_path,
        entities,
        relationships,
        labels,
        seed=8,
    )
    loaded_labels = load_labeled_pairs(labels_path)
    relationship_data = json.loads(relationships_path.read_text(encoding="utf-8"))

    assert len(loaded_labels) == len(labels)
    assert any(pair["is_match"] for pair in loaded_labels)
    assert any(not pair["is_match"] for pair in loaded_labels)
    assert all(pair["description_similarity"] is not None for pair in loaded_labels)
    assert relationship_data["relationship_count"] == len(relationships)


def test_synthetic_relationship_json_loads_with_csv_entities(tmp_path):
    entities, relationships, labels = generate_dataset(entity_count=5, seed=18)
    _, relationships_path, labels_path = write_dataset(
        tmp_path,
        entities,
        relationships,
        labels,
        seed=18,
    )
    entity_nodes = read_entities(labels_path)

    loaded_relationships = read_relationships(
        relationships_path,
        {entity["id"] for entity in entity_nodes},
    )

    assert loaded_relationships == relationships


def test_positive_variants_share_neighbors_and_hard_negatives_have_other_links():
    entities, relationships, _ = generate_dataset(entity_count=8, seed=3)
    entity_by_id = {entity["id"]: entity for entity in entities}
    by_subject = {}
    for relationship in relationships:
        by_subject.setdefault(relationship["subject"], set()).add(
            (relationship["predicate"], relationship["object"])
        )

    identity_group = {}
    for entity in entities:
        record_kind = entity["name"].split()[-1]
        if record_kind == "Inc.":
            identity_group[entity["id"]] = "canonical"
        elif record_kind == "LLC":
            identity_group[entity["id"]] = "legal"
        elif entity["name"].endswith("Ltd."):
            identity_group[entity["id"]] = "hard_negative"
        else:
            identity_group[entity["id"]] = "reordered"

    canonical = next(entity for entity in entities if entity["name"].endswith("Inc."))
    group_number = canonical["name"].split()[-2]
    same_group = [
        entity
        for entity in entities
        if group_number in entity["name"].split()
    ]
    positive_neighbors = [
        by_subject[entity["id"]]
        for entity in same_group
        if identity_group[entity["id"]] != "hard_negative"
    ]
    negative_neighbors = [
        by_subject[entity["id"]]
        for entity in same_group
        if identity_group[entity["id"]] == "hard_negative"
    ]
    assert positive_neighbors and all(
        neighbors == positive_neighbors[0] for neighbors in positive_neighbors
    )
    assert negative_neighbors
    assert negative_neighbors[0] != positive_neighbors[0]
    assert all(
        relationship["subject"] in entity_by_id
        and relationship["object"] in entity_by_id
        for relationship in relationships
    )


def test_loading_generated_entities_skips_existing_ids():
    entities, _, _ = generate_dataset(entity_count=2, seed=4)
    sdk = Mock()
    sdk.client._escape.side_effect = lambda value: value
    sdk.client.query.side_effect = [
        {"results": {"bindings": []}},
        {"results": {"bindings": [{"entity": {"value": "existing"}}]}},
    ]

    result = load_entities(entities[:2], sdk)

    assert result == {"inserted": 1, "skipped": 1}
    sdk.entities.create_entity.assert_called_once_with(entities[0])


def test_generator_rejects_invalid_size_and_seed():
    with pytest.raises(ValueError, match="entity_count"):
        generate_dataset(entity_count=0)
    with pytest.raises(ValueError, match="seed"):
        generate_dataset(seed=-1)


def test_labeled_pairs_loader_deduplicates_nodes_without_importing_labels(tmp_path):
    entities, relationships, labels = generate_dataset(entity_count=3, seed=12)
    _, _, labels_path = write_dataset(
        tmp_path,
        entities,
        relationships,
        labels,
        seed=12,
    )

    nodes = read_entities(labels_path)

    assert len(nodes) == len(entities)
    assert all("is_match" not in node for node in nodes)
    assert all(node["entityType"] == "Organization" for node in nodes)


def test_labeled_pairs_loader_rejects_conflicting_entity_data(tmp_path):
    csv_path = tmp_path / "conflicting.csv"
    csv_path.write_text(
        "left_entity_id,right_entity_id,left_name,right_name,"
        "left_description,right_description,is_match\n"
        "same,right-1,First Name,Right One,First description,,true\n"
        "same,right-2,Different Name,Right Two,First description,,false\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="conflicting data"):
        read_entities(csv_path)


def test_labeled_pair_nodes_load_skips_existing_fuseki_ids():
    sdk = Mock()
    sdk.client._escape.side_effect = lambda value: value
    sdk.client.query.side_effect = [
        {"results": {"bindings": []}},
        {"results": {"bindings": [{"entity": {"value": "existing"}}]}},
    ]
    entities = [
        {"id": "new-entity", "name": "New Entity"},
        {"id": "existing-entity", "name": "Existing Entity"},
    ]

    result = load_labeled_entities(entities, sdk)

    assert result == {"inserted": 1, "skipped": 1}
    sdk.entities.create_entity.assert_called_once_with(entities[0])


def test_loading_generated_relationships_skips_existing_ids():
    _, relationships, _ = generate_dataset(entity_count=3, seed=9)
    sdk = Mock()
    sdk.config.relationship_prefix = "http://sandarbha.io/relationship/"
    sdk.client.query.side_effect = [
        {"results": {"bindings": []}},
        {"results": {"bindings": [{"relationship": {"value": "existing"}}]}},
    ]

    result = load_relationships(relationships[:2], sdk)

    assert result == {"inserted": 1, "skipped": 1}
    sdk.relationships.create_relationship.assert_called_once_with(relationships[0])
