"""Lightweight context-graph SDK for Sandarbha."""

from typing import Optional

from .core_services.entity_service import EntityService
from .core_services.explainability_service import ExplainabilityService
from .core_services.access_service import AccessService
from .core_services.confidence_service import ConfidenceService
from .core_services.community_detection_service import CommunityDetectionService
from .core_services.conflict_detection_service import ConflictDetectionService
from .core_services.dependency_service import DependencyService
from .core_services.entity_resolution_service import EntityResolutionService
from .core_services.graph_service import GraphService
from .core_services.intent_service import IntentService
from .core_services.query_service import QueryService
from .core_services.provenance_service import ProvenanceService
from .core_services.reasoning_service import ReasoningEngine
from .core_services.retrieval_service import RetrievalService
from .core_services.relationship_service import RelationshipService
from .infrastructure.client import FusekiClient
from .infrastructure.config import SandarbhaConfig

__version__ = "0.1.0"


class Sandarbha:
    """Entry point for entity, relationship, graph, and SPARQL operations."""

    def __init__(
        self,
        fuseki_url: Optional[str] = None,
        dataset: Optional[str] = None,
        tenant_id: Optional[str] = None,
        config: Optional[SandarbhaConfig] = None,
    ):
        if config is None:
            defaults = SandarbhaConfig()
            config = SandarbhaConfig(
                fuseki_url=fuseki_url or defaults.fuseki_url,
                dataset=dataset or defaults.dataset,
                username=defaults.username,
                password=defaults.password,
                openai_api_key=defaults.openai_api_key,
                embedding_model=defaults.embedding_model,
                chat_model=defaults.chat_model,
            )

        self.config = config
        self.tenant_id = tenant_id
        self.client = FusekiClient(config=config, tenant_id=tenant_id)
        self.entities = EntityService(self.client)
        self.relationships = RelationshipService(self.client)
        self.entity_resolution = EntityResolutionService(self.client)
        self.communities = CommunityDetectionService(self.client)
        self.conflicts = ConflictDetectionService(self.client)
        self.retrieval = RetrievalService(self.client)
        self.graphs = GraphService(self.client)
        self.query = QueryService(self.client)
        self.reasoning = ReasoningEngine(self.client, self.retrieval)
        self.explainability = ExplainabilityService(self.client)
        self.access = AccessService(self.client)
        self.confidence = ConfidenceService(self.client)
        self.dependencies = DependencyService(self.client)
        self.intent = IntentService(self.client)
        self.provenance = ProvenanceService(self.client)

    @property
    def is_connected(self) -> bool:
        """Check whether the configured Fuseki endpoint is reachable."""
        return self.client.check_connection()

    def set_tenant(self, tenant_id: str) -> None:
        """Scope subsequent graph operations to a tenant."""
        self.tenant_id = tenant_id
        self.client.tenant_id = tenant_id


__all__ = ["Sandarbha", "SandarbhaConfig"]
