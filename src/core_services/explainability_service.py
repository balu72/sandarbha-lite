"""
Sandarbha Explainability Service
================================

Handles Dimension 14 (Validation) and reasoning traces.
Enables auditable transparent AI by recording reasoning paths in the graph.
"""

import uuid
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class ExplainabilityService:
    """
    Service for recording and retrieving reasoning traces.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    def record_trace(self, question: str, answer: str, explanation: str, relevant_facts: List[str], confidence: float) -> str:
        """
        Records a reasoning trace in the graph.
        Returns the trace URI.
        """
        trace_id = str(uuid.uuid4())
        trace_uri = f"http://sandarbha.io/traces/{trace_id}"
        now = datetime.now(timezone.utc).isoformat()
        
        # 1. Create the trace container
        insert = f"""
            INSERT DATA {{
                <{trace_uri}> rdf:type sa:ReasoningTrace ;
                    sa:traceId "{trace_id}" ;
                    sa:question "{self.client._escape(question)}" ;
                    sa:answer "{self.client._escape(answer)}" ;
                    sa:explanation "{self.client._escape(explanation)}" ;
                    sa:confidence "{confidence}"^^xsd:float ;
                    sa:createdAt "{now}"^^xsd:dateTime .
        """
        
        # 2. Add individual steps for each relevant fact
        for i, fact_uri in enumerate(relevant_facts):
            step_id = str(uuid.uuid4())
            step_uri = f"http://sandarbha.io/steps/{step_id}"
            insert += f"""
                <{trace_uri}> sa:hasReasoningStep <{step_uri}> .
                <{step_uri}> rdf:type sa:ReasoningStep ;
                    sa:stepOrder "{i+1}"^^xsd:integer ;
                    sa:usedRelationship <{fact_uri}> ;
                    sa:stepDescription "Fact used as evidence for the answer." .
            """
            
        insert += "}"
        self.client.update(insert)
        return trace_uri

    def get_trace(self, trace_id: str) -> Dict[str, Any]:
        """
        Retrieves a reasoning trace and its steps.
        """
        trace_uri = f"http://sandarbha.io/traces/{trace_id}"
        query = f"""
            SELECT ?q ?a ?exp ?conf ?created ?step ?order ?fact
            WHERE {{
                <{trace_uri}> sa:question ?q ;
                             sa:answer ?a ;
                             sa:explanation ?exp ;
                             sa:confidence ?conf ;
                             sa:createdAt ?created .
                OPTIONAL {{
                    <{trace_uri}> sa:hasReasoningStep ?step .
                    ?step sa:stepOrder ?order ;
                          sa:usedRelationship ?fact .
                }}
            }}
            ORDER BY ?order
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings:
            return {}
            
        trace = {
            "trace_id": trace_id,
            "question": bindings[0]['q']['value'],
            "answer": bindings[0]['a']['value'],
            "explanation": bindings[0]['exp']['value'],
            "confidence": float(bindings[0]['conf']['value']),
            "created_at": bindings[0]['created']['value'],
            "steps": []
        }
        
        for b in bindings:
            if 'step' in b:
                trace['steps'].append({
                    "step_uri": b['step']['value'],
                    "order": int(b['order']['value']),
                    "fact_uri": b['fact']['value']
                })
                
        return trace
