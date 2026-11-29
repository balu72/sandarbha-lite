"""
Sandarbha Narrative Service
===========================

Handles Dimension 3 (Semantic - Unstructured Narrative).
Manages raw text context linked to entities and relationships.
"""

import logging
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class NarrativeService:
    """
    Service for managing unstructured text context.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def attach_narrative(self, relationship_uri: str, narrative_text: str) -> bool:
        """
        Attach narrative text to a reified relationship.
        """
        update = f"""
            DELETE {{ <{relationship_uri}> sa:narrative ?n }}
            INSERT {{ <{relationship_uri}> sa:narrative "{self.client._escape(narrative_text)}" }}
            WHERE {{ 
                <{relationship_uri}> rdf:type sa:Relationship .
                OPTIONAL {{ <{relationship_uri}> sa:narrative ?n }}
            }}
        """
        return self.client.update(update)

    def set_unstructured_content(self, entity_id: str, content: str) -> bool:
        """
        Set a large text block for an entity.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        update = f"""
            DELETE {{ <{entity_uri}> sa:unstructuredContent ?c }}
            INSERT {{ <{entity_uri}> sa:unstructuredContent "{self.client._escape(content)}" }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:unstructuredContent ?c }}
            }}
        """
        return self.client.update(update)

    def get_narrative_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Gathers all narratives from the neighborhood of given entities.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?content ?narrative
            WHERE {{
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:unstructuredContent ?content }}
                OPTIONAL {{ 
                    ?rel sa:subject ?e ;
                         sa:narrative ?narrative .
                }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["NARRATIVE BACKGROUND:"]
        seen_narratives = set()
        
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            content = b.get('content', {}).get('value')
            narrative = b.get('narrative', {}).get('value')
            
            if content and content not in seen_narratives:
                lines.append(f"- Overview for {name}: {content}")
                seen_narratives.add(content)
            
            if narrative and narrative not in seen_narratives:
                lines.append(f"- Context for {name}: {narrative}")
                seen_narratives.add(narrative)
                
        return "\n".join(lines)
