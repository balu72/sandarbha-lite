"""Small Flask REST API for local Sandarbha Light development."""

import re
from typing import Optional
from urllib.parse import urlsplit

from flask import Flask, jsonify, request

from . import Sandarbha


def _is_http_uri(value: object) -> bool:
    if not isinstance(value, str) or any(
        char.isspace() or char in '<>"{}|\\^`' for char in value
    ):
        return False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def create_app(sdk: Optional[Sandarbha] = None) -> Flask:
    """Create the REST application, optionally using an injected SDK instance."""
    app = Flask(__name__)
    app.config["JSON_SORT_KEYS"] = False

    def get_sdk() -> Sandarbha:
        if sdk is not None:
            return sdk
        if "sandarbha_sdk" not in app.extensions:
            app.extensions["sandarbha_sdk"] = Sandarbha()
        return app.extensions["sandarbha_sdk"]

    def fail(error: Exception):
        app.logger.exception("REST request failed")
        return jsonify({"error": str(error)}), 500

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "service": "sandarbha-light"})

    @app.get("/health/fuseki")
    def fuseki_health():
        connected = get_sdk().is_connected
        return jsonify({
            "status": "healthy" if connected else "unhealthy",
            "fuseki": connected,
        }), 200 if connected else 503

    @app.get("/api/entities")
    def list_entities():
        limit = request.args.get("limit", default=100, type=int)
        if limit is None or limit < 1 or limit > 1000:
            return jsonify({"error": "limit must be between 1 and 1000"}), 400
        try:
            entities = get_sdk().entities.list_entities(
                entity_type=request.args.get("type"),
                limit=limit,
            )
            return jsonify({"entities": entities, "count": len(entities)})
        except Exception as error:
            return fail(error)

    @app.post("/api/entities")
    def create_entity():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        if not isinstance(data.get("name"), str) or not data["name"].strip():
            return jsonify({"error": "Entity name is required"}), 400
        provenance = data.get("provenance")
        if provenance is not None and not isinstance(provenance, dict):
            return jsonify({"error": "provenance must be a JSON object"}), 400
        if provenance and provenance.get("sourceUri") and not _is_http_uri(provenance["sourceUri"]):
            return jsonify({"error": "provenance.sourceUri must be an HTTP(S) URI"}), 400
        if data.get("intent") is not None and not isinstance(data["intent"], dict):
            return jsonify({"error": "intent must be a JSON object"}), 400
        try:
            return jsonify(get_sdk().entities.create_entity(data)), 201
        except Exception as error:
            return fail(error)

    @app.get("/api/entities/<entity_id>")
    def get_entity(entity_id: str):
        try:
            entity = get_sdk().entities.get_entity(entity_id)
            if not entity or len(entity) == 1:
                return jsonify({"error": "Entity not found"}), 404
            return jsonify(entity)
        except Exception as error:
            return fail(error)

    @app.get("/api/entities/<entity_id>/resolution-candidates")
    def find_entity_resolution_candidates(entity_id: str):
        raw_threshold = request.args.get("threshold", "0.85")
        raw_limit = request.args.get("limit", "20")
        raw_scan_limit = request.args.get("scan_limit", "10000")
        try:
            threshold = float(raw_threshold)
            limit = int(raw_limit)
            scan_limit = int(raw_scan_limit)
        except ValueError:
            return jsonify({
                "error": "threshold, limit, and scan_limit must be numeric"
            }), 400
        if not 0 <= threshold <= 1:
            return jsonify({"error": "threshold must be between 0 and 1"}), 400
        if not 1 <= limit <= 100:
            return jsonify({"error": "limit must be between 1 and 100"}), 400
        if not 1 <= scan_limit <= 100000:
            return jsonify({
                "error": "scan_limit must be between 1 and 100000"
            }), 400
        try:
            candidates = get_sdk().entity_resolution.find_candidates(
                entity_id,
                threshold=threshold,
                limit=limit,
                scan_limit=scan_limit,
            )
            return jsonify({
                "candidate_only": True,
                "candidates": candidates,
                "count": len(candidates),
            })
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        except Exception as error:
            return fail(error)

    @app.post("/api/communities/detect")
    def detect_communities():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        parameter_names = {
            "resolution",
            "refinement_factor",
            "max_depth",
            "min_community_size",
            "seed",
            "max_entities",
            "max_relationships",
        }
        parameters = {
            name: data[name] for name in parameter_names if name in data
        }
        try:
            result = get_sdk().communities.detect_communities(**parameters)
            return jsonify(result)
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        except Exception as error:
            return fail(error)

    @app.get("/api/conflicts")
    def detect_conflicts():
        raw_limit = request.args.get("limit", "100")
        try:
            limit = int(raw_limit)
        except ValueError:
            return jsonify({"error": "limit must be an integer"}), 400
        if not 1 <= limit <= 1000:
            return jsonify({"error": "limit must be between 1 and 1000"}), 400
        entity_id = request.args.get("entity_id")
        try:
            conflicts = get_sdk().conflicts.detect_conflicts(
                entity_id=entity_id, limit=limit
            )
            return jsonify({
                "candidate_only": True,
                "conflicts": conflicts,
                "count": len(conflicts),
            })
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        except Exception as error:
            return fail(error)

    @app.delete("/api/entities/<entity_id>")
    def delete_entity(entity_id: str):
        try:
            if not get_sdk().entities.delete_entity(entity_id):
                return jsonify({"error": "Entity could not be deleted"}), 404
            return jsonify({"message": "Entity deleted"})
        except Exception as error:
            return fail(error)

    @app.put("/api/entities/<entity_id>/intent")
    def set_entity_intent(entity_id: str):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        intent = data.get("intent")
        if not isinstance(intent, str) or not intent.strip():
            return jsonify({"error": "Intent is required"}), 400
        if data.get("goal") is not None and not isinstance(data["goal"], str):
            return jsonify({"error": "Goal must be a string"}), 400
        task_type = data.get("task_type", "general")
        if not isinstance(task_type, str) or not task_type:
            return jsonify({"error": "task_type must be a non-empty string"}), 400
        try:
            if not get_sdk().intent.set_intent(
                entity_id=entity_id,
                intent=intent,
                goal=data.get("goal"),
                task_type=task_type,
            ):
                return jsonify({"error": "Entity not found"}), 404
            return jsonify({"message": "Intent saved", "entity_id": entity_id})
        except Exception as error:
            return fail(error)

    @app.post("/api/provenance/sources")
    def create_provenance_source():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        name = data.get("name")
        source_type = data.get("source_type")
        reliability = data.get("reliability", 0.8)
        if not isinstance(name, str) or not name.strip():
            return jsonify({"error": "Source name is required"}), 400
        if not isinstance(source_type, str) or not source_type.strip():
            return jsonify({"error": "source_type is required"}), 400
        if (
            isinstance(reliability, bool)
            or not isinstance(reliability, (int, float))
            or not 0 <= reliability <= 1
        ):
            return jsonify({"error": "reliability must be between 0 and 1"}), 400
        if data.get("url") is not None and not _is_http_uri(data["url"]):
            return jsonify({"error": "url must be an HTTP(S) URI"}), 400
        try:
            source_uri = get_sdk().provenance.add_source(
                name=name,
                source_type=source_type,
                url=data.get("url"),
                reliability=reliability,
            )
            if not source_uri:
                return jsonify({"error": "Source could not be created"}), 500
            return jsonify({"uri": source_uri}), 201
        except Exception as error:
            return fail(error)

    @app.post("/api/provenance/links")
    def link_provenance_source():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        target_uri = data.get("target_uri")
        source_uri = data.get("source_uri")
        if not _is_http_uri(target_uri):
            return jsonify({"error": "target_uri must be an HTTP(S) URI"}), 400
        if not _is_http_uri(source_uri):
            return jsonify({"error": "source_uri must be an HTTP(S) URI"}), 400
        try:
            if not get_sdk().provenance.link_to_source(target_uri, source_uri):
                return jsonify({"error": "Source could not be linked"}), 400
            return jsonify({"message": "Provenance source linked"})
        except Exception as error:
            return fail(error)

    @app.post("/api/provenance/extraction")
    def set_extraction_metadata():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        relationship_uri = data.get("relationship_uri")
        method = data.get("method")
        agent_uri = data.get("agent_uri")
        if not _is_http_uri(relationship_uri):
            return jsonify({"error": "relationship_uri must be an HTTP(S) URI"}), 400
        if not isinstance(method, str) or not method.strip():
            return jsonify({"error": "method is required"}), 400
        if agent_uri is not None and not _is_http_uri(agent_uri):
            return jsonify({"error": "agent_uri must be an HTTP(S) URI"}), 400
        try:
            if not get_sdk().provenance.set_extraction_metadata(
                relationship_uri=relationship_uri,
                method=method,
                agent_uri=agent_uri,
            ):
                return jsonify({"error": "Extraction metadata could not be saved"}), 400
            return jsonify({"message": "Extraction metadata saved"})
        except Exception as error:
            return fail(error)

    @app.get("/api/relationships")
    def list_relationships():
        limit = request.args.get("limit", default=100, type=int)
        if limit is None or limit < 1 or limit > 1000:
            return jsonify({"error": "limit must be between 1 and 1000"}), 400
        try:
            relationships = get_sdk().relationships.list_relationships(
                entity_id=request.args.get("entity"),
                limit=limit,
            )
            return jsonify({
                "relationships": relationships,
                "count": len(relationships),
            })
        except Exception as error:
            return fail(error)

    @app.post("/api/relationships")
    def create_relationship():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        missing = [
            field for field in ("subject", "predicate", "object")
            if not data.get(field)
        ]
        if missing:
            return jsonify({"error": f"Required fields: {', '.join(missing)}"}), 400
        provenance = data.get("provenance")
        if provenance is not None and not isinstance(provenance, dict):
            return jsonify({"error": "provenance must be a JSON object"}), 400
        if provenance and provenance.get("sourceUri") and not _is_http_uri(provenance["sourceUri"]):
            return jsonify({"error": "provenance.sourceUri must be an HTTP(S) URI"}), 400
        try:
            return jsonify(get_sdk().relationships.create_relationship(data)), 201
        except Exception as error:
            return fail(error)

    @app.get("/api/relationships/<rel_id>")
    def get_relationship(rel_id: str):
        try:
            relationship = get_sdk().relationships.get_relationship(rel_id)
            if not relationship or len(relationship) == 1:
                return jsonify({"error": "Relationship not found"}), 404
            return jsonify(relationship)
        except Exception as error:
            return fail(error)

    @app.patch("/api/relationships/<rel_id>")
    def update_relationship(rel_id: str):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        try:
            if not get_sdk().relationships.update_relationship(rel_id, data):
                return jsonify({"error": "No changes applied or relationship not found"}), 400
            return jsonify({"message": "Relationship updated", "id": rel_id})
        except Exception as error:
            return fail(error)

    @app.delete("/api/relationships/<rel_id>")
    def delete_relationship(rel_id: str):
        try:
            if not get_sdk().relationships.delete_relationship(rel_id):
                return jsonify({"error": "Relationship not found"}), 404
            return jsonify({"message": "Relationship deleted"})
        except Exception as error:
            return fail(error)

    @app.get("/api/graphs")
    def list_graphs():
        limit = request.args.get("limit", default=100, type=int)
        if limit is None or limit < 1 or limit > 1000:
            return jsonify({"error": "limit must be between 1 and 1000"}), 400
        try:
            graphs = get_sdk().graphs.list_graphs(limit=limit)
            return jsonify({"graphs": graphs, "count": len(graphs)})
        except Exception as error:
            return fail(error)

    @app.post("/api/graphs")
    def create_graph():
        data = request.get_json(silent=True)
        if data is not None and not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        try:
            return jsonify(get_sdk().graphs.create_graph(data or {})), 201
        except Exception as error:
            return fail(error)

    @app.get("/api/graphs/<graph_id>")
    def get_graph(graph_id: str):
        try:
            graph = get_sdk().graphs.get_graph(graph_id)
            if not graph or len(graph) == 1:
                return jsonify({"error": "Graph not found"}), 404
            return jsonify(graph)
        except Exception as error:
            return fail(error)

    @app.delete("/api/graphs/<graph_id>")
    def delete_graph(graph_id: str):
        try:
            get_sdk().graphs.delete_graph(graph_id)
            return jsonify({"message": "Graph deleted"})
        except Exception as error:
            return fail(error)

    @app.post("/api/query")
    def execute_query():
        data = request.get_json(silent=True)
        query = data.get("query") if isinstance(data, dict) else None
        if not isinstance(query, str) or not query.strip():
            return jsonify({"error": "SPARQL query is required"}), 400
        normalized = re.sub(
            r"(?im)^\s*(PREFIX\s+[\w-]*:\s*<[^>]+>|BASE\s+<[^>]+>)\s*",
            "",
            query,
        ).lstrip()
        if not re.match(r"^(SELECT|ASK)\b", normalized, flags=re.IGNORECASE):
            return jsonify({"error": "Only SELECT and ASK queries are allowed"}), 400
        if re.search(r"\bSERVICE\b", normalized, flags=re.IGNORECASE):
            return jsonify({"error": "SPARQL SERVICE clauses are not allowed"}), 400
        try:
            return jsonify(get_sdk().query.execute_raw(query))
        except Exception as error:
            return fail(error)

    @app.post("/api/reasoning/ask")
    def ask_question():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object body required"}), 400
        question = data.get("question")
        entities = data.get("entities")
        if not isinstance(question, str) or not question.strip():
            return jsonify({"error": "Question is required"}), 400
        if (
            not isinstance(entities, list)
            or not entities
            or any(not isinstance(uri, str) or not uri for uri in entities)
        ):
            return jsonify({"error": "At least one entity URI is required"}), 400

        reference_point = data.get("reference_point")
        if reference_point is not None:
            if (
                not isinstance(reference_point, list)
                or len(reference_point) != 2
                or any(not isinstance(value, (int, float)) for value in reference_point)
            ):
                return jsonify({"error": "reference_point must be [latitude, longitude]"}), 400
            reference_point = tuple(reference_point)

        retrieval_depth = data.get("retrieval_depth", 1)
        if (
            isinstance(retrieval_depth, bool)
            or not isinstance(retrieval_depth, int)
            or not 1 <= retrieval_depth <= 5
        ):
            return jsonify({"error": "retrieval_depth must be an integer between 1 and 5"}), 400

        try:
            result = get_sdk().reasoning.ask(
                question=question,
                entity_context_uris=entities,
                user_clearance=data.get("user_clearance", "internal"),
                reference_point=reference_point,
                record_trace=data.get("record_trace", True),
                intent=data.get("intent", "general"),
                locale=data.get("locale", "en-US"),
                follow_dependencies=data.get("follow_dependencies", True),
                retrieval_depth=retrieval_depth,
            )
            return jsonify(result), 400 if "error" in result else 200
        except Exception as error:
            return fail(error)

    @app.get("/api/reasoning/neighborhood/<path:entity_uri>")
    def get_neighborhood(entity_uri: str):
        raw_depth = request.args.get("depth", "1")
        raw_limit = request.args.get("limit", "100")
        try:
            depth = int(raw_depth)
            limit = int(raw_limit)
        except ValueError:
            return jsonify({"error": "depth and limit must be integers"}), 400
        if not _is_http_uri(entity_uri):
            return jsonify({"error": "entity_uri must be an HTTP(S) URI"}), 400
        if not 1 <= depth <= 5:
            return jsonify({"error": "depth must be between 1 and 5"}), 400
        if not 1 <= limit <= 1000:
            return jsonify({"error": "limit must be between 1 and 1000"}), 400
        try:
            return jsonify(get_sdk().reasoning.get_contextual_neighborhood(
                entity_uri, depth=depth, limit=limit
            ))
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        except Exception as error:
            return fail(error)

    @app.get("/api/retrieval/neighborhood/<path:entity_uri>")
    def retrieve_neighborhood(entity_uri: str):
        raw_depth = request.args.get("depth", "1")
        raw_limit = request.args.get("limit", "100")
        try:
            depth = int(raw_depth)
            limit = int(raw_limit)
        except ValueError:
            return jsonify({"error": "depth and limit must be integers"}), 400
        if not _is_http_uri(entity_uri):
            return jsonify({"error": "entity_uri must be an HTTP(S) URI"}), 400
        if not 1 <= depth <= 5:
            return jsonify({"error": "depth must be between 1 and 5"}), 400
        if not 1 <= limit <= 1000:
            return jsonify({"error": "limit must be between 1 and 1000"}), 400
        try:
            return jsonify(
                get_sdk().retrieval.get_neighborhood(
                    entity_uri, depth=depth, limit=limit
                )
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        except Exception as error:
            return fail(error)

    @app.get("/api/reasoning/trace/<trace_id>")
    def get_reasoning_trace(trace_id: str):
        try:
            trace = get_sdk().explainability.get_trace(trace_id)
            if not trace:
                return jsonify({"error": "Trace not found"}), 404
            return jsonify(trace)
        except Exception as error:
            return fail(error)

    return app
