"""
Sandarbha Interaction Service
==============================

Handles Dimension 16 (Interaction Context).
Tracks usage memory, popularity, and user feedback to enable adaptive reasoning.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class InteractionService:
    """
    Service for tracking user interactions and feedback.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def log_access(self, entity_id: str) -> bool:
        """
        Record that an entity was accessed. Increments accessCount 
        and updates lastAccessedAt.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        now = datetime.now(timezone.utc).isoformat()
        
        update = f"""
            DELETE {{ 
                <{entity_uri}> sa:lastAccessedAt ?t ; sa:accessCount ?c .
            }}
            INSERT {{ 
                <{entity_uri}> sa:lastAccessedAt "{now}"^^xsd:dateTime ;
                             sa:accessCount ?newCount .
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:accessCount ?c }}
                OPTIONAL {{ <{entity_uri}> sa:lastAccessedAt ?t }}
                BIND(COALESCE(?c, 0) + 1 AS ?newCount)
            }}
        """
        return self.client.update(update)

    def add_feedback(self, entity_id: str, score: float, comment: Optional[str] = None) -> bool:
        """
        Add user feedback to an entity. Adjusts the aggregated feedbackScore.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        now = datetime.now(timezone.utc).isoformat()
        feedback_entry = {
            "score": score,
            "comment": comment,
            "timestamp": now
        }
        feedback_json = json.dumps(feedback_entry)
        
        update = f"""
            DELETE {{ 
                <{entity_uri}> sa:feedbackScore ?s ; sa:userFeedback ?f .
            }}
            INSERT {{ 
                <{entity_uri}> sa:feedbackScore ?newScore ;
                             sa:userFeedback "{self.client._escape(feedback_json)}" .
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:feedbackScore ?s }}
                OPTIONAL {{ <{entity_uri}> sa:userFeedback ?f }}
                BIND(COALESCE(?s, 0.0) * 0.9 + ({score} * 0.1) AS ?newScore)
            }}
        """
        return self.client.update(update)

    def get_interaction_stats(self, entity_id: str) -> Dict[str, Any]:
        """
        Retrieve usage statistics for an entity.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        query = f"""
            SELECT ?accessed ?count ?score
            WHERE {{
                <{entity_uri}> sa:accessCount ?count .
                OPTIONAL {{ <{entity_uri}> sa:lastAccessedAt ?accessed }}
                OPTIONAL {{ <{entity_uri}> sa:feedbackScore ?score }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings:
            return {"access_count": 0, "feedback_score": 0.0}
            
        return {
            "last_accessed": bindings[0].get('accessed', {}).get('value'),
            "access_count": int(bindings[0].get('count', {}).get('value', 0)),
            "feedback_score": float(bindings[0].get('score', {}).get('value', 0.0))
        }
