"""
Sandarbha Locale Service
========================

Handles Dimension 18 (Locale Context).
Manages linguistic, cultural, and regional metadata to enable localized reasoning.
"""

import logging
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class LocaleService:
    """
    Service for managing locale and cultural metadata.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def set_locale_data(
        self, 
        entity_id: str, 
        locale: str = "en-US", 
        language: str = "en", 
        region: Optional[str] = None,
        currency: Optional[str] = None,
        legal_system: Optional[str] = None,
        cultural_notes: Optional[str] = None
    ) -> bool:
        """
        Assign locale and cultural metadata to an entity.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        
        insert = f"""
            DELETE {{ 
                <{entity_uri}> sa:locale ?l ; 
                             sa:language ?lang ; 
                             sa:region ?r ;
                             sa:currency ?c ;
                             sa:legalSystem ?legal ;
                             sa:culturalNotes ?notes .
            }}
            INSERT {{ 
                <{entity_uri}> sa:locale "{locale}" ;
                             sa:language "{language}" .
        """
        
        if region:
            insert += f'<{entity_uri}> sa:region "{region}" .\n'
        if currency:
            insert += f'<{entity_uri}> sa:currency "{currency}" .\n'
        if legal_system:
            insert += f'<{entity_uri}> sa:legalSystem "{legal_system}" .\n'
        if cultural_notes:
            insert += f'<{entity_uri}> sa:culturalNotes "{self.client._escape(cultural_notes)}" .\n'
            
        insert += f"""
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:locale ?l }}
                OPTIONAL {{ <{entity_uri}> sa:language ?lang }}
                OPTIONAL {{ <{entity_uri}> sa:region ?r }}
                OPTIONAL {{ <{entity_uri}> sa:currency ?c }}
                OPTIONAL {{ <{entity_uri}> sa:legalSystem ?legal }}
                OPTIONAL {{ <{entity_uri}> sa:culturalNotes ?notes }}
            }}
        """
        return self.client.update(insert)

    def get_locale_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Retrieves locale-specific context for a set of entities.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?locale ?lang ?region ?legal ?notes
            WHERE {{
                ?e sa:locale ?locale .
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:language ?lang }}
                OPTIONAL {{ ?e sa:region ?region }}
                OPTIONAL {{ ?e sa:legalSystem ?legal }}
                OPTIONAL {{ ?e sa:culturalNotes ?notes }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["LOCALE & CULTURAL CONTEXT:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            locale = b['locale']['value']
            legal = b.get('legal', {}).get('value')
            notes = b.get('notes', {}).get('value')
            
            line = f"- {name} (Locale: {locale})"
            if legal: line += f" | Legal System: {legal}"
            if notes: line += f" | Cultural considerations: {notes}"
            lines.append(line)
            
        return "\n".join(lines)
