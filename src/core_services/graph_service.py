"""
Sandarbha Graph Service
=======================

Manage named context graphs.
Decoupled from Flask.
"""

import uuid
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class GraphService:
    """
    Service for managing named context graphs.
    """
    
    def __init__(self, client: FusekiClient):
        """
        Initialize GraphService.
        
        Args:
            client: An initialized FusekiClient instance.
        """
        self.client = client
        self.config = client.config
        self.graph_prefix = self.config.graph_prefix
    
    def create_graph(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new named context graph."""
        graph_id = data.get('id') or str(uuid.uuid4())
        graph_uri = f"{self.graph_prefix}{graph_id}"
        now = datetime.now(timezone.utc).isoformat()
        
        name = self.client._escape(data.get('name', f'Graph {graph_id}'))
        description = self.client._escape(data.get('description', ''))
        
        insert = f"""
            INSERT DATA {{
                <{graph_uri}> rdf:type sa:ContextGraph ;
                    sa:graphId "{graph_id}" ;
                    sa:graphName "{name}" ;
                    sa:graphDescription "{description}" ;
                    sa:graphCreatedAt "{now}"^^xsd:dateTime .
            }}
        """
        
        self.client.update(insert)
        
        return {
            'id': graph_id,
            'uri': graph_uri,
            'name': data.get('name', f'Graph {graph_id}'),
            'description': data.get('description', ''),
            'createdAt': now
        }
    
    def get_graph(self, graph_id: str) -> Optional[Dict[str, Any]]:
        """Get a context graph by ID."""
        graph_uri = f"{self.graph_prefix}{graph_id}"
        return self.client.get_entity(graph_uri)
    
    def delete_graph(self, graph_id: str) -> bool:
        """Delete a context graph and all its contents."""
        graph_uri = f"{self.graph_prefix}{graph_id}"
        self.client.delete_entity(graph_uri)
        self.client.update(f"DROP SILENT GRAPH <{graph_uri}>")
        return True
    
    def list_graphs(self, limit: int = 100) -> List[Dict[str, Any]]:
        """List all context graphs."""
        query = f"""
            SELECT ?g ?name ?description ?createdAt
            WHERE {{
                ?g rdf:type sa:ContextGraph .
                OPTIONAL {{ ?g sa:graphName ?name }}
                OPTIONAL {{ ?g sa:graphDescription ?description }}
                OPTIONAL {{ ?g sa:graphCreatedAt ?createdAt }}
            }}
            ORDER BY DESC(?createdAt)
            LIMIT {limit}
        """
        
        results = self.client.query(query)
        graphs = []
        for b in results.get('results', {}).get('bindings', []):
            graphs.append({
                'uri': b['g']['value'],
                'id': b['g']['value'].split('/')[-1],
                'name': b.get('name', {}).get('value', ''),
                'description': b.get('description', {}).get('value', ''),
                'createdAt': b.get('createdAt', {}).get('value', '')
            })
        return graphs
