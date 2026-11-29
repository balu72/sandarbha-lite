"""
Sandarbha Access Service
========================

Handles Dimension 8 (Access Context).
Manages visibility settings, access levels, and group-based permissions.
"""

import logging
import json
from typing import Any, Dict, List, Optional, Set
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class AccessService:
    """
    Service for managing fine-grained access control and visibility.
    """
    
    LEVEL_HIERARCHY = {
        "public": 0,
        "internal": 1,
        "confidential": 2,
        "restricted": 3
    }

    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def set_access_control(
        self, 
        entity_id: str, 
        level: str = "internal", 
        visibility: str = "visible",
        groups: Optional[List[str]] = None
    ) -> bool:
        """
        Set access level and groups for an entity.
        Levels: public, internal, confidential, restricted.
        Visibility: visible, hidden, archived.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        
        insert = f"""
            DELETE {{ 
                <{entity_uri}> sa:accessLevel ?l ; 
                             sa:visibility ?v ; 
                             sa:accessGroups ?g .
            }}
            INSERT {{ 
                <{entity_uri}> sa:accessLevel "{level}" ;
                             sa:visibility "{visibility}" .
        """
        
        if groups:
            groups_json = json.dumps(groups)
            insert += f'<{entity_uri}> sa:accessGroups "{self.client._escape(groups_json)}" .\n'
            
        insert += f"""
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:accessLevel ?l }}
                OPTIONAL {{ <{entity_uri}> sa:visibility ?v }}
                OPTIONAL {{ <{entity_uri}> sa:accessGroups ?g }}
            }}
        """
        return self.client.update(insert)

    def authorize_entities(self, entity_uris: List[str], user_level: str, user_groups: Set[str]) -> List[str]:
        """
        Filters a list of entity URIs based on user level and group membership.
        """
        if not entity_uris: return []
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?level ?groups ?visibility
            WHERE {{
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:accessLevel ?level }}
                OPTIONAL {{ ?e sa:accessGroups ?groups }}
                OPTIONAL {{ ?e sa:visibility ?visibility }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        authorized = []
        user_rank = self.LEVEL_HIERARCHY.get(user_level, 0)
        
        for b in bindings:
            uri = b['e']['value']
            
            # 1. Check Visibility
            viz = b.get('visibility', {}).get('value', 'visible')
            if viz == 'hidden': continue
            
            # 2. Check Level Hierarchy
            ent_level = b.get('level', {}).get('value', 'public')
            ent_rank = self.LEVEL_HIERARCHY.get(ent_level, 0)
            
            if user_rank >= ent_rank:
                authorized.append(uri)
                continue
                
            # 3. Check Groups (Entitlement override)
            if 'groups' in b:
                try:
                    ent_groups = set(json.loads(b['groups']['value']))
                    if not user_groups.isdisjoint(ent_groups):
                        authorized.append(uri)
                except: pass
                
        return authorized

    def get_access_context_for_llm(self, entity_uris: List[str]) -> str:
        """
        Retrieves access metadata for a set of entities.
        """
        if not entity_uris: return ""
        
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?level ?visibility
            WHERE {{
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:accessLevel ?level }}
                OPTIONAL {{ ?e sa:visibility ?visibility }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return ""
        
        lines = ["ACCESS & VISIBILITY CONTEXT:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            level = b.get('level', {}).get('value', 'public').upper()
            viz = b.get('visibility', {}).get('value', 'visible')
            
            line = f"- {name}: Access Level {level} (Status: {viz})"
            lines.append(line)
            
        return "\n".join(lines)
