"""
Sandarbha Categorical Service
=============================

Handles Dimension 9 (Categorical Context).
Manages domains, tags, and taxonomical metadata for entities.
"""

import logging
import json
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class CategoricalService:
    """
    Service for managing entity categories, domains, and tags.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def set_categorical_data(
        self, 
        entity_id: str, 
        domain: Optional[str] = None,
        tags: Optional[List[str]] = None,
        keywords: Optional[List[str]] = None
    ) -> bool:
        """
        Assign categorical metadata to an entity.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        
        insert = f"""
            DELETE {{ 
                <{entity_uri}> sa:domain ?d ; 
                             sa:tags ?t ; 
                             sa:keywords ?k .
            }}
            INSERT {{ 
        """
        
        if domain:
            insert += f'<{entity_uri}> sa:domain "{domain}" .\n'
        if tags:
            tags_json = json.dumps(tags)
            insert += f'<{entity_uri}> sa:tags "{self.client._escape(tags_json)}" .\n'
        if keywords:
            kw_str = ", ".join(keywords)
            insert += f'<{entity_uri}> sa:keywords "{self.client._escape(kw_str)}" .\n'
            
        insert += f"""
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:domain ?d }}
                OPTIONAL {{ <{entity_uri}> sa:tags ?t }}
                OPTIONAL {{ <{entity_uri}> sa:keywords ?k }}
            }}
        """
        return self.client.update(insert)

    def get_categorical_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Retrieves categorical metadata for a set of entities.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?domain ?tags ?keywords
            WHERE {{
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:domain ?domain }}
                OPTIONAL {{ ?e sa:tags ?tags }}
                OPTIONAL {{ ?e sa:keywords ?keywords }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["CATEGORICAL & DOMAIN CONTEXT:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            domain = b.get('domain', {}).get('value')
            tags = b.get('tags', {}).get('value')
            
            line = f"- {name}"
            if domain:
                line += f" is in Domain: {domain}"
            if tags:
                try:
                    t_list = json.loads(tags)
                    line += f" | Tags: [{', '.join(t_list)}]"
                except:
                    line += f" | Tags: {tags}"
            lines.append(line)
            
        return "\n".join(lines)
