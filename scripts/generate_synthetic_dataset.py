"""Generate synthetic entity-resolution records for a local Sandarbha dataset."""

import argparse
import csv
import hashlib
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src import Sandarbha
from scripts.load_labeled_pairs_to_fuseki import load_entities, load_relationships


ADJECTIVES = (
    "Amber", "Blue", "Cedar", "Copper", "Golden", "Silver", "Summit",
    "United", "Western", "Willow", "Bright", "Northstar",
)
NOUNS = (
    "Bridge", "Harbor", "Maple", "Pioneer", "Ridge", "Valley", "Beacon",
    "Crown", "Meadow", "River", "Stone", "Vista",
)
SECTORS = (
    "Logistics", "Energy", "Foods", "Software", "Materials", "Healthcare",
    "Security", "Textiles",
)
DESCRIPTIONS = {
    "Logistics": "regional freight transport and warehouse operations",
    "Energy": "renewable power generation and grid services",
    "Foods": "food processing and wholesale distribution",
    "Software": "business software development and cloud services",
    "Materials": "industrial materials manufacturing and supply",
    "Healthcare": "medical equipment distribution and clinical services",
    "Security": "physical security systems and monitoring services",
    "Textiles": "technical fabric production and garment manufacturing",
}
CSV_COLUMNS = (
    "left_entity_id",
    "right_entity_id",
    "left_name",
    "right_name",
    "left_description",
    "right_description",
    "is_match",
)
ENTITY_KINDS = ("canonical", "reordered", "legal_variant", "hard_negative")


def generate_dataset(
    entity_count: int = 50,
    seed: int = 42,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, str]]]:
    """Create reproducible entities, relationships, and separate pair labels."""
    if isinstance(entity_count, bool) or not isinstance(entity_count, int):
        raise ValueError("entity_count must be an integer")
    if not 1 <= entity_count <= 10_000:
        raise ValueError("entity_count must be between 1 and 10000")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a non-negative integer")

    rng = random.Random(seed)
    identities = []
    for index in range(entity_count):
        adjective = ADJECTIVES[index % len(ADJECTIVES)]
        noun = NOUNS[(index // len(ADJECTIVES)) % len(NOUNS)]
        sector = SECTORS[(index * 3 + rng.randrange(len(SECTORS))) % len(SECTORS)]
        other_sector = next(
            candidate
            for candidate in SECTORS
            if candidate != sector
        )
        number = index + 1
        canonical_name = f"{adjective} {noun} {sector} {number:04d} Inc."
        description = (
            f"{adjective} {noun} provides {DESCRIPTIONS[sector]} "
            f"across synthetic region {number:04d}."
        )
        identities.append({
            "index": index,
            "adjective": adjective,
            "noun": noun,
            "sector": sector,
            "other_sector": other_sector,
            "canonical_name": canonical_name,
            "description": description,
        })

    entities: List[Dict[str, Any]] = []
    entities_by_id: Dict[str, Dict[str, Any]] = {}
    identity_ids: List[Dict[str, str]] = []
    labels: List[Dict[str, str]] = []
    canonical_ids = []
    for identity in identities:
        index = identity["index"]
        adjective = identity["adjective"]
        noun = identity["noun"]
        sector = identity["sector"]
        number = index + 1
        records = {
            "canonical": {
                "name": identity["canonical_name"],
                "description": identity["description"],
            },
            "reordered": {
                "name": f"{noun} {adjective} {sector} {number:04d}",
                "description": (
                    f"Synthetic region {number:04d} operations for {adjective} "
                    f"{noun}: {DESCRIPTIONS[sector]}."
                ),
            },
            "legal_variant": {
                "name": f"{adjective} {noun} {sector} {number:04d} LLC",
                "description": identity["description"],
            },
            "hard_negative": {
                "name": (
                    f"{adjective} {noun} {identity['other_sector']} "
                    f"{number:04d} Ltd."
                ),
                "description": (
                    f"{adjective} {noun} provides "
                    f"{DESCRIPTIONS[identity['other_sector']]} in synthetic "
                    f"region {number:04d}."
                ),
            },
        }
        ids = {}
        for kind in ENTITY_KINDS:
            digest = hashlib.sha256(
                f"{seed}:{index}:{kind}".encode("utf-8")
            ).hexdigest()[:12]
            entity_id = f"synthetic-{seed:04d}-{digest}"
            ids[kind] = entity_id
            entity = {
                "id": entity_id,
                "name": records[kind]["name"],
                "entityType": "Organization",
                "description": records[kind]["description"],
                "properties": {
                    "synthetic": True,
                    "synthetic_seed": seed,
                },
                "provenance": {
                    "source": "Synthetic Source",
                    "extractionMethod": "deterministic_synthetic_generator",
                },
            }
            entities.append(entity)
            entities_by_id[entity_id] = entity
            if kind == "canonical":
                canonical_ids.append(entity_id)
        identity_ids.append(ids)

        for variant in ("reordered", "legal_variant"):
            labels.append(_label_row(
                entities_by_id,
                ids["canonical"],
                ids[variant],
                "true",
            ))
        labels.append(_label_row(
            entities_by_id,
            ids["canonical"],
            ids["hard_negative"],
            "false",
        ))

    if entity_count > 1:
        for index, left_id in enumerate(canonical_ids):
            right_id = canonical_ids[(index + max(1, entity_count // 2)) % entity_count]
            if left_id < right_id:
                labels.append(
                    _label_row(entities_by_id, left_id, right_id, "false")
                )

    relationships = _generate_relationships(identity_ids, seed)
    return entities, relationships, labels


def _generate_relationships(
    identity_ids: List[Dict[str, str]],
    seed: int,
) -> List[Dict[str, Any]]:
    """Give duplicate records shared neighbors and hard negatives distinct ones."""
    relationships = []
    identity_count = len(identity_ids)
    if identity_count < 2:
        return relationships

    positive_variants = ("canonical", "reordered", "legal_variant")
    for index, ids in enumerate(identity_ids):
        for kind in positive_variants:
            for edge_index, offset in enumerate((1, 3)):
                target_index = (index + offset) % identity_count
                if target_index == index:
                    continue
                relationships.append(_relationship_record(
                    seed,
                    index,
                    kind,
                    edge_index,
                    ids[kind],
                    identity_ids[target_index]["canonical"],
                    ("partnersWith", "suppliesTo")[edge_index],
                    (0.95, 0.8)[edge_index],
                ))

        for edge_index, offset in enumerate((2, 4)):
            target_index = (index + offset) % identity_count
            if target_index == index:
                continue
            relationships.append(_relationship_record(
                seed,
                index,
                "hard_negative",
                edge_index,
                ids["hard_negative"],
                identity_ids[target_index]["canonical"],
                ("competesWith", "buysFrom")[edge_index],
                (0.9, 0.75)[edge_index],
            ))
    return relationships


def _relationship_record(
    seed: int,
    identity_index: int,
    source_kind: str,
    edge_index: int,
    subject_id: str,
    object_id: str,
    predicate: str,
    confidence: float,
) -> Dict[str, Any]:
    relationship_digest = hashlib.sha256(
        f"{seed}:{identity_index}:{source_kind}:{edge_index}".encode("utf-8")
    ).hexdigest()[:16]
    return {
        "id": f"synthetic-{seed:04d}-rel-{relationship_digest}",
        "subject": subject_id,
        "predicate": predicate,
        "object": object_id,
        "confidence": {"score": confidence},
        "provenance": {
            "source": "Synthetic relationship network",
            "extractionMethod": "deterministic_synthetic_generator",
        },
    }


def _label_row(
    entities_by_id: Dict[str, Dict[str, Any]],
    left_id: str,
    right_id: str,
    is_match: str,
) -> Dict[str, str]:
    left = entities_by_id[left_id]
    right = entities_by_id[right_id]
    return {
        "left_entity_id": left_id,
        "right_entity_id": right_id,
        "left_name": left["name"],
        "right_name": right["name"],
        "left_description": left["description"],
        "right_description": right["description"],
        "is_match": is_match,
    }


def write_dataset(
    output_dir: Path,
    entities: List[Dict[str, Any]],
    relationships: List[Dict[str, Any]],
    labels: List[Dict[str, str]],
    seed: int,
) -> Tuple[Path, Path, Path]:
    """Write entity and relationship JSON with separate evaluation labels."""
    output_dir.mkdir(parents=True, exist_ok=True)
    entities_path = output_dir / "entities.json"
    relationships_path = output_dir / "relationships.json"
    labels_path = output_dir / "labeled_pairs.csv"
    for path, key, count_key, values in (
        (entities_path, "entities", "entity_count", entities),
        (
            relationships_path,
            "relationships",
            "relationship_count",
            relationships,
        ),
    ):
        path.write_text(
            json.dumps(
                {"seed": seed, count_key: len(values), key: values},
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
    with labels_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(labels)
    return entities_path, relationships_path, labels_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entity-count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/synthetic_entity_resolution"),
    )
    parser.add_argument(
        "--load",
        action="store_true",
        help="Also insert generated entities into the configured Fuseki dataset.",
    )
    parser.add_argument(
        "--tenant-id",
        help="Optional tenant graph to use when --load is specified.",
    )
    args = parser.parse_args()

    try:
        entities, relationships, labels = generate_dataset(
            args.entity_count,
            args.seed,
        )
        entities_path, relationships_path, labels_path = write_dataset(
            args.output_dir,
            entities,
            relationships,
            labels,
            args.seed,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(f"Generated {len(entities)} entities: {entities_path}")
    print(
        f"Generated {len(relationships)} relationships: {relationships_path}"
    )
    print(
        f"Generated {len(labels)} labeled pairs "
        f"({sum(row['is_match'] == 'true' for row in labels)} matches): "
        f"{labels_path}"
    )
    print(
        "Example entity ID for sb.entity_resolution.find_candidates: "
        f"{entities[0]['id']}"
    )
    if args.load:
        sdk = Sandarbha(tenant_id=args.tenant_id)
        entity_summary = load_entities(entities, sdk)
        relationship_summary = load_relationships(relationships, sdk)
        print(
            f"Loaded into Sandarbha: {entity_summary['inserted']} entities and "
            f"{relationship_summary['inserted']} relationships inserted; "
            f"{entity_summary['skipped']} entities and "
            f"{relationship_summary['skipped']} relationships already present"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
