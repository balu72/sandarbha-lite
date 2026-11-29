"""
Sandarbha Provenance Service
============================

Handles Dimension 4 (Provenance Context).
Tracks information sources, reliability, and extraction methods.
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class ProvenanceService:
    """
    Service for managing provenance and source reliability.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def add_source(self, name: str, source_type: str, url: Optional[str] = None, reliability: float = 0.8) -> str:
        """
        Create a new information source entity.
        """
        reliability = float(reliability)
        if not 0.0 <= reliability <= 1.0:
            raise ValueError("Source reliability must be between 0 and 1.")

        source_id = f"src_{uuid.uuid4()}"
        source_uri = f"{self.config.entity_prefix}{source_id}"
        
        insert = f"""
            INSERT DATA {{
                <{source_uri}> rdf:type sa:Source ;
                             sa:sourceName "{self.client._escape(name)}" ;
                             sa:sourceType "{self.client._escape(source_type)}" ;
                             sa:sourceReliability "{reliability}"^^xsd:float .
        """
        if url:
            insert += f'<{source_uri}> sa:sourceUrl "{self.client._escape(url)}"^^xsd:anyURI .\n'
        insert += "}"
        
        if self.client.update(insert):
            return source_uri
        return ""

    def link_to_source(self, target_uri: str, source_uri: str) -> bool:
        """
        Link an entity or relationship to a provenance source.
        """
        # If it's a relationship (reified), we link via sa:hasSource
        # If it's an entity, we can also link it directly for coarse-grained provenance.
        insert = f"""
            INSERT DATA {{
                <{target_uri}> sa:hasSource <{source_uri}> .
            }}
        """
        return self.client.update(insert)

    def set_extraction_metadata(self, relationship_uri: str, method: str, agent_uri: Optional[str] = None) -> bool:
        """
        Set metadata about how a fact was extracted.
        """
        now = datetime.now(timezone.utc).isoformat()
        update = f"""
            INSERT DATA {{
                <{relationship_uri}> sa:extractionMethod "{self.client._escape(method)}" ;
                                     sa:extractedAt "{now}"^^xsd:dateTime .
        """
        if agent_uri:
            update += f'<{relationship_uri}> sa:extractedBy <{agent_uri}> .\n'
        update += "}"
        return self.client.update(update)

    def get_provenance_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Gathers source information for entities to help the LLM weigh trust.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?srcName ?srcType ?reliability ?url
            WHERE {{
                VALUES ?e {{ {uri_list} }}
                ?e sa:hasSource ?src .
                ?src sa:sourceName ?srcName ;
                     sa:sourceType ?srcType ;
                     sa:sourceReliability ?reliability .
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?src sa:sourceUrl ?url }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["PROVENANCE & SOURCE RELIABILITY:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            src = b['srcName']['value']
            stype = b['srcType']['value']
            rel = float(b['reliability']['value'])
            
            line = f"- {name} source: {src} ({stype}) | Reliability: {rel*100}%"
            if 'url' in b:
                line += f" | URL: {b['url']['value']}"
            lines.append(line)
            
        return "\n".join(lines)
