"""Suggest possible duplicate entities based on normalized name similarity."""

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from ..infrastructure.client import FusekiClient


class EntityResolutionService:
    """Find same-type entities with similar names; never merges automatically."""

    CANDIDATE_PAGE_SIZE = 500
    MAX_SCAN_LIMIT = 100_000

    def __init__(self, client: FusekiClient):
        self.client = client
        self.config = client.config

    @staticmethod
    def _normalize_name(name: str) -> str:
        normalized = unicodedata.normalize(
            "NFKD",
            unicodedata.normalize("NFKC", name).casefold(),
        )
        tokens = []
        token = []
        for character in normalized:
            if unicodedata.combining(character):
                continue
            if character.isalnum():
                token.append(character)
            elif token:
                tokens.append("".join(token))
                token = []
        if token:
            tokens.append("".join(token))
        return " ".join(tokens)

    @staticmethod
    def _name_similarity(left: str, right: str) -> float:
        left_tokens = left.split()
        right_tokens = right.split()
        character_score = SequenceMatcher(
            None,
            "".join(left_tokens),
            "".join(right_tokens),
        ).ratio()
        token_order_independent_score = SequenceMatcher(
            None,
            " ".join(sorted(left_tokens)),
            " ".join(sorted(right_tokens)),
        ).ratio()
        return max(character_score, token_order_independent_score)

    def find_candidates(
        self,
        entity_id: str,
        threshold: float = 0.85,
        limit: int = 20,
        scan_limit: int = 10_000,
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
        if (
            isinstance(scan_limit, bool)
            or not isinstance(scan_limit, int)
            or not 1 <= scan_limit <= self.MAX_SCAN_LIMIT
        ):
            raise ValueError(
                f"scan_limit must be between 1 and {self.MAX_SCAN_LIMIT}"
            )

        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        source_data = self._get_match_data(entity_uri)
        source_names = set()
        for binding in source_data:
            normalized_name = self._normalize_name(binding["name"]["value"])
            if normalized_name:
                source_names.add(normalized_name)
        entity_types = sorted({
            binding["type"]["value"] for binding in source_data
        })
        if not source_names or not entity_types:
            return []

        candidates: Dict[str, Dict[str, Any]] = {}
        cursor = None
        scanned = 0
        while True:
            page_limit = min(
                self.CANDIDATE_PAGE_SIZE,
                scan_limit - scanned + 1,
            )
            bindings = self._get_candidate_page(
                entity_uri,
                entity_types,
                cursor,
                page_limit,
            )
            if scanned + len(bindings) > scan_limit:
                raise ValueError(
                    "candidate scan exceeds scan_limit "
                    f"({scan_limit}); increase the limit"
                )
            if not bindings:
                break

            for binding in bindings:
                candidate_uri = binding["candidate"]["value"]
                candidate_name = binding["name"]["value"]
                candidate_type = binding["type"]["value"]
                candidate_normalized = self._normalize_name(candidate_name)
                if not candidate_normalized:
                    continue
                score = max(
                    self._name_similarity(source_name, candidate_normalized)
                    for source_name in source_names
                )
                if score < threshold:
                    continue

                candidate = candidates.get(candidate_uri)
                match_key = (candidate_name, candidate_type)
                if (
                    candidate is None
                    or score > candidate["match_score"]
                    or (
                        score == candidate["match_score"]
                        and match_key < (candidate["name"], candidate["entityType"])
                    )
                ):
                    candidates[candidate_uri] = {
                        "uri": candidate_uri,
                        "name": candidate_name,
                        "entityType": candidate_type,
                        "match_score": score,
                        "match_reason": "normalized_name_similarity",
                    }

            scanned += len(bindings)
            last = bindings[-1]
            cursor = (
                last["candidate"]["value"],
                last["name"]["value"],
                last["type"]["value"],
            )
            if len(bindings) < page_limit:
                break

        ranked = sorted(
            candidates.values(),
            key=lambda candidate: (-candidate["match_score"], candidate["uri"]),
        )
        for candidate in ranked:
            candidate["match_score"] = round(candidate["match_score"], 4)
        return ranked[:limit]

    def _get_match_data(self, entity_uri: str) -> List[Dict[str, Any]]:
        query = f"""
            SELECT DISTINCT ?name ?type
            WHERE {{
                <{entity_uri}> sa:name ?name ;
                               sa:entityType ?type .
            }}
            ORDER BY STR(?type) STR(?name)
        """
        return self._bindings(self.client.query(query))

    def _get_candidate_page(
        self,
        entity_uri: str,
        entity_types: List[str],
        cursor: Optional[Tuple[str, str, str]],
        limit: int,
    ) -> List[Dict[str, Any]]:
        type_values = " ".join(
            f'"{self.client._escape(entity_type)}"'
            for entity_type in entity_types
        )
        cursor_filter = ""
        if cursor is not None:
            candidate_uri, name, entity_type = (
                self.client._escape(value) for value in cursor
            )
            cursor_filter = f"""
                FILTER(
                    STR(?candidate) > "{candidate_uri}" ||
                    (
                        STR(?candidate) = "{candidate_uri}" &&
                        STR(?name) > "{name}"
                    ) ||
                    (
                        STR(?candidate) = "{candidate_uri}" &&
                        STR(?name) = "{name}" &&
                        STR(?type) > "{entity_type}"
                    )
                )
            """
        query = f"""
            SELECT DISTINCT ?candidate ?name ?type
            WHERE {{
                ?candidate sa:name ?name ;
                           sa:entityType ?type .
                FILTER(?candidate != <{entity_uri}>)
                VALUES ?type {{ {type_values} }}
                {cursor_filter}
            }}
            ORDER BY STR(?candidate) STR(?name) STR(?type)
            LIMIT {limit}
        """
        return self._bindings(self.client.query(query))

    @staticmethod
    def _bindings(result: Dict[str, Any]) -> List[Dict[str, Any]]:
        return result.get("results", {}).get("bindings", [])
