"""Load entities referenced by a labeled-pairs CSV into Sandarbha/Fuseki."""

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Set

from src import Sandarbha


DEFAULT_INPUT = Path("data/synthetic_entity_resolution/labeled_pairs.csv")
REQUIRED_COLUMNS = {
    "left_entity_id",
    "right_entity_id",
    "left_name",
    "right_name",
    "left_description",
    "right_description",
    "is_match",
}
ENTITY_ID_PATTERN = re.compile(r"[A-Za-z0-9._~-]+")
PREDICATES = {"partnersWith", "suppliesTo", "competesWith", "buysFrom"}


def read_entities(path: Path) -> List[Dict[str, Any]]:
    """Parse CSV sides into unique entities; never copy labels into entities."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None:
            raise ValueError("CSV must include a header row")
        missing_columns = REQUIRED_COLUMNS - set(reader.fieldnames)
        if missing_columns:
            raise ValueError(
                "CSV is missing required columns: "
                + ", ".join(sorted(missing_columns))
            )

        entities: Dict[str, Dict[str, Any]] = {}
        row_count = 0
        for row_number, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"CSV row {row_number} has extra values")
            label = (row.get("is_match") or "").strip().casefold()
            if label not in {"true", "false"}:
                raise ValueError(
                    f"CSV row {row_number} is_match must be true or false"
                )
            row_count += 1

            for side in ("left", "right"):
                entity_id = (row.get(f"{side}_entity_id") or "").strip()
                name = (row.get(f"{side}_name") or "").strip()
                description = (row.get(f"{side}_description") or "").strip()
                if not entity_id or not ENTITY_ID_PATTERN.fullmatch(entity_id):
                    raise ValueError(
                        f"CSV row {row_number} has an invalid {side}_entity_id"
                    )
                if not name:
                    raise ValueError(
                        f"CSV row {row_number} must include {side}_name"
                    )

                entity = {
                    "id": entity_id,
                    "name": name,
                    "entityType": "Organization",
                    "description": description,
                    "properties": {"synthetic": True},
                    "provenance": {
                        "source": "Synthetic labeled-pair dataset",
                        "extractionMethod": "csv_entity_loader",
                    },
                }
                existing = entities.get(entity_id)
                if existing is not None and (
                    existing["name"] != name
                    or existing["description"] != description
                ):
                    raise ValueError(
                        f"CSV row {row_number} has conflicting data for "
                        f"entity ID {entity_id}"
                    )
                entities[entity_id] = entity

        if row_count == 0:
            raise ValueError("CSV must contain at least one labeled pair")
        return list(entities.values())


def load_entities(entities: List[Dict[str, Any]], sdk: Sandarbha) -> Dict[str, int]:
    """Create missing entity nodes; leave evaluation labels outside the graph."""
    inserted = 0
    skipped = 0
    for entity in entities:
        entity_id = str(entity["id"])
        query = f"""
            SELECT ?entity
            WHERE {{
                ?entity sa:entityId "{sdk.client._escape(entity_id)}" .
            }}
            LIMIT 1
        """
        bindings = sdk.client.query(query).get("results", {}).get("bindings", [])
        if bindings:
            skipped += 1
            continue
        sdk.entities.create_entity(entity)
        inserted += 1
    return {"inserted": inserted, "skipped": skipped}


def read_relationships(path: Path, entity_ids: Set[str]) -> List[Dict[str, Any]]:
    """Read generated relationship records and reject dangling endpoints."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid relationship JSON: {error}") from error
    if not isinstance(document, dict) or not isinstance(
        document.get("relationships"), list
    ):
        raise ValueError("relationship JSON must contain a relationships list")

    relationships = []
    seen_ids = set()
    for index, relationship in enumerate(document["relationships"], start=1):
        if not isinstance(relationship, dict):
            raise ValueError(f"relationship {index} must be a JSON object")
        relationship_id = relationship.get("id")
        subject = relationship.get("subject")
        obj = relationship.get("object")
        predicate = relationship.get("predicate")
        if (
            not isinstance(relationship_id, str)
            or not ENTITY_ID_PATTERN.fullmatch(relationship_id)
        ):
            raise ValueError(f"relationship {index} has an invalid id")
        if relationship_id in seen_ids:
            raise ValueError(f"duplicate relationship id: {relationship_id}")
        seen_ids.add(relationship_id)
        if (
            not isinstance(subject, str)
            or not ENTITY_ID_PATTERN.fullmatch(subject)
            or not isinstance(obj, str)
            or not ENTITY_ID_PATTERN.fullmatch(obj)
            or subject not in entity_ids
            or obj not in entity_ids
        ):
            raise ValueError(
                f"relationship {relationship_id} references an entity absent "
                "from the labeled-pairs CSV"
            )
        if not isinstance(predicate, str) or predicate not in PREDICATES:
            raise ValueError(f"relationship {relationship_id} has an invalid predicate")
        relationships.append(relationship)
    return relationships


def load_relationships(
    relationships: List[Dict[str, Any]],
    sdk: Sandarbha,
) -> Dict[str, int]:
    """Create missing reified relationships, skipping existing IDs."""
    inserted = 0
    skipped = 0
    for relationship in relationships:
        relationship_uri = (
            f"{sdk.config.relationship_prefix}{relationship['id']}"
        )
        query = f"""
            SELECT ?relationship
            WHERE {{
                <{relationship_uri}> rdf:type sa:Relationship .
            }}
            LIMIT 1
        """
        bindings = sdk.client.query(query).get("results", {}).get("bindings", [])
        if bindings:
            skipped += 1
            continue
        sdk.relationships.create_relationship(relationship)
        inserted += 1
    return {"inserted": inserted, "skipped": skipped}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument(
        "--relationships",
        type=Path,
        help="Optional relationships.json produced by the synthetic-data generator.",
    )
    parser.add_argument("--fuseki-url")
    parser.add_argument("--dataset")
    parser.add_argument("--tenant-id")
    args = parser.parse_args()

    try:
        entities = read_entities(args.input)
        relationships = (
            read_relationships(
                args.relationships,
                {str(entity["id"]) for entity in entities},
            )
            if args.relationships
            else []
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))

    sdk = Sandarbha(
        fuseki_url=args.fuseki_url,
        dataset=args.dataset,
        tenant_id=args.tenant_id,
    )
    result = load_entities(entities, sdk)
    relationship_result = load_relationships(relationships, sdk)
    print(
        f"Loaded nodes into {sdk.config.query_endpoint}: "
        f"{result['inserted']} inserted, {result['skipped']} already present."
    )
    if args.relationships:
        print(
            f"Loaded relationships: {relationship_result['inserted']} inserted, "
            f"{relationship_result['skipped']} already present."
        )
    if args.tenant_id:
        print(f"Tenant graph: {sdk.client.graph_uri}")
    print("Pair labels were not written to Fuseki.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
