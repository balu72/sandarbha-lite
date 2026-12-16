# Sandarbha Light

A lightweight context-graph SDK and local REST API for development and testing.
It includes entity, reified relationship, named graph, SPARQL query, and LLM
reasoning services backed by Apache Jena Fuseki. It does not include
authentication, PostgreSQL, Redis, or Kafka.

## Setup

```bash
cp .env.example .env
# Optionally set OPENAI_API_KEY in .env to enable LLM answers.
docker compose up -d --build

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

The SDK reads Fuseki settings from `.env`. To use a non-default configuration,
pass a `SandarbhaConfig` or provide `fuseki_url` and `dataset` to `Sandarbha`.
The REST API is available at `http://localhost:5000`; Fuseki is at
`http://localhost:3030`.
Compose starts Fuseki using `fuseki/config/sandarbha.ttl` and loads
`fuseki/ontologies/sandarbha.ttl` into the dataset's default graph. The loader
runs on each Compose startup; re-uploading the ontology is safe because RDF
graphs contain sets of triples. Default-graph queries address that graph
directly; tenant-scoped queries address their named graph.

### Podman

On macOS, initialize and start the Podman machine once, and install a Compose
provider for `podman compose` (for example, `podman-compose`):

```bash
podman machine init
podman machine start
test -f .env || cp .env.example .env
./scripts/podman-up.sh
```

The startup script starts Fuseki, waits for it while loading the ontology, then
builds and starts the API. Open the API at `http://localhost:5000` and Fuseki
at `http://localhost:3030`. Use `./scripts/podman-logs.sh` to follow all
service logs, or pass a service name such as `api` or `fuseki`. Stop the
containers with `./scripts/podman-down.sh`; this keeps the persistent Fuseki
volume and its data.

## Example

Run from this directory:

```python
from src import Sandarbha

sb = Sandarbha()
print("Fuseki connected:", sb.is_connected)

entity = sb.entities.create_entity({
    "name": "Acme",
    "entityType": "Organization",
})
print(entity["uri"])
```

Relationship and graph operations are available on `sb.relationships` and
`sb.graphs`; read queries are available on `sb.query`.
The SDK also exposes `sb.dependencies`, `sb.confidence`, `sb.access`,
`sb.intent`, and `sb.provenance`. Graph intelligence helpers are available as
`sb.entity_resolution`, `sb.communities`, `sb.conflicts`, and `sb.retrieval`.

### Entity resolution, conflicts, and multi-hop retrieval

Entity resolution returns same-type entities with similar names as ranked
suggestions; it never merges entities automatically. Conflict detection reports
candidate pairs where the same subject and predicate have different objects.
These are heuristic candidates, not proof of a contradiction (for example,
the claims may be valid at different times).
Name matching applies Unicode compatibility normalization, accent folding, and
token-order-independent similarity; review suggestions before treating them as
identity matches. When both entities have descriptions, the response includes
description-token overlap as secondary evidence; it does not affect matching,
thresholds, or ranking.
Entity resolution checks multiple names and pages candidate rows
deterministically. Its default scan budget is 10,000 rows; pass `scan_limit` to
raise it up to 100,000. Exceeding the budget returns an error instead of
silently returning an incomplete candidate list.

```python
candidates = sb.entity_resolution.find_candidates("acme", threshold=0.85)
communities = sb.communities.detect_communities(
    resolution=1.0,
    max_depth=2,
    seed=0,
)
conflicts = sb.conflicts.detect_conflicts(entity_id="acme")
neighborhood = sb.retrieval.get_neighborhood(
    "http://sandarbha.io/entity/acme",
    depth=2,
)
```

Retrieval traverses relationships in either direction, defaults to one hop,
and accepts a maximum depth of five hops. The service allows a maximum result
limit of 1,000 relationships; the API defaults to 100.

Community detection creates a weighted, undirected projection of reified
relationships and applies Leiden with CPM. Larger communities are recursively
refined at increasing resolution. The result includes parent-child community
IDs and isolated entities; communities are structural groupings, not duplicate
matches, and no entities are merged. Detection is bounded by default to 10,000
entities and 50,000 relationships; exceeding either limit returns an error
rather than a partial result.

### Evaluating entity-resolution scores

Generate a reproducible synthetic organization dataset and labeled pairs:

```bash
python -m scripts.generate_synthetic_dataset \
  --entity-count 50 \
  --seed 42
```

By default, this writes `entities.json`, `relationships.json`, and
`labeled_pairs.csv` under `data/synthetic_entity_resolution/`. The entity JSON
contains four synthetic records per identity: a canonical record, two name
variants, and a hard negative. Duplicate variants share partner/supplier
neighbors; hard negatives have a different competitor/buyer neighborhood. The
relationship JSON contains reified links between entity nodes. The CSV contains
positive and negative evaluation pairs and is kept separate from the graph so
labels are not available to the resolver. Do not load the CSV as graph data.
The default 50 identities produce 200 entities and 175 labeled pairs. The
generator prints an entity ID you can use with
`sb.entity_resolution.find_candidates(...)`.

To insert the generated entities into the configured local Fuseki dataset,
explicitly add `--load`. You can optionally set `--tenant-id synthetic-demo` to
load them into a tenant graph. Existing IDs are skipped, so rerunning with the
same seed does not duplicate entities. For example:

```bash
docker compose up -d --build
python -m scripts.generate_synthetic_dataset \
  --entity-count 50 \
  --seed 42 \
  --load \
  --tenant-id synthetic-demo
```

To load the unique entity nodes referenced by the labeled-pairs CSV and the
generated relationships:

```bash
python -m scripts.load_labeled_pairs_to_fuseki \
  --input data/synthetic_entity_resolution/labeled_pairs.csv \
  --relationships data/synthetic_entity_resolution/relationships.json \
  --tenant-id synthetic-demo
```

This loader creates one node per unique entity ID, then loads the reified
relationship records. It never writes `is_match` labels into Fuseki and skips
entity or relationship IDs already present in the selected dataset or tenant
graph.

Generated entity IDs are deterministic but do not encode the match labels.
The dataset is artificial and intended for development/evaluation only; it is
not representative of real-world entity distributions.

To export entities and reified relationships from the configured Fuseki graph
to JSON:

```bash
python -m scripts.export_sandarbha_data \
  --tenant-id synthetic-demo \
  --output data/synthetic_entity_resolution/fuseki-export.json
```

The export is limited by default to 100,000 triples across entities and
relationships. Use `--max-triples` to raise the limit (up to 1,000,000) and
`--page-size` to control query batches. If the limit is exceeded, the script
fails instead of returning a partial export.

When you have reviewed match/non-match pairs, create a local CSV template:

```bash
python -m scripts.evaluate_entity_resolution \
  --create-template entity-pairs.csv
```

Fill in `left_name`, `right_name`, and `is_match` (`true` or `false`).
Entity IDs and descriptions are optional; descriptions are compared only when
both are present. Then evaluate the labeled pairs:

```bash
python -m scripts.evaluate_entity_resolution --input entity-pairs.csv
```

The report compares precision, recall, and F1 across name/description weights
and thresholds, with per-pair component scores. Results are exploratory and do
not change production ranking. Use representative labeled data and validate
any chosen weights on held-out pairs before applying them.

### Intent and provenance

```python
source_uri = sb.provenance.add_source(
    name="Supplier Registry",
    source_type="official",
    url="https://example.org/registry",
    reliability=0.98,
)

entity = sb.entities.create_entity({
    "name": "Acme Supplies",
    "entityType": "Organization",
    "provenance": {"sourceUri": source_uri},
    "intent": {
        "intent": "supplier risk assessment",
        "goal": "evaluate supply-chain exposure",
        "taskType": "risk_assessment",
    },
})
```

Intent and provenance can also be added to existing graph data using
`sb.intent.set_intent(...)`, `sb.provenance.link_to_source(...)`, and
`sb.provenance.set_extraction_metadata(...)`. Stored entity intent is included
in the reasoning context; linked source reliability is included through
provenance enrichment.

To scope graph operations to a tenant named graph:

```python
sb = Sandarbha(tenant_id="local-dev")
```

## REST endpoints

- `GET /health` and `GET /health/fuseki`
- `GET|POST /api/entities`; `GET|DELETE /api/entities/{id}`
- `GET /api/entities/{id}/resolution-candidates`
  (optional `threshold`, `limit`, and `scan_limit` query parameters)
- `POST /api/communities/detect`
- `GET /api/conflicts` (optionally filtered by `entity_id`)
- `PUT /api/entities/{id}/intent`
- `GET|POST /api/relationships`; `GET|PATCH|DELETE /api/relationships/{id}`
- `GET|POST /api/graphs`; `GET|DELETE /api/graphs/{id}`
- `POST /api/provenance/sources`, `/api/provenance/links`, `/api/provenance/extraction`
- `POST /api/query` (SELECT and ASK only)
- `POST /api/reasoning/ask`
- `GET /api/reasoning/neighborhood/{entity-uri}`
- `GET /api/retrieval/neighborhood/{entity-uri}?depth=2&limit=100`
- `GET /api/reasoning/trace/{trace-id}`

Example reasoning request:

```bash
curl -X POST http://localhost:5000/api/reasoning/ask \
  -H 'Content-Type: application/json' \
  -d '{
    "question": "What is Acme connected to?",
    "entities": ["http://sandarbha.io/entity/acme"],
    "retrieval_depth": 2,
    "record_trace": false
  }'
```

Reasoning needs `OPENAI_API_KEY`; without it, graph CRUD and neighborhood
retrieval remain available, while `/api/reasoning/ask` returns an error.

## Notebooks

The `notebooks/` directory contains five graph and reasoning examples adapted
to import the SDK from `src`. See [notebooks/README.md](notebooks/README.md) for
setup and execution guidance. The Kafka/AML streaming notebook is not included:
that pipeline is outside this lightweight project's scope.

## Tests

```bash
pytest
```

This API intentionally has no authentication and is for local development and
testing only. Do not expose it to untrusted networks or use it with sensitive
data without adding authentication, authorization, and production deployment
controls.
