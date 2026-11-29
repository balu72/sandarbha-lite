"""
Sandarbha Lifecycle Service
===========================

Handles Dimension 12 (Lifecycle Context).
Tracks maturity levels and state transitions of entities.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class LifecycleService:
    """
    Service for managing entity lifecycle states and maturity.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def set_lifecycle(
        self, 
        entity_id: str, 
        status: str = "active", 
        maturity: str = "production",
        retire_reason: Optional[str] = None
    ) -> bool:
        """
        Update the lifecycle status and maturity of an entity.
        Status: draft, active, validated, deprecated, archived, deleted.
        Maturity: experimental, beta, production, stable, legacy.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        now = datetime.now(timezone.utc).isoformat()
        
        update = f"""
            DELETE {{ 
                <{entity_uri}> sa:lifecycleStatus ?s ;
                             sa:maturity ?m ;
                             sa:retireReason ?r ;
                             sa:deprecatedAt ?d ;
                             sa:archivedAt ?a .
            }}
            INSERT {{ 
                <{entity_uri}> sa:lifecycleStatus "{status}" ;
                             sa:maturity "{maturity}" .
        """
        
        if status == "deprecated":
            update += f'<{entity_uri}> sa:deprecatedAt "{now}"^^xsd:dateTime .\n'
        if status == "archived":
            update += f'<{entity_uri}> sa:archivedAt "{now}"^^xsd:dateTime .\n'
        if retire_reason:
            update += f'<{entity_uri}> sa:retireReason "{self.client._escape(retire_reason)}" .\n'
            
        update += f"""
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:lifecycleStatus ?s }}
                OPTIONAL {{ <{entity_uri}> sa:maturity ?m }}
                OPTIONAL {{ <{entity_uri}> sa:retireReason ?r }}
                OPTIONAL {{ <{entity_uri}> sa:deprecatedAt ?d }}
                OPTIONAL {{ <{entity_uri}> sa:archivedAt ?a }}
            }}
        """
        return self.client.update(update)

    def get_lifecycle_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Retrieves lifecycle metadata for a set of entities.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?status ?maturity ?reason
            WHERE {{
                ?e sa:lifecycleStatus ?status .
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:maturity ?maturity }}
                OPTIONAL {{ ?e sa:retireReason ?reason }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["LIFECYCLE & MATURITY STATUS:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            status = b['status']['value'].upper()
            maturity = b.get('maturity', {}).get('value', 'unknown')
            
            line = f"- {name}: {status} (Maturity: {maturity})"
            if status in ["DEPRECATED", "ARCHIVED"]:
                reason = b.get('reason', {}).get('value', 'No reason provided')
                line += f" | WARNING: This entity is {status}. Reason: {reason}"
            lines.append(line)
            
        return "\n".join(lines)
