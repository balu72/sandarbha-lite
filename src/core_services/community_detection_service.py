"""Multi-stage Leiden community detection over entity relationships."""

import math
from typing import Any, Dict, List, Optional, Tuple

import igraph
import leidenalg

from ..infrastructure.client import FusekiClient


class CommunityDetectionService:
    """Find hierarchical groups of connected entities without merging them."""

    MAX_ENTITIES = 100_000
    MAX_RELATIONSHIPS = 100_000
    MAX_DEPTH = 5

    def __init__(self, client: FusekiClient):
        self.client = client
        self.config = client.config

    def detect_communities(
        self,
        resolution: float = 1.0,
        refinement_factor: float = 1.5,
        max_depth: int = 2,
        min_community_size: int = 5,
        seed: int = 0,
        max_entities: int = 10_000,
        max_relationships: int = 50_000,
    ) -> Dict[str, Any]:
        """Return a hierarchy of Leiden communities for the current graph."""
        self._validate_parameters(
            resolution,
            refinement_factor,
            max_depth,
            min_community_size,
            seed,
            max_entities,
            max_relationships,
        )

        entities = self._get_entities(max_entities)
        relationship_bindings = self._get_relationships(max_relationships)
        graph, relationship_count = self._build_graph(
            entities, relationship_bindings, max_entities
        )

        isolated_entities = sorted(
            graph.vs[index]["uri"]
            for index, degree in enumerate(graph.degree())
            if degree == 0
        )
        active_vertices = [
            index for index, degree in enumerate(graph.degree()) if degree > 0
        ]
        active_graph = graph.induced_subgraph(active_vertices)

        communities: List[Dict[str, Any]] = []
        stages: List[Dict[str, Any]] = []
        if active_graph.vcount():
            self._refine(
                active_graph,
                parent_id=None,
                level=0,
                resolution=resolution,
                refinement_factor=refinement_factor,
                max_depth=max_depth,
                min_community_size=min_community_size,
                seed=seed,
                communities=communities,
                stages=stages,
            )

        return {
            "algorithm": "leiden",
            "objective": "CPM",
            "parameters": {
                "resolution": resolution,
                "refinement_factor": refinement_factor,
                "max_depth": max_depth,
                "min_community_size": min_community_size,
                "seed": seed,
                "max_entities": max_entities,
                "max_relationships": max_relationships,
            },
            "graph": {
                "entity_count": graph.vcount(),
                "relationship_count": relationship_count,
                "edge_count": graph.ecount(),
            },
            "stages": stages,
            "communities": communities,
            "isolated_entities": isolated_entities,
        }

    def _get_entities(self, limit: int) -> List[str]:
        query = f"""
            SELECT DISTINCT ?entity
            WHERE {{
                ?entity sa:name ?name .
                FILTER(STRSTARTS(STR(?entity), "{self.client._escape(self.config.entity_prefix)}"))
            }}
            LIMIT {limit + 1}
        """
        bindings = self._bindings(self.client.query(query))
        if len(bindings) > limit:
            raise ValueError(
                f"entity count exceeds max_entities ({limit}); increase the limit"
            )
        return [binding["entity"]["value"] for binding in bindings]

    def _get_relationships(self, limit: int) -> List[Dict[str, Any]]:
        entity_prefix = self.client._escape(self.config.entity_prefix)
        query = f"""
            SELECT ?rel ?subject ?object (MAX(?confidence) AS ?confidence)
            WHERE {{
                ?rel rdf:type sa:Relationship ;
                     sa:subject ?subject ;
                     sa:object ?object .
                FILTER(isIRI(?subject) && isIRI(?object))
                FILTER(
                    STRSTARTS(STR(?subject), "{entity_prefix}") &&
                    STRSTARTS(STR(?object), "{entity_prefix}")
                )
                OPTIONAL {{ ?rel sa:confidence ?confidence }}
            }}
            GROUP BY ?rel ?subject ?object
            LIMIT {limit + 1}
        """
        bindings = self._bindings(self.client.query(query))
        if len(bindings) > limit:
            raise ValueError(
                "relationship count exceeds max_relationships "
                f"({limit}); increase the limit"
            )
        return bindings

    @staticmethod
    def _bindings(result: Dict[str, Any]) -> List[Dict[str, Any]]:
        return result.get("results", {}).get("bindings", [])

    def _build_graph(
        self,
        entities: List[str],
        relationship_bindings: List[Dict[str, Any]],
        max_entities: int,
    ) -> Tuple[igraph.Graph, int]:
        entity_uris = set(entities)
        pair_weights: Dict[Tuple[str, str], float] = {}

        for binding in relationship_bindings:
            subject = binding["subject"]["value"]
            obj = binding["object"]["value"]
            entity_uris.update((subject, obj))
            confidence_binding = binding.get("confidence")
            confidence = (
                float(confidence_binding["value"])
                if confidence_binding is not None
                else 1.0
            )
            if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
                raise ValueError("relationship confidence must be between 0 and 1")
            if subject == obj or confidence == 0.0:
                continue

            pair = tuple(sorted((subject, obj)))
            pair_weights[pair] = pair_weights.get(pair, 0.0) + confidence

        if len(entity_uris) > max_entities:
            raise ValueError(
                f"entity count exceeds max_entities ({max_entities}); increase the limit"
            )

        vertices = sorted(entity_uris)
        vertex_indexes = {uri: index for index, uri in enumerate(vertices)}
        edges = [
            (vertex_indexes[subject], vertex_indexes[obj])
            for subject, obj in sorted(pair_weights)
        ]
        graph = igraph.Graph(n=len(vertices), edges=edges, directed=False)
        graph.vs["uri"] = vertices
        graph.es["weight"] = [
            pair_weights[pair] for pair in sorted(pair_weights)
        ]
        return graph, len(relationship_bindings)

    def _refine(
        self,
        graph: igraph.Graph,
        parent_id: Optional[str],
        level: int,
        resolution: float,
        refinement_factor: float,
        max_depth: int,
        min_community_size: int,
        seed: int,
        communities: List[Dict[str, Any]],
        stages: List[Dict[str, Any]],
    ) -> None:
        partition = leidenalg.find_partition(
            graph,
            leidenalg.CPMVertexPartition,
            weights="weight",
            resolution_parameter=resolution,
            n_iterations=-1,
            seed=seed,
        )
        groups: Dict[int, List[int]] = {}
        for vertex_index, membership in enumerate(partition.membership):
            groups.setdefault(membership, []).append(vertex_index)

        ordered_groups = sorted(
            groups.values(),
            key=lambda group: min(graph.vs[index]["uri"] for index in group),
        )
        stages.append({
            "level": level,
            "parent_id": parent_id,
            "resolution": resolution,
            "seed": seed,
            "input_entity_count": graph.vcount(),
            "community_count": len(ordered_groups),
            "quality": float(partition.quality()),
        })

        if (
            parent_id is not None
            and len(ordered_groups) == 1
            and len(ordered_groups[0]) == graph.vcount()
        ):
            return

        for group_index, group in enumerate(ordered_groups):
            community_id = (
                f"{parent_id}.{group_index}"
                if parent_id is not None
                else str(group_index)
            )
            entity_uris = sorted(graph.vs[index]["uri"] for index in group)
            communities.append({
                "id": community_id,
                "parent_id": parent_id,
                "level": level,
                "entity_uris": entity_uris,
                "size": len(entity_uris),
            })

            should_refine = (
                level < max_depth
                and len(group) >= min_community_size
            )
            if not should_refine:
                continue

            child_graph = graph.induced_subgraph(group)
            child_seed = (seed + level + group_index + 1) % (2**31 - 1)
            self._refine(
                child_graph,
                parent_id=community_id,
                level=level + 1,
                resolution=resolution * refinement_factor,
                refinement_factor=refinement_factor,
                max_depth=max_depth,
                min_community_size=min_community_size,
                seed=child_seed,
                communities=communities,
                stages=stages,
            )

    @classmethod
    def _validate_parameters(
        cls,
        resolution: float,
        refinement_factor: float,
        max_depth: int,
        min_community_size: int,
        seed: int,
        max_entities: int,
        max_relationships: int,
    ) -> None:
        if (
            isinstance(resolution, bool)
            or not isinstance(resolution, (int, float))
            or not math.isfinite(resolution)
            or not 0.0 < resolution <= 10.0
        ):
            raise ValueError("resolution must be greater than 0 and at most 10")
        if (
            isinstance(refinement_factor, bool)
            or not isinstance(refinement_factor, (int, float))
            or not math.isfinite(refinement_factor)
            or not 1.0 < refinement_factor <= 10.0
        ):
            raise ValueError("refinement_factor must be greater than 1 and at most 10")
        if (
            isinstance(max_depth, bool)
            or not isinstance(max_depth, int)
            or not 0 <= max_depth <= cls.MAX_DEPTH
        ):
            raise ValueError(f"max_depth must be between 0 and {cls.MAX_DEPTH}")
        if (
            isinstance(min_community_size, bool)
            or not isinstance(min_community_size, int)
            or not 2 <= min_community_size <= cls.MAX_ENTITIES
        ):
            raise ValueError(
                f"min_community_size must be between 2 and {cls.MAX_ENTITIES}"
            )
        if (
            isinstance(seed, bool)
            or not isinstance(seed, int)
            or not 0 <= seed < 2**31
        ):
            raise ValueError("seed must be an integer between 0 and 2147483647")
        if (
            isinstance(max_entities, bool)
            or not isinstance(max_entities, int)
            or not 1 <= max_entities <= cls.MAX_ENTITIES
        ):
            raise ValueError(
                f"max_entities must be between 1 and {cls.MAX_ENTITIES}"
            )
        if (
            isinstance(max_relationships, bool)
            or not isinstance(max_relationships, int)
            or not 1 <= max_relationships <= cls.MAX_RELATIONSHIPS
        ):
            raise ValueError(
                "max_relationships must be between 1 and "
                f"{cls.MAX_RELATIONSHIPS}"
            )
