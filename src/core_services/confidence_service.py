"""
Sandarbha Confidence Service
============================

Handles Dimension 5 (Confidence Context).
Aggregates confidence signals from all other dimensions into a composite trust score.
"""

import logging
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class ConfidenceService:
    """
    Service for aggregating and calculating trust scores.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def calculate_composite_confidence(self, entity_uri: str, base_score: float = 0.5) -> float:
        """
        Calculates a confidence score by checking signals across dimensions.
        """
        query = f"""
            SELECT ?confidence ?reliability ?status ?role ?feedback ?drift
            WHERE {{
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:confidence ?confidence }}
                OPTIONAL {{ <{entity_uri}> sa:hasSource/sa:sourceReliability ?reliability }}
                OPTIONAL {{ <{entity_uri}> sa:validationStatus ?status }}
                OPTIONAL {{ <{entity_uri}> sa:reasoningRole ?role }}
                OPTIONAL {{ <{entity_uri}> sa:feedbackScore ?feedback }}
                OPTIONAL {{ <{entity_uri}> sa:driftScore ?drift }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings:
            return base_score
            
        b = bindings[0]
        score = float(b.get('confidence', {}).get('value', base_score))
        
        # Provenance Adjustment (D4)
        if 'reliability' in b:
            rel = float(b['reliability']['value'])
            score = (score * 0.7) + (rel * 0.3)
            
        # Validation Adjustment (D13)
        status = b.get('status', {}).get('value', 'unvalidated')
        if status == 'human_validated':
            score = min(1.0, score + 0.15)
        elif status == 'failed':
            score = max(0.0, score - 0.5)
            
        # Role Adjustment (D15)
        role = b.get('role', {}).get('value', 'fact')
        if role in ['assumption', 'hypothesis']:
            score *= 0.6
            
        # Interaction Adjustment (D16)
        feedback = float(b.get('feedback', {}).get('value', 0.0))
        if feedback < -0.5:
            score *= 0.8
            
        # Freshness/Drift Adjustment (D11)
        drift = float(b.get('drift', {}).get('value', 0.0))
        if drift > 0.5:
            score *= (1.0 - (drift * 0.5))
            
        return round(score, 2)

    def get_confidence_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Formats confidence scores for the reasoning engine.
        """
        if not entity_uris: return ""
        
        lines = ["CONFIDENCE & TRUST SCORES:"]
        for uri in entity_uris:
            score = self.calculate_composite_confidence(uri)
            level = "High" if score >= 0.8 else "Medium" if score >= 0.5 else "Low"
            
            # Get name for readability
            name_query = f"SELECT ?name WHERE {{ <{uri}> sa:name ?name }} LIMIT 1"
            res = self.client.query(name_query)
            bindings = res.get('results', {}).get('bindings', [])
            if bindings:
                name = bindings[0].get('name', {}).get('value', uri.split('/')[-1])
            else:
                name = uri.split('/')[-1]
            
            lines.append(f"- {name}: {score*100}% Trust ({level} Confidence)")
            
        return "\n".join(lines)

    def set_confidence(self, rel_uri: str, score: float, method: str = "manual") -> bool:
        """
        Directly set the confidence score for a relationship.
        """
        update = f"""
            DELETE {{ 
                <{rel_uri}> sa:confidence ?c ; 
                           sa:confidenceMethod ?m . 
            }}
            INSERT {{
                <{rel_uri}> sa:confidence "{score}"^^xsd:float ;
                            sa:confidenceMethod "{method}" .
            }}
            WHERE {{ 
                <{rel_uri}> rdf:type sa:Relationship .
                OPTIONAL {{ <{rel_uri}> sa:confidence ?c }}
                OPTIONAL {{ <{rel_uri}> sa:confidenceMethod ?m }}
            }}
        """
        return self.client.update(update)
