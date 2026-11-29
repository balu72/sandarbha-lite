"""
Sandarbha Query Service
=======================

Execute SPARQL queries and predefined templates.
Decoupled from Flask.
"""

import logging
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class QueryService:
    """
    Service for executing raw SPARQL queries and templates.
    """
    
    def __init__(self, client: FusekiClient):
        """
        Initialize QueryService.
        
        Args:
            client: An initialized FusekiClient instance.
        """
        self.client = client
        self.config = client.config
        
        self.templates = {
            'all_entities': (
                'SELECT ?entity ?name ?type WHERE { '
                '?entity rdf:type ?type . '
                '?type rdfs:subClassOf* sa:Entity . '
                'OPTIONAL { ?entity sa:name ?name } } '
                'LIMIT 100'
            ),
            'entity_relationships': (
                'SELECT ?rel ?predicate ?target WHERE { '
                '?rel sa:subject <{entity_uri}> ; '
                'sa:predicate ?predicate ; '
                'sa:object ?target . }'
            ),
            'high_confidence': (
                'SELECT ?rel ?subject ?predicate ?object ?confidence WHERE { '
                '?rel rdf:type sa:Relationship ; '
                'sa:subject ?subject ; '
                'sa:predicate ?predicate ; '
                'sa:object ?object ; '
                'sa:confidence ?confidence . '
                'FILTER(?confidence >= 0.8) } '
                'ORDER BY DESC(?confidence)'
            )
        }
    
    def execute_raw(self, sparql_query: str) -> Dict[str, Any]:
        """Execute a raw SPARQL query."""
        return self.client.query(sparql_query)
    
    def execute_template(self, template_name: str, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Execute a predefined query template with parameters.
        
        Args:
            template_name: Key in self.templates
            params: Dictionary of parameters to substitute in the template
        """
        if template_name not in self.templates:
            raise ValueError(f"Template '{template_name}' not found.")
            
        query = self.templates[template_name]
        params = params or {}
        
        # Substitute parameters
        for key, value in params.items():
            query = query.replace(f'{{{key}}}', str(value))
            
        return self.client.query(query)
    
    def list_templates(self) -> List[Dict[str, str]]:
        """List available query templates."""
        return [
            {'name': 'all_entities', 'description': 'Get all entities (limit 100)'},
            {'name': 'entity_relationships', 'description': 'Get relationships for a specific entity URI'},
            {'name': 'high_confidence', 'description': 'Get relationships with confidence >= 0.8'}
        ]
