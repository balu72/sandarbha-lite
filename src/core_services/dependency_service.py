"""
Sandarbha Dependency Service
============================

Handles Dimension 14 (Dependency Context).
Tracks upstream/downstream impact and enables context inheritance.
"""

import logging
from typing import Any, Dict, List, Optional, Set
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class DependencyService:
    """
    Service for impact analysis and dependency management.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def add_dependency(self, subject_id: str, object_id: str, dep_type: str = "requires") -> bool:
        """
        Record a dependency between two entities.
        Predicates: sa:requires, sa:derivedFrom, sa:blocks, sa:enables
        """
        subject_uri = f"{self.config.entity_prefix}{subject_id}"
        object_uri = f"{self.config.entity_prefix}{object_id}"
        predicate = f"sa:{dep_type}"
        
        insert = f"""
            INSERT DATA {{
                <{subject_uri}> {predicate} <{object_uri}> .
            }}
        """
        return self.client.update(insert)

    def get_downstream_impact(self, entity_id: str, depth: int = 3) -> List[Dict[str, Any]]:
        """
        Find all entities impacted by a change to this entity (transitive).
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        
        query = f"""
            SELECT DISTINCT ?downstream ?name ?type ?dist
            WHERE {{
                <{entity_uri}> (^sa:requires|^sa:derivedFrom|^sa:enables)* ?downstream .
                ?downstream sa:name ?name .
                OPTIONAL {{ ?downstream sa:entityType ?type }}
                FILTER (?downstream != <{entity_uri}>)
            }}
            LIMIT 100
        """
        results = self.client.query(query)
        impacted = []
        for b in results.get('results', {}).get('bindings', []):
            impacted.append({
                "uri": b['downstream']['value'],
                "name": b['name']['value'],
                "type": b.get('type', {}).get('value', 'Entity')
            })
        return impacted

    def get_inherited_context(self, entity_uri: str) -> Dict[str, Any]:
        """
        Recursively check upstream dependencies for compliance or locale constraints.
        If Entity A requires Entity B, and B is 'Confidential', A effectively inherits 
        that constraint for the sake of reasoning.
        """
        # Fetch classifications and locales from the entire upstream path
        query = f"""
            SELECT DISTINCT ?ancestor ?classification ?locale ?legal
            WHERE {{
                <{entity_uri}> (sa:requires|sa:derivedFrom)* ?ancestor .
                OPTIONAL {{ ?ancestor sa:dataClassification ?classification }}
                OPTIONAL {{ ?ancestor sa:locale ?locale }}
                OPTIONAL {{ ?ancestor sa:legalSystem ?legal }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        inherited = {
            "max_classification": "public",
            "locales": set(),
            "legal_systems": set()
        }
        
        # Classification hierarchy for comparison
        levels = {"public": 0, "internal": 1, "confidential": 2, "secret": 3, "top_secret": 4}
        
        for b in bindings:
            if 'classification' in b:
                cls = b['classification']['value']
                if levels.get(cls, 0) > levels.get(inherited["max_classification"], 0):
                    inherited["max_classification"] = cls
            if 'locale' in b:
                inherited["locales"].add(b['locale']['value'])
            if 'legal' in b:
                inherited["legal_systems"].add(b['legal']['value'])
                
        # Convert sets to lists for JSON stability
        inherited["locales"] = list(inherited["locales"])
        inherited["legal_systems"] = list(inherited["legal_systems"])
        return inherited
