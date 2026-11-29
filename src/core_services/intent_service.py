"""
Sandarbha Intent Service
========================

Handles Dimension 10 (Intent Context).
Enables goal-aware retrieval by aligning graph context with user purpose.
"""

import logging
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class IntentService:
    """
    Service for managing intent and task types.
    """
    
    # Task types influence which facets of context are prioritized
    TASK_PRIORITIES = {
        "historical_audit": ["Temporal", "Provenance", "Compliance"],
        "future_prediction": ["Freshness", "Confidence", "Trend"],
        "risk_assessment": ["Compliance", "Confidence", "Validation"],
        "discovery": ["Semantic", "Relational", "Locale"],
        "general": ["Semantic", "Confidence"]
    }

    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def get_priorities(self, task_type: str) -> List[str]:
        """Returns ordered list of context dimensions to prioritize for a task."""
        return self.TASK_PRIORITIES.get(task_type.lower(), self.TASK_PRIORITIES["general"])

    def get_intent_context_for_llm(self, entity_uris: List[str]) -> str:
        """Format stored entity intent and goals for the reasoning prompt."""
        if not entity_uris:
            return ""

        uri_list = " ".join(f"<{uri}>" for uri in entity_uris)
        query = f"""
            SELECT ?e ?name ?intent ?goal ?taskType
            WHERE {{
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:intent ?intent }}
                OPTIONAL {{ ?e sa:goal ?goal }}
                OPTIONAL {{ ?e sa:taskType ?taskType }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])

        lines = []
        for binding in bindings:
            intent = binding.get('intent', {}).get('value')
            goal = binding.get('goal', {}).get('value')
            task_type = binding.get('taskType', {}).get('value')
            if not any((intent, goal, task_type)):
                continue

            name = binding.get('name', {}).get(
                'value', binding['e']['value'].rsplit('/', 1)[-1]
            )
            details = []
            if intent:
                details.append(f"intent: {intent}")
            if goal:
                details.append(f"goal: {goal}")
            if task_type:
                details.append(f"task type: {task_type}")
            lines.append(f"- {name}: {', '.join(details)}")

        if not lines:
            return ""
        return "ENTITY INTENT CONTEXT:\n" + "\n".join(lines)

    def set_intent(self, entity_id: str, intent: str, goal: Optional[str] = None, task_type: str = "general") -> bool:
        """
        Assign an intent/goal to an entity or relationship.
        """
        entity_uri = f"{self.config.entity_prefix}{entity_id}"
        
        insert = f"""
            DELETE {{ 
                <{entity_uri}> sa:intent ?i ; sa:goal ?g ; sa:taskType ?t .
            }}
            INSERT {{ 
                <{entity_uri}> sa:intent "{self.client._escape(intent)}" ;
                             sa:goal "{self.client._escape(goal or '')}" ;
                             sa:taskType "{self.client._escape(task_type)}" .
            }}
            WHERE {{ 
                <{entity_uri}> rdf:type ?type .
                OPTIONAL {{ <{entity_uri}> sa:intent ?i }}
                OPTIONAL {{ <{entity_uri}> sa:goal ?g }}
                OPTIONAL {{ <{entity_uri}> sa:taskType ?t }}
            }}
        """
        return self.client.update(insert)
