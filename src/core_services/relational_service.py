"""
Sandarbha Relational Service
============================

Handles Dimension 6 (Relational Context).
Manages ownership, attribution, and organizational boundaries.
"""

import logging
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class RelationalService:
    """
    Service for managing ownership, creators, and tenant isolation.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def set_ownership(self, entity_id: str, owner: str, creator: Optional[str] = None, org: Optional[str] = None) -> bool:
        """
        Assign ownership and organizational metadata to an entity.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        
        insert = f"""
            DELETE {{ 
                <{entity_uri}> sa:owner ?o ; 
                             sa:createdBy ?c ; 
                             sa:organization ?org .
            }}
            INSERT {{ 
                <{entity_uri}> sa:owner "{owner}" .
        """
        if creator:
            insert += f'<{entity_uri}> sa:createdBy "{creator}" .\n'
        if org:
            insert += f'<{entity_uri}> sa:organization "{org}" .\n'
            
        insert += f"""
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:owner ?o }}
                OPTIONAL {{ <{entity_uri}> sa:createdBy ?c }}
                OPTIONAL {{ <{entity_uri}> sa:organization ?org }}
            }}
        """
        return self.client.update(insert)

    def filter_by_owner(self, contexts: List[Dict[str, Any]], current_user: str) -> List[Dict[str, Any]]:
        """
        Filters a list of neighborhoods to only include entities owned by the user
        or marked as public.
        """
        filtered = []
        for ctx in contexts:
            owner = ctx.get('metadata', {}).get('sa:owner')
            if not owner or owner == current_user or owner == "public":
                filtered.append(ctx)
        return filtered

    def get_relational_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Retrieves relational metadata for a set of entities.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?owner ?org
            WHERE {{
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:owner ?owner }}
                OPTIONAL {{ ?e sa:organization ?org }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["RELATIONAL & OWNERSHIP CONTEXT:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            owner = b.get('owner', {}).get('value', 'unknown')
            org = b.get('org', {}).get('value', 'N/A')
            
            line = f"- {name}: Owned by {owner} (Org: {org})"
            lines.append(line)
            
        return "\n".join(lines)
