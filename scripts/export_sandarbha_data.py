"""Export entities and reified relationship data from the active Fuseki graph."""

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

from src import Sandarbha


DEFAULT_PAGE_SIZE = 500
DEFAULT_MAX_TRIPLES = 100_000
MAX_PAGE_SIZE = 5_000
MAX_TRIPLES = 1_000_000


def _validate_limits(page_size: int, max_triples: int) -> None:
    if isinstance(page_size, bool) or not isinstance(page_size, int):
        raise ValueError("page_size must be an integer")
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}")
    if isinstance(max_triples, bool) or not isinstance(max_triples, int):
        raise ValueError("max_triples must be an integer")
    if not 1 <= max_triples <= MAX_TRIPLES:
        raise ValueError(f"max_triples must be between 1 and {MAX_TRIPLES}")


def _fetch_triples(
    sdk: Sandarbha,
    subject_pattern: str,
    page_size: int,
    remaining_limit: int,
) -> List[Dict[str, Any]]:
    triples: List[Dict[str, Any]] = []
    offset = 0
    while True:
        request_limit = min(page_size, remaining_limit - len(triples) + 1)
        query = f"""
            SELECT DISTINCT ?subject ?predicate ?object
            WHERE {{
                {subject_pattern}
                ?subject ?predicate ?object .
            }}
            ORDER BY ?subject ?predicate ?object
            LIMIT {request_limit}
            OFFSET {offset}
        """
        bindings = sdk.client.query(query).get("results", {}).get("bindings", [])
        if len(triples) + len(bindings) > remaining_limit:
            raise ValueError(
                f"data exceeds max_triples ({remaining_limit}); "
                "increase the export limit"
            )
        triples.extend(bindings)
        offset += len(bindings)
        if len(bindings) < request_limit:
            break
    return triples


def _group_triples(bindings: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for binding in bindings:
        subject = binding["subject"]["value"]
        grouped.setdefault(subject, []).append({
            "predicate": binding["predicate"],
            "object": binding["object"],
        })
    return grouped


def export_data(
    sdk: Sandarbha,
    page_size: int = DEFAULT_PAGE_SIZE,
    max_triples: int = DEFAULT_MAX_TRIPLES,
) -> Dict[str, Any]:
    """Fetch all entity and reified-relationship triples from the active graph."""
    _validate_limits(page_size, max_triples)
    entity_prefix = sdk.client._escape(sdk.config.entity_prefix)
    entity_pattern = f"""
        ?subject sa:entityType ?entity_type .
        FILTER(STRSTARTS(STR(?subject), "{entity_prefix}"))
    """
    entity_bindings = _fetch_triples(
        sdk,
        entity_pattern,
        page_size,
        max_triples,
    )
    remaining_limit = max_triples - len(entity_bindings)
    relationship_pattern = "?subject rdf:type sa:Relationship ."
    relationship_bindings = _fetch_triples(
        sdk,
        relationship_pattern,
        page_size,
        remaining_limit,
    ) if remaining_limit else []
    if remaining_limit == 0:
        probe = _fetch_triples(sdk, relationship_pattern, page_size, 1)
        if probe:
            raise ValueError(
                f"data exceeds max_triples ({max_triples}); "
                "increase the export limit"
            )

    return {
        "scope": {
            "dataset": sdk.config.dataset,
            "tenant_id": sdk.tenant_id,
            "graph_uri": sdk.client.graph_uri,
        },
        "counts": {
            "entities": len(_group_triples(entity_bindings)),
            "entity_triples": len(entity_bindings),
            "relationships": len(_group_triples(relationship_bindings)),
            "relationship_triples": len(relationship_bindings),
            "total_triples": len(entity_bindings) + len(relationship_bindings),
        },
        "entities": _group_triples(entity_bindings),
        "relationships": _group_triples(relationship_bindings),
    }


def write_export(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("sandarbha-export.json"))
    parser.add_argument("--fuseki-url")
    parser.add_argument("--dataset")
    parser.add_argument("--tenant-id")
    parser.add_argument("--page-size", type=int, default=DEFAULT_PAGE_SIZE)
    parser.add_argument("--max-triples", type=int, default=DEFAULT_MAX_TRIPLES)
    args = parser.parse_args()

    try:
        _validate_limits(args.page_size, args.max_triples)
        sdk = Sandarbha(
            fuseki_url=args.fuseki_url,
            dataset=args.dataset,
            tenant_id=args.tenant_id,
        )
        data = export_data(sdk, args.page_size, args.max_triples)
        write_export(args.output, data)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(
        f"Exported {data['counts']['entities']} entities and "
        f"{data['counts']['relationships']} relationships "
        f"({data['counts']['total_triples']} triples) to {args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
