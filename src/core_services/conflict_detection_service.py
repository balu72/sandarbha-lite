"""Identify candidate conflicts between reified graph relationships."""

import re
from typing import Any, Dict, List, Optional

from ..infrastructure.client import FusekiClient


class ConflictDetectionService:
    """Find different objects asserted for the same subject and predicate."""

    def __init__(self, client: FusekiClient):
        self.client = client
        self.config = client.config

    def detect_conflicts(
        self,
        entity_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Return conflict candidates; callers should verify temporal semantics."""
        if entity_id is not None and (
            not isinstance(entity_id, str)
            or not re.fullmatch(r"[A-Za-z0-9._~-]+", entity_id)
        ):
            raise ValueError("entity_id contains unsupported characters")
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 1000
        ):
            raise ValueError("limit must be between 1 and 1000")

        subject_filter = ""
        if entity_id:
            entity_uri = f"{self.config.entity_prefix}{entity_id}"
            subject_filter = f"FILTER(?subject = <{entity_uri}>)"

        query = f"""
            SELECT DISTINCT
                ?subject ?predicate ?rel1 ?object1 ?confidence1 ?validFrom1 ?validTo1
                ?rel2 ?object2 ?confidence2 ?validFrom2 ?validTo2
            WHERE {{
                ?rel1 rdf:type sa:Relationship ;
                      sa:subject ?subject ;
                      sa:predicate ?predicate ;
                      sa:object ?object1 .
                ?rel2 rdf:type sa:Relationship ;
                      sa:subject ?subject ;
                      sa:predicate ?predicate ;
                      sa:object ?object2 .
                FILTER(STR(?rel1) < STR(?rel2) && ?object1 != ?object2)
                {subject_filter}
                OPTIONAL {{ ?rel1 sa:confidence ?confidence1 }}
                OPTIONAL {{ ?rel1 sa:validFrom ?validFrom1 }}
                OPTIONAL {{ ?rel1 sa:validTo ?validTo1 }}
                OPTIONAL {{ ?rel2 sa:confidence ?confidence2 }}
                OPTIONAL {{ ?rel2 sa:validFrom ?validFrom2 }}
                OPTIONAL {{ ?rel2 sa:validTo ?validTo2 }}
            }}
            LIMIT {limit}
        """
        results = self.client.query(query)

        conflicts = []
        seen = set()
        for binding in results.get("results", {}).get("bindings", []):
            pair = (binding["rel1"]["value"], binding["rel2"]["value"])
            if pair in seen:
                continue
            seen.add(pair)
            conflicts.append({
                "subject": binding["subject"]["value"],
                "predicate": binding["predicate"]["value"],
                "conflict_type": "same_subject_predicate_different_object",
                "claims": [
                    self._claim(binding, "1"),
                    self._claim(binding, "2"),
                ],
            })
        return conflicts

    @staticmethod
    def _claim(binding: Dict[str, Any], suffix: str) -> Dict[str, Any]:
        claim = {
            "relationship_uri": binding[f"rel{suffix}"]["value"],
            "object": {
                "value": binding[f"object{suffix}"]["value"],
                "type": binding[f"object{suffix}"]["type"],
            },
        }
        for field in ("confidence", "validFrom", "validTo"):
            key = f"{field}{suffix}"
            if key in binding:
                claim[field] = binding[key]["value"]
        return claim
