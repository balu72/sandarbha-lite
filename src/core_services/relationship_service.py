"""
Sandarbha Relationship Service
==============================

CRUD operations for context graph relationships.
Supports reified relationships with context dimensions.
Decoupled from Flask.
"""

import uuid
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class RelationshipService:
    """
    Service for managing relationships with context dimensions.
    """
    
    def __init__(self, client: FusekiClient):
        """
        Initialize RelationshipService.
        
        Args:
            client: An initialized FusekiClient instance.
        """
        self.client = client
        self.config = client.config
        self.rel_prefix = self.config.relationship_prefix
        self.entity_prefix = self.config.entity_prefix
        self.ontology_prefix = self.config.ontology_prefix
    
    def create_relationship(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a reified relationship with context dimensions."""
        rel_id = data.get('id') or str(uuid.uuid4())
        rel_uri = f"{self.rel_prefix}{rel_id}"
        now = datetime.now(timezone.utc).isoformat()
        
        subject = data['subject']
        predicate = data['predicate']
        obj = data['object']
        
        # Normalize URIs
        subject_uri = subject if subject.startswith('http') else f"{self.entity_prefix}{subject}"
        object_uri = obj if obj.startswith('http') else f"{self.entity_prefix}{obj}"
        predicate_uri = predicate if predicate.startswith('http') else f"{self.ontology_prefix}{predicate}"
        
        insert = f"""
            INSERT DATA {{
                <{rel_uri}> rdf:type sa:Relationship ;
                    sa:subject <{subject_uri}> ;
                    sa:predicate <{predicate_uri}> ;
                    sa:object <{object_uri}> ;
                    sa:createdAt "{now}"^^xsd:dateTime .
        """
        
        # Dimension 1: Temporal
        temporal = data.get('temporal', {})
        if temporal.get('validFrom'):
            insert += f'<{rel_uri}> sa:validFrom "{temporal["validFrom"]}"^^xsd:dateTime .\n'
        if temporal.get('validTo'):
            insert += f'<{rel_uri}> sa:validTo "{temporal["validTo"]}"^^xsd:dateTime .\n'
        
        # Dimension 5: Confidence
        confidence = data.get('confidence', {})
        if confidence.get('score') is not None:
            insert += f'<{rel_uri}> sa:confidence "{confidence["score"]}"^^xsd:float .\n'
        
        # Dimension 7: Priority
        priority = data.get('priority', {})
        if priority.get('level'):
            insert += f'<{rel_uri}> sa:priorityLevel "{self.client._escape(priority["level"])}" .\n'
        
        # Dimension 8: Access
        access = data.get('access', {})
        if access.get('level'):
            insert += f'<{rel_uri}> sa:accessLevel "{self.client._escape(access["level"])}" .\n'
        
        # Dimension 3: Narrative
        if data.get('narrative'):
            insert += f'<{rel_uri}> sa:narrative "{self.client._escape(data["narrative"])}" .\n'

        provenance = data.get('provenance', {})
        if provenance.get('source'):
            insert += f'<{rel_uri}> sa:source "{self.client._escape(provenance["source"])}" .\n'
        if provenance.get('extractionMethod'):
            insert += f'<{rel_uri}> sa:extractionMethod "{self.client._escape(provenance["extractionMethod"])}" .\n'
        if provenance.get('sourceUri'):
            insert += f'<{rel_uri}> sa:hasSource <{provenance["sourceUri"]}> .\n'

        # Add direct triple for querying
        insert += f'<{subject_uri}> <{predicate_uri}> <{object_uri}> .\n'
        insert += "}"
        
        self.client.update(insert)
        
        return {
            'id': rel_id,
            'uri': rel_uri,
            'subject': subject_uri,
            'predicate': predicate_uri,
            'object': object_uri,
            'createdAt': now
        }
    
    def update_relationship(self, rel_id: str, data: Dict[str, Any]) -> bool:
        """Update specific dimensions of a relationship."""
        rel_uri = f"{self.rel_prefix}{rel_id}"
        
        delete_clauses = []
        insert_clauses = []
        where_clauses = []
        
        # Update Dimensions
        
        # Confidence
        if 'confidence' in data:
            score = data['confidence'].get('score')
            if score is not None:
                delete_clauses.append(f"<{rel_uri}> sa:confidence ?c .")
                insert_clauses.append(f'<{rel_uri}> sa:confidence "{score}"^^xsd:float .')
                where_clauses.append(f"OPTIONAL {{ <{rel_uri}> sa:confidence ?c }}")
                
        # Access
        if 'access' in data:
            level = data['access'].get('level')
            if level:
                delete_clauses.append(f"<{rel_uri}> sa:accessLevel ?a .")
                insert_clauses.append(f'<{rel_uri}> sa:accessLevel "{self.client._escape(level)}" .')
                where_clauses.append(f"OPTIONAL {{ <{rel_uri}> sa:accessLevel ?a }}")

        # Temporal
        if 'temporal' in data:
            temp = data['temporal']
            if 'validFrom' in temp:
                delete_clauses.append(f"<{rel_uri}> sa:validFrom ?vf .")
                insert_clauses.append(f'<{rel_uri}> sa:validFrom "{temp["validFrom"]}"^^xsd:dateTime .')
                where_clauses.append(f"OPTIONAL {{ <{rel_uri}> sa:validFrom ?vf }}")
            if 'validTo' in temp:
                delete_clauses.append(f"<{rel_uri}> sa:validTo ?vt .")
                insert_clauses.append(f'<{rel_uri}> sa:validTo "{temp["validTo"]}"^^xsd:dateTime .')
                where_clauses.append(f"OPTIONAL {{ <{rel_uri}> sa:validTo ?vt }}")

        if not insert_clauses:
            return False

        delete_block = " ".join(delete_clauses)
        insert_block = " ".join(insert_clauses)
        where_block = f"<{rel_uri}> rdf:type sa:Relationship . " + " ".join(where_clauses)

        update_query = f"""
            DELETE {{ {delete_block} }}
            INSERT {{ {insert_block} }}
            WHERE  {{ {where_block} }}
        """
        
        return self.client.update(update_query)
    
    def get_relationship(self, rel_id: str) -> Optional[Dict[str, Any]]:
        """Get a relationship by ID."""
        rel_uri = f"{self.rel_prefix}{rel_id}"
        return self.client.get_entity(rel_uri)
    
    def delete_relationship(self, rel_id: str) -> bool:
        """Delete a relationship and its reification."""
        rel_uri = f"{self.rel_prefix}{rel_id}"
        rel_data = self.get_relationship(rel_id)
        if not rel_data:
            return False
            
        subject = rel_data.get('subject')
        predicate = rel_data.get('predicate')
        obj = rel_data.get('object')
        
        delete_statements = [
            f"DELETE {{ <{rel_uri}> ?p ?o }} WHERE {{ <{rel_uri}> ?p ?o }}",
            f"DELETE {{ ?s ?p <{rel_uri}> }} WHERE {{ ?s ?p <{rel_uri}> }}"
        ]
        
        if subject and predicate and obj:
            delete_statements.append(f"DELETE {{ <{subject}> <{predicate}> <{obj}> }} WHERE {{ <{subject}> <{predicate}> <{obj}> }}")
            
        full_delete = " ; \n".join(delete_statements)
        return self.client.update(full_delete, use_prefixes=False)

    def list_relationships(self, entity_id: str = None, limit: int = 100) -> List[Dict[str, Any]]:
        """List relationships."""
        entity_filter = ""
        if entity_id:
            entity_uri = f"{self.entity_prefix}{entity_id}"
            entity_filter = f"FILTER(?s = <{entity_uri}> || ?o = <{entity_uri}>)"
        
        query = f"""
            SELECT DISTINCT ?rel ?s ?p ?o ?confidence
            WHERE {{
                ?rel rdf:type sa:Relationship ;
                    sa:subject ?s ;
                    sa:predicate ?p ;
                    sa:object ?o .
                {entity_filter}
                OPTIONAL {{ ?rel sa:confidence ?confidence }}
            }}
            LIMIT {limit}
        """
        
        results = self.client.query(query)
        rels = []
        for b in results.get('results', {}).get('bindings', []):
            rels.append({
                'uri': b['rel']['value'],
                'id': b['rel']['value'].split('/')[-1],
                'subject': b['s']['value'],
                'predicate': b['p']['value'],
                'object': b['o']['value'],
                'confidence': float(b['confidence']['value']) if 'confidence' in b else None
            })
        return rels
