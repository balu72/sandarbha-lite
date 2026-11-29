"""
Sandarbha Reasoning Role Service
================================

Handles Dimension 15 (Reasoning Role).
Defines how an entity participates in inference (fact, assumption, rule, etc.).
"""

import logging
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class ReasoningRoleService:
    """
    Service for managing inference roles and certainty types.
    """
    
    # Weights for different roles in confidence calculations
    ROLE_WEIGHTS = {
        "fact": 1.0,
        "policy": 1.0,
        "rule": 0.9,
        "observation": 0.8,
        "probable": 0.7,
        "assumption": 0.5,
        "hypothesis": 0.3,
        "contested": 0.1
    }

    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def set_reasoning_role(self, entity_id: str, role: str, certainty: str = "certain", is_overridable: bool = False) -> bool:
        """
        Assign a reasoning role to an entity.
        Roles: fact, constraint, assumption, hypothesis, policy, rule, goal, observation.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        
        insert = f"""
            DELETE {{ 
                <{entity_uri}> sa:reasoningRole ?r ; 
                             sa:certaintyType ?c ; 
                             sa:canBeOverridden ?o ;
                             sa:inferenceWeight ?w .
            }}
            INSERT {{ 
                <{entity_uri}> sa:reasoningRole "{role}" ;
                             sa:certaintyType "{certainty}" ;
                             sa:canBeOverridden "{str(is_overridable).lower()}"^^xsd:boolean ;
                             sa:inferenceWeight "{self.ROLE_WEIGHTS.get(role, 0.5)}"^^xsd:float .
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:reasoningRole ?r }}
                OPTIONAL {{ <{entity_uri}> sa:certaintyType ?c }}
                OPTIONAL {{ <{entity_uri}> sa:canBeOverridden ?o }}
                OPTIONAL {{ <{entity_uri}> sa:inferenceWeight ?w }}
            }}
        """
        return self.client.update(insert)

    def get_role_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Gathers reasoning roles for a set of entities to inform the LLM about 
        what is ground truth vs speculation.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?role ?certainty ?overridable
            WHERE {{
                ?e sa:reasoningRole ?role .
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:certaintyType ?certainty }}
                OPTIONAL {{ ?e sa:canBeOverridden ?overridable }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["REASONING ROLES & CERTAINTY:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            role = b['role']['value'].upper()
            cert = b.get('certainty', {}).get('value', 'unknown')
            over = b.get('overridable', {}).get('value', 'false')
            
            line = f"- {name} is treated as a {role} (Certainty: {cert})"
            if over == 'true':
                line += " | [MAY BE OVERRIDDEN IF CONTRADICTED]"
            lines.append(line)
            
        return "\n".join(lines)
