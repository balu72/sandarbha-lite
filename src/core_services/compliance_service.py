"""
Sandarbha Compliance Service
============================

Handles computable governance, data classification, and automated retention.
Implements Dimension 17 (Compliance) of the Sandarbha context model.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class ComplianceService:
    """
    Service for ensuring data governance and privacy.
    """
    
    # Classification hierarchy: Higher number = higher sensitivity
    CLASSIFICATION_LEVELS = {
        "public": 0,
        "internal": 1,
        "confidential": 2,
        "secret": 3,
        "top_secret": 4
    }

    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def is_accessible(self, entity_classification: str, user_clearance: str) -> bool:
        """
        Check if a user with a certain clearance can see data of a specific classification.
        """
        data_level = self.CLASSIFICATION_LEVELS.get(entity_classification.lower(), 0)
        user_level = self.CLASSIFICATION_LEVELS.get(user_clearance.lower(), 0)
        return user_level >= data_level

    def purge_expired_data(self) -> Dict[str, Any]:
        """
        Sweep the graph and delete entities where retention period has expired.
        """
        now = datetime.now(timezone.utc).isoformat()
        
        # 1. Find entities to purge
        find_query = f"""
            SELECT ?e WHERE {{
                ?e sa:retentionExpiresAt ?expiry .
                FILTER (?expiry < "{now}"^^xsd:dateTime)
            }}
        """
        results = self.client.query(find_query)
        bindings = results.get('results', {}).get('bindings', [])
        
        purged_count = 0
        for b in bindings:
            entity_uri = b['e']['value']
            # Delete entity and all its reified relationships
            delete_query = f"""
                PREFIX sa: <http://sandarbha.io/ontology#>
                DELETE WHERE {{ <{entity_uri}> ?p ?o }};
                DELETE WHERE {{ ?rel sa:subject <{entity_uri}> ; ?p2 ?o2 }};
                DELETE WHERE {{ ?rel sa:object <{entity_uri}> ; ?p3 ?o3 }};
            """
            self.client.update(delete_query)
            purged_count += 1
            
        return {
            "entities_purged": purged_count,
            "timestamp": now
        }

    def filter_context(self, context_list: List[Dict[str, Any]], user_clearance: str) -> List[Dict[str, Any]]:
        """
        Removes entities or relationships from a context list that the user
        does not have permission to see.
        """
        filtered_list = []
        user_level = self.CLASSIFICATION_LEVELS.get(user_clearance.lower(), 0)
        
        for item in context_list:
            # Check entity classification
            # Current SDK get_entity doesn't pull classification by default, 
            # we may need to pull it in get_contextual_neighborhood or here.
            
            # Simple implementation: we keep the entity but filter relationships
            new_item = item.copy()
            new_relationships = []
            
            for rel in item.get('relationships', []):
                rel_ctx = rel.get('context', {})
                rel_class = rel_ctx.get('dataClassification', 'internal')
                
                if self.is_accessible(rel_class, user_clearance):
                    new_relationships.append(rel)
                else:
                    logger.info(f"Compliance: Filtering sensitive fact {rel.get('rel_uri')}")
            
            new_item['relationships'] = new_relationships
            filtered_list.append(new_item)
            
        return filtered_list
