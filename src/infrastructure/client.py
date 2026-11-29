"""
Sandarbha Fuseki Client
=======================

Decoupled SPARQL wrapper for Apache Jena Fuseki.
Multi-tenant compatible with named graph isolation.
No dependency on Flask or other web frameworks.
"""

import logging
import re
from typing import Any, Dict, List, Optional
from SPARQLWrapper import SPARQLWrapper, JSON, POST, BASIC
from .config import SandarbhaConfig

logger = logging.getLogger(__name__)

class FusekiClient:
    """
    Client for interacting with Apache Jena Fuseki SPARQL server.
    
    Supports multi-tenancy via named graphs:
    - Each tenant gets an isolated named graph
    - All queries/updates are scoped to the tenant's graph
    """
    
    def __init__(self, config: Optional[SandarbhaConfig] = None, tenant_id: Optional[str] = None):
        """
        Initialize Fuseki client.
        
        Args:
            config: SandarbhaConfig object. If None, uses defaults from environment.
            tenant_id: Tenant ID for graph isolation (optional)
        """
        self.config = config or SandarbhaConfig.from_env()
        self.tenant_id = tenant_id
        
        self.prefixes = f"""
            PREFIX sa: <{self.config.ontology_prefix}>
            PREFIX entity: <{self.config.entity_prefix}>
            PREFIX tenant: <{self.config.tenant_prefix}>
            PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            PREFIX prov: <http://www.w3.org/ns/prov#>
        """
    
    @property
    def graph_uri(self) -> Optional[str]:
        """Get the named graph URI for the current tenant."""
        if self.tenant_id:
            return f"{self.config.tenant_prefix}{self.tenant_id}"
        return None
    
    def _get_sparql(self, endpoint: str, for_update: bool = False) -> SPARQLWrapper:
        sparql = SPARQLWrapper(endpoint)
        sparql.setReturnFormat(JSON)
        if for_update:
            sparql.setMethod(POST)
        if self.config.username and self.config.password:
            sparql.setCredentials(self.config.username, self.config.password)
            sparql.setHTTPAuth(BASIC)
        return sparql
    
    def _wrap_with_graph(self, sparql_stmt: str, for_update: bool = False) -> str:
        """
        Wrap SPARQL statement with WITH clause for tenant isolation.
        """
        if not self.graph_uri or not for_update:
            return sparql_stmt
        
        parts = []
        current_part = []
        in_string = False
        escape = False
        brace_depth = 0
        
        # Semicolon split that is aware of strings AND curly brace nesting
        for char in sparql_stmt:
            if escape:
                current_part.append(char)
                escape = False
            elif char == '\\':
                current_part.append(char)
                escape = True
            elif char == '"':
                current_part.append(char)
                in_string = not in_string
            elif char == '{' and not in_string:
                current_part.append(char)
                brace_depth += 1
            elif char == '}' and not in_string:
                current_part.append(char)
                brace_depth = max(0, brace_depth - 1)
            elif char == ';' and not in_string and brace_depth == 0:
                parts.append("".join(current_part).strip())
                current_part = []
            else:
                current_part.append(char)
        
        if current_part:
            parts.append("".join(current_part).strip())
        
        wrapped_parts = []
        for p in parts:
            if not p:
                continue
            
            p_trimmed = p.strip()
            p_upper = p_trimmed.upper()
            
            if p_upper.startswith('WITH') or p_upper.startswith('GRAPH'):
                wrapped_parts.append(p_trimmed)
                continue
            
            if 'DATA' in p_upper:
                new_p = re.sub(r'INSERT\s+DATA', 'INSERT', p_trimmed, flags=re.IGNORECASE)
                new_p = re.sub(r'DELETE\s+DATA', 'DELETE', new_p, flags=re.IGNORECASE)
                if 'WHERE' not in new_p.upper():
                    new_p = f"{new_p}\nWHERE {{ }}"
                wrapped_parts.append(f"WITH <{self.graph_uri}>\n{new_p}")
            elif 'DELETE WHERE' in p_upper:
                braces = re.search(r'\{([\s\S]*)\}', p_trimmed)
                if braces:
                    inner = braces.group(1)
                    new_p = f"DELETE {{ {inner} }} WHERE {{ {inner} }}"
                    wrapped_parts.append(f"WITH <{self.graph_uri}>\n{new_p}")
                else:
                    wrapped_parts.append(f"WITH <{self.graph_uri}>\n{p_trimmed}")
            else:
                wrapped_parts.append(f"WITH <{self.graph_uri}>\n{p_trimmed}")
        
        return " ; \n".join(wrapped_parts)
    
    def query(self, sparql_query: str, use_prefixes: bool = True) -> Dict[str, Any]:
        """Execute a SPARQL SELECT or ASK query."""
        try:
            sparql = self._get_sparql(self.config.query_endpoint)
            if self.graph_uri:
                sparql.addParameter("default-graph-uri", self.graph_uri)
            
            full_query = f"{self.prefixes}\n{sparql_query}" if use_prefixes else sparql_query
            sparql.setQuery(full_query)
            return sparql.query().convert()
        except Exception as e:
            logger.error(f"SPARQL query failed: {e}")
            raise
    
    def update(self, sparql_update: str, use_prefixes: bool = True) -> bool:
        """Execute a SPARQL UPDATE (INSERT/DELETE)."""
        try:
            sparql = self._get_sparql(self.config.update_endpoint, for_update=True)
            update_stmt = self._wrap_with_graph(sparql_update, for_update=True)
            full_update = f"{self.prefixes}\n{update_stmt}" if use_prefixes else update_stmt
            sparql.setQuery(full_update)
            sparql.query()
            return True
        except Exception as e:
            logger.error(f"SPARQL update failed: {e}")
            raise

    def get_entity(self, entity_uri: str) -> Dict[str, Any]:
        """Get all triples for an entity within tenant's graph."""
        query = f"SELECT ?p ?o WHERE {{ <{entity_uri}> ?p ?o . }}"
        results = self.query(query)
        
        entity_data = {'uri': entity_uri}
        for binding in results.get('results', {}).get('bindings', []):
            pred = binding['p']['value'].split('#')[-1].split('/')[-1]
            obj = binding['o']
            val = obj['value']
            if obj['type'] == 'literal' and 'datatype' in obj:
                if 'integer' in obj['datatype']:
                    val = int(val)
                elif 'float' in obj['datatype'] or 'decimal' in obj['datatype']:
                    val = float(val)
                elif 'boolean' in obj['datatype']:
                    val = val.lower() == 'true'
            entity_data[pred] = val
        return entity_data
    
    def delete_entity(self, entity_uri: str) -> bool:
        """Delete an entity and all its triples within tenant's graph."""
        update1 = f"DELETE {{ <{entity_uri}> ?p ?o . }} WHERE {{ <{entity_uri}> ?p ?o . }}"
        update2 = f"DELETE {{ ?s ?p <{entity_uri}> . }} WHERE {{ ?s ?p <{entity_uri}> . }}"
        
        try:
            self.update(update1, use_prefixes=False)
            self.update(update2, use_prefixes=False)
            return True
        except Exception as e:
            logger.error(f"Failed to delete entity {entity_uri}: {e}")
            raise

    def check_connection(self) -> bool:
        """Check if Fuseki is accessible."""
        try:
            sparql = self._get_sparql(self.config.query_endpoint)
            sparql.setQuery("ASK { ?s ?p ?o }")
            sparql.query()
            return True
        except:
            return False

    def get_tenant_stats(self) -> Dict[str, int]:
        """Get entity/relationship counts for current tenant."""
        entity_query = """
            SELECT (COUNT(DISTINCT ?s) as ?count)
            WHERE { ?s a ?type . ?s sa:name ?name . }
        """
        rel_query = """
            SELECT (COUNT(*) as ?count)
            WHERE { ?s sa:predicate ?p . }
        """
        
        try:
            entity_result = self.query(entity_query)
            entity_count = int(entity_result['results']['bindings'][0]['count']['value']) if entity_result['results']['bindings'] else 0
            
            rel_result = self.query(rel_query)
            rel_count = int(rel_result['results']['bindings'][0]['count']['value']) if rel_result['results']['bindings'] else 0
            
            return {'entities': entity_count, 'relationships': rel_count}
        except:
            return {'entities': 0, 'relationships': 0}

    def _escape(self, val: str) -> str:
        return val.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
