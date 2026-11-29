"""
Sandarbha Freshness & Lifecycle Service
=======================================

Handles automated entropy detection, decay logic, and lifecycle transitions.
Implements Dimension 11 (Lifecycle) and Dimension 12 (Freshness) of the
Sandarbha 18-dimension context model.
"""

import math
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class FreshnessService:
    """
    Service for managing data freshness and automated decay.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def calculate_freshness(
        self, 
        last_verified_at: datetime, 
        decay_function: str = "exponential",
        half_life_days: int = 30,
        stale_after_days: int = 90
    ) -> float:
        """
        Calculate current freshness score (0.0 to 1.0).
        """
        now = datetime.now(timezone.utc)
        delta = now - last_verified_at
        days_passed = delta.total_seconds() / 86400.0
        
        if days_passed < 0: return 1.0 # Future dates are fresh

        if decay_function == "linear":
            score = max(0.0, 1.0 - (days_passed / stale_after_days))
        elif decay_function == "exponential":
            # N(t) = N0 * e^(-lambda * t)
            # lambda = ln(2) / half_life
            decay_constant = math.log(2) / half_life_days
            score = math.exp(-decay_constant * days_passed)
        elif decay_function == "step":
            score = 1.0 if days_passed < stale_after_days else 0.0
        else:
            # Default to slow exponential
            decay_constant = math.log(2) / 365.0
            score = math.exp(-decay_constant * days_passed)
            
        return round(score, 4)

    def update_graph_freshness(self) -> Dict[str, Any]:
        """
        Sweep the graph and update freshness scores for all entities.
        Actually updates the triplestore.
        """
        # 1. Find all entities with lastVerifiedAt
        query = """
            SELECT ?e ?lastVerified ?decayFunc ?halfLife ?staleDays ?status
            WHERE {
                ?e sa:lastVerifiedAt ?lastVerified .
                OPTIONAL { ?e sa:decayFunction ?decayFunc }
                OPTIONAL { ?e sa:halfLife ?halfLife }
                OPTIONAL { ?e sa:staleAfterDays ?staleDays }
                OPTIONAL { ?e sa:lifecycleStatus ?status }
            }
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        updates = []
        now_ts = datetime.now(timezone.utc).isoformat()
        processed = 0
        deprecated = 0
        
        for b in bindings:
            entity_uri = b['e']['value']
            lv_str = b['lastVerified']['value']
            
            try:
                # Handle Z or +00:00
                lv_date = datetime.fromisoformat(lv_str.replace('Z', '+00:00'))
            except ValueError:
                continue
                
            decay_func = b.get('decayFunc', {}).get('value', 'exponential')
            half_life = int(b.get('halfLife', {}).get('value', 30))
            stale_days = int(b.get('staleDays', {}).get('value', 90))
            current_status = b.get('status', {}).get('value', 'active')
            
            # Calculate new score
            new_score = self.calculate_freshness(
                lv_date, decay_func, half_life, stale_days
            )
            
            # Calculate drift (inverse of freshness for now)
            drift_score = round(1.0 - new_score, 4)
            
            # Logic: If freshness < 0.1 and status is active, move to deprecated
            new_status = current_status
            if new_score < 0.1 and current_status == "active":
                new_status = "deprecated"
                deprecated += 1
            
            # Prepare SPARQL update for this entity
            # We DELETE old values and INSERT new ones
            update_clause = f"""
                DELETE {{ 
                    <{entity_uri}> sa:freshnessScore ?f ; 
                                 sa:driftScore ?d ;
                                 sa:lifecycleStatus ?s ;
                                 sa:updatedAt ?u .
                }}
                INSERT {{ 
                    <{entity_uri}> sa:freshnessScore "{new_score}"^^xsd:float ;
                                 sa:driftScore "{drift_score}"^^xsd:float ;
                                 sa:lifecycleStatus "{new_status}" ;
                                 sa:updatedAt "{now_ts}"^^xsd:dateTime .
                }}
                WHERE {{ 
                    <{entity_uri}> sa:lastVerifiedAt ?lv .
                    OPTIONAL {{ <{entity_uri}> sa:freshnessScore ?f }}
                    OPTIONAL {{ <{entity_uri}> sa:driftScore ?d }}
                    OPTIONAL {{ <{entity_uri}> sa:lifecycleStatus ?s }}
                    OPTIONAL {{ <{entity_uri}> sa:updatedAt ?u }}
                }};
            """
            updates.append(update_clause)
            processed += 1
            
        if updates:
            # Batch updates for performance
            # Note: Depending on triplestore limits, we might want to chunk this.
            full_update = "PREFIX sa: <http://sandarbha.io/ontology#>\n" + "\n".join(updates)
            self.client.update(full_update)
            
        return {
            "entities_processed": processed,
            "entities_deprecated": deprecated,
            "timestamp": now_ts
        }

    def verify_entity(self, entity_id: str) -> bool:
        """
        Manually verify an entity, resetting its freshness.
        """
        entity_uri = f"{self.client.config.entity_prefix}{entity_id}"
        now = datetime.now(timezone.utc).isoformat()
        
        update = f"""
            DELETE {{ 
                <{entity_uri}> sa:lastVerifiedAt ?lv ;
                             sa:freshnessScore ?f ;
                             sa:driftScore ?d ;
                             sa:lifecycleStatus ?s ;
                             sa:updatedAt ?u .
            }}
            INSERT {{ 
                <{entity_uri}> sa:lastVerifiedAt "{now}"^^xsd:dateTime ;
                             sa:freshnessScore "1.0"^^xsd:float ;
                             sa:driftScore "0.0"^^xsd:float ;
                             sa:lifecycleStatus "validated" ;
                             sa:updatedAt "{now}"^^xsd:dateTime .
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:lastVerifiedAt ?lv }}
                OPTIONAL {{ <{entity_uri}> sa:freshnessScore ?f }}
                OPTIONAL {{ <{entity_uri}> sa:driftScore ?d }}
                OPTIONAL {{ <{entity_uri}> sa:lifecycleStatus ?s }}
                OPTIONAL {{ <{entity_uri}> sa:updatedAt ?u }}
            }}
        """
        return self.client.update(update)
