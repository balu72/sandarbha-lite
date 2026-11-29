"""
Sandarbha Priority Service
==========================

Handles Dimension 7 (Priority Context).
Manages priority levels, scores, and urgency.
"""

import logging
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class PriorityService:
    """
    Service for managing importance and urgency levels.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def set_priority(
        self, 
        entity_id: str, 
        level: str = "medium", 
        score: float = 0.5,
        urgency: str = "none"
    ) -> bool:
        """
        Assign priority and urgency to an entity.
        Levels: low, medium, high, critical.
        Urgency: none, low, medium, high, immediate.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        
        insert = f"""
            DELETE {{ 
                <{entity_uri}> sa:priorityLevel ?l ; 
                             sa:priorityScore ?s ; 
                             sa:urgency ?u .
            }}
            INSERT {{ 
                <{entity_uri}> sa:priorityLevel "{level}" ;
                             sa:priorityScore "{score}"^^xsd:float ;
                             sa:urgency "{urgency}" .
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:priorityLevel ?l }}
                OPTIONAL {{ <{entity_uri}> sa:priorityScore ?s }}
                OPTIONAL {{ <{entity_uri}> sa:urgency ?u }}
            }}
        """
        return self.client.update(insert)

    def get_priority_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Retrieves priority metadata for a set of entities.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?level ?urgency
            WHERE {{
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:priorityLevel ?level }}
                OPTIONAL {{ ?e sa:urgency ?urgency }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["PRIORITY & URGENCY CONTEXT:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            level = b.get('level', {}).get('value', 'medium').upper()
            urgency = b.get('urgency', {}).get('value', 'none').upper()
            
            line = f"- {name}: Priority {level} (Urgency: {urgency})"
            lines.append(line)
            
        return "\n".join(lines)
