"""
Sandarbha Reasoning Engine
==========================

Implements the CGR³ (Retrieve -> Re-rank -> Reason) paradigm.
Transforms static graph data into contextualized answers using LLMs.
"""

import json
import logging
from typing import Any, Dict, List, Optional, Tuple
from openai import OpenAI
from ..infrastructure.client import FusekiClient
from .retrieval_service import RetrievalService
from .compliance_service import ComplianceService
from .temporal_service import TemporalService
from .spatial_service import SpatialService
from .explainability_service import ExplainabilityService
from .intent_service import IntentService
from .locale_service import LocaleService
from .narrative_service import NarrativeService
from .dependency_service import DependencyService
from .reasoning_role_service import ReasoningRoleService
from .validation_service import ValidationService
from .categorical_service import CategoricalService
from .lifecycle_service import LifecycleService
from .provenance_service import ProvenanceService
from .confidence_service import ConfidenceService
from .relational_service import RelationalService
from .access_service import AccessService
from .priority_service import PriorityService

logger = logging.getLogger(__name__)

class ReasoningEngine:
    """
    The intelligence layer of Sandarbha.
    
    Implements the CGR³ (Retrieve -> Re-rank -> Reason) paradigm:
    1. Retrieve: Fetches context-rich neighborhood from the graph.
    2. Re-rank: Uses LLM to select the most relevant facts based on 18 dimensions.
    3. Reason: Generates explained answers with sufficiency checks.
    """
    
    def __init__(
        self,
        client: FusekiClient,
        retrieval_service: Optional[RetrievalService] = None,
    ):
        """
        Initialize the Reasoning Engine.
        """
        self.client = client
        self.config = client.config
        self.openai = None
        self.retrieval = retrieval_service or RetrievalService(client)
        
        if self.config.openai_api_key:
            self.openai = OpenAI(api_key=self.config.openai_api_key)
        
    def get_contextual_neighborhood(
        self,
        entity_uri: str,
        depth: int = 1,
        limit: int = 100,
    ) -> Dict[str, Any]:
        """
        CGR³ Step 1: Retrieve context-rich neighborhood for an entity.
        """
        # 1. Retrieve the bounded neighborhood before using the URI in a query.
        neighborhood = self.retrieval.get_neighborhood(
            entity_uri, depth=depth, limit=limit
        )
        entity_data = self.client.get_entity(entity_uri)
            
        return {
            'entity_uri': entity_uri,
            'name': entity_data.get('name', 'Unknown'),
            'type': entity_data.get('entityType', 'Entity'),
            'relationships': neighborhood["relationships"],
        }

    def _format_context_as_text(self, context_list: List[Dict[str, Any]]) -> str:
        """Helper to convert graph context into a readable prompt segment."""
        lines = []
        for item in context_list:
            name = item.get('name', 'Entity')
            lines.append(f"Entity: {name} (<{item['entity_uri']}>)")
            for rel in item['relationships']:
                ctx = rel['context']
                subject = rel.get('subject')
                obj = rel['object']
                if subject == item['entity_uri']:
                    line = f"  - [{rel['predicate']}] -> {obj}"
                elif obj == item['entity_uri']:
                    line = f"  - {subject} -[{rel['predicate']}]-> {obj}"
                else:
                    line = f"  - {subject} -[{rel['predicate']}]-> {obj}"
                ctx_meta = []
                if ctx['confidence']: ctx_meta.append(f"conf: {ctx['confidence']}")
                if ctx['source']: ctx_meta.append(f"source: {ctx['source']}")
                if ctx['validFrom']: ctx_meta.append(f"since: {ctx['validFrom']}")
                if ctx['dataClassification']: ctx_meta.append(f"class: {ctx['dataClassification']}")
                
                if ctx_meta:
                    line += f" ({', '.join(ctx_meta)})"
                if ctx['narrative']:
                    line += f" | Narrative: {ctx['narrative']}"
                
                lines.append(line)
        return "\n".join(lines)

    def ask(
        self,
        question: str,
        entity_context_uris: List[str],
        user_clearance: str = "internal",
        reference_point: Optional[Tuple[float, float]] = None,
        record_trace: bool = True,
        intent: str = "general",
        locale: str = "en-US",
        follow_dependencies: bool = True,
        retrieval_depth: int = 1,
    ) -> Dict[str, Any]:
        """
        CGR³ full pipeline: Retrieve -> Re-rank -> Reason.
        """
        if not self.openai:
            return {"error": "OpenAI API key missing in configuration."}

        # Step 1: Retrieve
        all_context = []
        inherited_constraints = []
        
        dep_svc = DependencyService(self.client)
        
        for uri in entity_context_uris:
            all_context.append(
                self.get_contextual_neighborhood(uri, depth=retrieval_depth)
            )
            
            # Step 1.1: Dependency Inheritance
            if follow_dependencies:
                inherited = dep_svc.get_inherited_context(uri)
                if inherited['max_classification'] != "public":
                    inherited_constraints.append(f"- {uri} inherits '{inherited['max_classification']}' classification from upstream dependencies.")
            
        # Step 1.5: Compliance Filtering
        compliance = ComplianceService(self.client)
        all_context = compliance.filter_context(all_context, user_clearance)
        
        # Step 1.10: Identify significant dependencies for the prompt
        dependency_text = ""
        if follow_dependencies and inherited_constraints:
            dependency_text = "DEPENDENCY & INHERITANCE CONTEXT:\n" + "\n".join(inherited_constraints)

        # Step 1.6: Spatial Enrichment
        spatial = SpatialService(self.client)
        spatial_text = ""
        if reference_point:
            spatial_text = spatial.get_spatial_context_for_llm(
                entity_context_uris, 
                reference_lat=reference_point[0], 
                reference_lon=reference_point[1]
            )
        else:
            spatial_text = spatial.get_spatial_context_for_llm(entity_context_uris)

        # Step 1.7: Intent Alignment
        intent_svc = IntentService(self.client)
        priorities = intent_svc.get_priorities(intent)
        priority_instruction = f"For this '{intent}' task, prioritize the following dimensions: {', '.join(priorities)}."
        intent_text = intent_svc.get_intent_context_for_llm(entity_context_uris)

        # Step 1.8: Locale Enrichment
        loc_svc = LocaleService(self.client)
        locale_text = loc_svc.get_locale_context_for_llm(entity_context_uris)
        locale_instruction = f"The user's locale is {locale}. Ensure the answer respects the provided cultural and legal context."

        # Step 1.9: Narrative Unstructured Enrichment
        narrative_svc = NarrativeService(self.client)
        narrative_text = narrative_svc.get_narrative_context_for_llm(entity_context_uris)

        # Step 1.11: Reasoning Role Enrichment
        role_svc = ReasoningRoleService(self.client)
        role_text = role_svc.get_role_context_for_llm(entity_context_uris)

        # Step 1.12: Validation Context Enrichment
        valid_svc = ValidationService(self.client)
        validation_text = valid_svc.get_validation_context_for_llm(entity_context_uris)

        # Step 1.13: Categorical Context Enrichment
        cat_svc = CategoricalService(self.client)
        categorical_text = cat_svc.get_categorical_context_for_llm(entity_context_uris)

        # Step 1.14: Lifecycle Context Enrichment
        life_svc = LifecycleService(self.client)
        lifecycle_text = life_svc.get_lifecycle_context_for_llm(entity_context_uris)

        # Step 1.15: Provenance Context Enrichment
        prov_svc = ProvenanceService(self.client)
        provenance_text = prov_svc.get_provenance_context_for_llm(entity_context_uris)

        # Step 1.16: Temporal Enrichment
        # Extract all relationship URIs from the context to check their validity intervals
        rel_uris = []
        for neighborhood in all_context:
            for rel in neighborhood.get('relationships', []):
                rel_uris.append(rel['rel_uri'])
        
        temp_svc = TemporalService(self.client)
        temporal_text = temp_svc.get_temporal_context_for_llm(rel_uris)
        
        # Step 1.17: Confidence Aggregation Enrichment
        conf_svc = ConfidenceService(self.client)
        confidence_text = conf_svc.get_confidence_context_for_llm(entity_context_uris)

        # Step 1.18: Relational (Ownership) Enrichment
        rel_svc = RelationalService(self.client)
        relational_text = rel_svc.get_relational_context_for_llm(entity_context_uris)

        # Step 1.19: Access & Visibility Enrichment
        access_svc = AccessService(self.client)
        access_text = access_svc.get_access_context_for_llm(entity_context_uris)

        # Step 1.20: Priority & Urgency Enrichment
        prio_svc = PriorityService(self.client)
        priority_enrichment_text = prio_svc.get_priority_context_for_llm(entity_context_uris)
            
        graph_context_text = self._format_context_as_text(all_context)
        context_text = f"{graph_context_text}\n\n{spatial_text}\n\n{locale_text}\n\n{intent_text}\n\n{narrative_text}\n\n{dependency_text}\n\n{role_text}\n\n{validation_text}\n\n{categorical_text}\n\n{lifecycle_text}\n\n{provenance_text}\n\n{temporal_text}\n\n{confidence_text}\n\n{relational_text}\n\n{access_text}\n\n{priority_enrichment_text}"
        
        # Step 2 & 3: Re-rank & Reason in a combined high-level prompt 
        # (Optimized for low latency in initial implementation)
        
        system_prompt = f"""
        You are the Sandarbha Reasoning Engine. Your task is to answer questions using the provided Context Graph data.
        {priority_instruction}
        {locale_instruction}
        
        CRITICAL REASONING INSTRUCTIONS:
        - Check 'PRIORITY & URGENCY': Prioritize facts marked as 'CRITICAL' or 'IMMEDIATE'. These represent high-importance constraints or time-sensitive data.
        - Check 'ACCESS & VISIBILITY': Only rely on facts that are 'VISIBLE'. If an entity is 'ARCHIVED', treat it as historical.
        - Check 'OWNERSHIP & RELATIONAL CONTEXT': Prioritize facts owned by official organizations or the system. Respect tenant boundaries.
        - Check 'CONFIDENCE & TRUST SCORES': Prioritize facts with HIGH confidence scores (>80%).
        - Check 'TEMPORAL VALIDITY': Prioritize facts that are CURRENTLY valid.
        - Check 'SOURCE RELIABILITY': Prioritize facts from peer_reviewed, expert, or official sources.
        - Check 'LIFECYCLE STATUS': Be extremely cautious with 'DEPRECATED' or 'ARCHIVED' entities.
        - Identify 'DOMAIN' and 'TAGS': Use these to contextualize the entity's purpose.
        - Identify 'FACT' entities: These are ground truth.
        - Identify 'ASSUMPTION' or 'HYPOTHESIS' entities: These are speculative. If they contradict a FACT, prioritize the FACT.
        - Check 'VALIDATION STATUS': Prioritize facts with 'Human Validated' or 'Cross Validated' status.
        - Check 'CERTAINTY': Only rely on High Certainty facts for critical answers.
        
        Note on Dependencies: {dependency_text if dependency_text else "No specific upstream dependency risks detected."}
        
        Note on Narratives: The 'NARRATIVE BACKGROUND' section contains unstructured context that may provide deeper insight or resolve contradictions.
        
        Follow the CGR³ protocol:
        1. RE-RANK: Identify the most relevant facts from the context. Ignore low-confidence or stale information unless specifically relevant.
        2. REASON: Synthesize an answer. If multiple conflicting facts exist, use their metadata (confidence, source, time) to resolve them.
        3. SUFFICIENCY: State if the information is sufficient or if more context is needed.

        Return your response in JSON format:
        {{
            "answer": "The direct answer",
            "explanation": "Why this answer was chosen based on context",
            "relevant_fact_uris": ["List of reified relationship URIs used"],
            "confidence_score": 0.0-1.0,
            "sufficiency": "Sufficient | Insufficient | Partially Sufficient"
        }}
        """
        
        user_prompt = f"CONTEXT DATA:\n{context_text}\n\nQUESTION: {question}"
        
        try:
            response = self.openai.chat.completions.create(
                model=self.config.chat_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                response_format={ "type": "json_object" }
            )
            
            result = json.loads(response.choices[0].message.content)
            result['raw_context_size'] = len(all_context)
            
            # Step 4: Record Trace (Explainability)
            if record_trace:
                explain = ExplainabilityService(self.client)
                trace_uri = explain.record_trace(
                    question=question,
                    answer=result.get('answer', ''),
                    explanation=result.get('explanation', ''),
                    relevant_facts=result.get('relevant_fact_uris', []),
                    confidence=result.get('confidence_score', 1.0)
                )
                result['trace_uri'] = trace_uri
                result['trace_id'] = trace_uri.split('/')[-1]
                
            return result
            
        except Exception as e:
            logger.error(f"Reasoning failure: {e}")
            return {
                "error": str(e),
                "answer": "I encountered an error while processing the context.",
                "sufficiency": "Unknown"
            }
