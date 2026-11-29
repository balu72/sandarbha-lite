"""Suggest possible duplicate entities based on normalized name similarity."""

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List

from ..infrastructure.client import FusekiClient


class EntityResolutionService:
    """Find same-type entities with similar names; never merges automatically."""

    def __init__(self, client: FusekiClient):
        self.client = client
        self.config = client.config

    @staticmethod
    def _normalize_name(name: str) -> str:
        return "".join(character for character in name.casefold() if character.isalnum())

    def find_candidates(
        self,
        entity_id: str,
        threshold: float = 0.85,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        """Return potential same-type duplicates ranked by name similarity."""
        if not isinstance(entity_id, str) or not re.fullmatch(
            r"[A-Za-z0-9._~-]+", entity_id
        ):
            raise ValueError("entity_id contains unsupported characters")
        if (
            isinstance(threshold, bool)
            or not isinstance(threshold, (int, float))
            or not 0.0 <= threshold <= 1.0
        ):
            raise ValueError("threshold must be between 0 and 1")
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise ValueError("limit must be between 1 and 100")

        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        entity = self.client.get_entity(entity_uri)
        name = entity.get("name", "")
        entity_type = entity.get("entityType", "")
        normalized_name = self._normalize_name(name)
        if not normalized_name or not entity_type:
            return []

        query = f"""
            SELECT DISTINCT ?candidate ?name ?type
            WHERE {{
                ?candidate sa:name ?name ;
                           sa:entityType ?type .
                FILTER(?candidate != <{entity_uri}>)
                FILTER(?type = "{self.client._escape(entity_type)}")
            }}
            LIMIT 1000
        """
        results = self.client.query(query)

        candidates = []
        seen = set()
        for binding in results.get("results", {}).get("bindings", []):
            candidate_uri = binding["candidate"]["value"]
            candidate_name = binding["name"]["value"]
            if candidate_uri in seen:
                continue
            seen.add(candidate_uri)

            candidate_normalized = self._normalize_name(candidate_name)
            if not candidate_normalized:
                continue
            score = SequenceMatcher(
                None, normalized_name, candidate_normalized
            ).ratio()
            if score >= threshold:
                candidates.append({
                    "uri": candidate_uri,
                    "name": candidate_name,
                    "entityType": binding["type"]["value"],
                    "match_score": round(score, 4),
                    "match_reason": "normalized_name_similarity",
                })

        candidates.sort(key=lambda candidate: candidate["match_score"], reverse=True)
        return candidates[:limit]
