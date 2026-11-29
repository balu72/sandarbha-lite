"""Bounded breadth-first retrieval over reified graph relationships."""

from typing import Any, Dict, List, Set
from urllib.parse import urlsplit

from ..infrastructure.client import FusekiClient


class RetrievalService:
    """Retrieve a bidirectional entity neighborhood up to a bounded hop depth."""

    MAX_DEPTH = 5
    MAX_RELATIONSHIPS = 1000

    def __init__(self, client: FusekiClient):
        self.client = client

    @staticmethod
    def _is_safe_uri(uri: str) -> bool:
        if not isinstance(uri, str) or not uri or any(
            character.isspace() or character in '<>"{}|\\^`' for character in uri
        ):
            return False
        try:
            parsed = urlsplit(uri)
        except ValueError:
            return False
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)

    def get_neighborhood(
        self,
        entity_uri: str,
        depth: int = 1,
        limit: int = 100,
    ) -> Dict[str, Any]:
        """Return discovered entity URIs and unique reified relationships."""
        if not self._is_safe_uri(entity_uri):
            raise ValueError("entity_uri must be a valid HTTP(S) URI")
        if (
            isinstance(depth, bool)
            or not isinstance(depth, int)
            or not 1 <= depth <= self.MAX_DEPTH
        ):
            raise ValueError(f"depth must be between 1 and {self.MAX_DEPTH}")
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= self.MAX_RELATIONSHIPS
        ):
            raise ValueError(
                f"limit must be between 1 and {self.MAX_RELATIONSHIPS}"
            )

        discovered: Set[str] = {entity_uri}
        frontier: Set[str] = {entity_uri}
        relationships: Dict[str, Dict[str, Any]] = {}

        for _ in range(depth):
            remaining = limit - len(relationships)
            if not frontier or remaining <= 0:
                break

            values = " ".join(f"<{uri}>" for uri in sorted(frontier))
            query = f"""
                SELECT DISTINCT
                    ?rel ?subject ?predicate ?object ?confidence ?validFrom ?validTo
                    ?source ?narrative ?dimension ?classification ?extractionMethod
                WHERE {{
                    ?rel rdf:type sa:Relationship ;
                         sa:subject ?subject ;
                         sa:predicate ?predicate ;
                         sa:object ?object .
                    VALUES ?focus {{ {values} }}
                    FILTER(?subject = ?focus || ?object = ?focus)
                    OPTIONAL {{ ?rel sa:confidence ?confidence }}
                    OPTIONAL {{ ?rel sa:validFrom ?validFrom }}
                    OPTIONAL {{ ?rel sa:validTo ?validTo }}
                    OPTIONAL {{ ?rel sa:source ?source }}
                    OPTIONAL {{ ?rel sa:narrative ?narrative }}
                    OPTIONAL {{ ?rel sa:dimension ?dimension }}
                    OPTIONAL {{ ?rel sa:dataClassification ?classification }}
                    OPTIONAL {{ ?rel sa:extractionMethod ?extractionMethod }}
                }}
                LIMIT {remaining}
            """
            results = self.client.query(query)
            next_frontier = set()
            for binding in results.get("results", {}).get("bindings", []):
                rel_uri = binding["rel"]["value"]
                if rel_uri not in relationships:
                    relationships[rel_uri] = self._format_relationship(binding)

                for endpoint in ("subject", "object"):
                    value = binding[endpoint]
                    if (
                        value.get("type") == "uri"
                        and self._is_safe_uri(value["value"])
                        and value["value"] not in discovered
                    ):
                        discovered.add(value["value"])
                        next_frontier.add(value["value"])
            frontier = next_frontier

        return {
            "root_uri": entity_uri,
            "depth": depth,
            "entities": sorted(discovered),
            "relationships": sorted(
                relationships.values(), key=lambda relationship: relationship["rel_uri"]
            ),
        }

    @staticmethod
    def _format_relationship(binding: Dict[str, Any]) -> Dict[str, Any]:
        context = {
            "confidence": float(binding["confidence"]["value"])
            if "confidence" in binding else 1.0,
            "validFrom": binding.get("validFrom", {}).get("value"),
            "validTo": binding.get("validTo", {}).get("value"),
            "source": binding.get("source", {}).get("value"),
            "narrative": binding.get("narrative", {}).get("value"),
            "dimension": binding.get("dimension", {}).get("value"),
            "dataClassification": binding.get("classification", {}).get(
                "value", "internal"
            ),
            "extractionMethod": binding.get("extractionMethod", {}).get("value"),
        }
        return {
            "rel_uri": binding["rel"]["value"],
            "subject": binding["subject"]["value"],
            "predicate": binding["predicate"]["value"].split("#")[-1],
            "object": binding["object"]["value"],
            "context": context,
        }
