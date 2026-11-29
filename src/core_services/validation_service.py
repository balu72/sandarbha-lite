"""
Sandarbha Validation Service
============================

Handles Dimension 13 (Validation Context).
Tracks how facts were verified and by whom.
"""

import logging
from typing import Any, Dict, List, Optional
from datetime import datetime, timezone
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class ValidationService:
    """
    Service for managing data validation and verification status.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def validate_entity(
        self, 
        entity_id: str, 
        status: str = "human_validated", 
        validator: str = "system",
        method: str = "manual_review",
        evidence: Optional[str] = None
    ) -> bool:
        """
        Record validation metadata for an entity.
        Status: unvalidated, pending_review, human_validated, automated_validated, cross_validated, failed.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        now = datetime.now(timezone.utc).isoformat()
        
        update = f"""
            DELETE {{ 
                <{entity_uri}> sa:validationStatus ?s ;
                             sa:validatedBy ?v ;
                             sa:validatedAt ?t ;
                             sa:validationMethod ?m ;
                             sa:validationEvidence ?e .
            }}
            INSERT {{ 
                <{entity_uri}> sa:validationStatus "{status}" ;
                             sa:validatedBy "{validator}" ;
                             sa:validatedAt "{now}"^^xsd:dateTime ;
                             sa:validationMethod "{method}" .
        """
        
        if evidence:
            update += f'<{entity_uri}> sa:validationEvidence "{self.client._escape(evidence)}" .\n'
            
        update += f"""
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:validationStatus ?s }}
                OPTIONAL {{ <{entity_uri}> sa:validatedBy ?v }}
                OPTIONAL {{ <{entity_uri}> sa:validatedAt ?t }}
                OPTIONAL {{ <{entity_uri}> sa:validationMethod ?m }}
                OPTIONAL {{ <{entity_uri}> sa:validationEvidence ?e }}
            }}
        """
        return self.client.update(update)

    def get_validation_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Retrieves validation status for a set of entities.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?status ?validator ?method
            WHERE {{
                ?e sa:validationStatus ?status .
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:validatedBy ?validator }}
                OPTIONAL {{ ?e sa:validationMethod ?method }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["VALIDATION & VERIFICATION STATUS:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            status = b['status']['value'].replace('_', ' ').capitalize()
            validator = b.get('validator', {}).get('value', 'unknown')
            
            line = f"- {name}: {status} (Verified by: {validator})"
            lines.append(line)
            
        return "\n".join(lines)
