"""
Sandarbha Temporal Service
==========================

Handles Dimension 1 (Temporal Context).
Manages validity periods, sequences, and intervals for relationships.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class TemporalService:
    """
    Service for managing temporal validity and intervals.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def set_validity(self, relationship_uri: str, valid_from: Optional[str] = None, valid_to: Optional[str] = None) -> bool:
        """
        Set the validity period for a reified relationship.
        """
        update = f"""
            DELETE {{ 
                <{relationship_uri}> sa:validFrom ?f ; sa:validTo ?t .
            }}
            INSERT {{ 
        """
        if valid_from:
            update += f'<{relationship_uri}> sa:validFrom "{valid_from}"^^xsd:dateTime .\n'
        if valid_to:
            update += f'<{relationship_uri}> sa:validTo "{valid_to}"^^xsd:dateTime .\n'
            
        update += f"""
            }}
            WHERE {{ 
                <{relationship_uri}> rdf:type sa:Relationship .
                OPTIONAL {{ <{relationship_uri}> sa:validFrom ?f }}
                OPTIONAL {{ <{relationship_uri}> sa:validTo ?t }}
            }}
        """
        return self.client.update(update)

    def is_currently_valid(self, valid_from: Optional[str], valid_to: Optional[str]) -> bool:
        """
        Check if a fact is valid at the current moment.
        """
        now = datetime.now(timezone.utc)
        
        if valid_from:
            try:
                from_dt = datetime.fromisoformat(valid_from.replace('Z', '+00:00'))
                if now < from_dt: return False
            except: pass
            
        if valid_to:
            try:
                to_dt = datetime.fromisoformat(valid_to.replace('Z', '+00:00'))
                if now > to_dt: return False
            except: pass
            
        return True

    def get_temporal_context_for_llm(self, relationship_uris: List[str]) -> str:
        """
        Gathers temporal validity info for a set of relationships.
        """
        if not relationship_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in relationship_uris])
        query = f"""
            SELECT ?rel ?p ?from ?to
            WHERE {{
                VALUES ?rel {{ {uri_list} }}
                ?rel sa:predicate ?p .
                OPTIONAL {{ ?rel sa:validFrom ?from }}
                OPTIONAL {{ ?rel sa:validTo ?to }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["TEMPORAL VALIDITY & INTERVALS:"]
        for b in bindings:
            pred = b['p']['value'].split('#')[-1]
            start = b.get('from', {}).get('value', 'the beginning of time')
            end = b.get('to', {}).get('value', 'eternity')
            
            line = f"- Relationship [{pred}] is valid from {start} to {end}."
            lines.append(line)
            
        return "\n".join(lines)
