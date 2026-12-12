from pathlib import Path

from rdflib import Graph, Literal, Namespace


ROOT = Path(__file__).parents[1]


def test_fuseki_assembler_defines_sdk_dataset():
    graph = Graph().parse(ROOT / "fuseki/config/sandarbha.ttl", format="turtle")
    fuseki = Namespace("http://jena.apache.org/fuseki#")
    tdb2 = Namespace("http://jena.apache.org/2016/tdb#")

    assert "sandarbha" in {str(value) for value in graph.objects(None, fuseki.name)}
    dataset = graph.value(None, fuseki.dataset)
    assert graph.value(dataset, tdb2.unionDefaultGraph) != Literal(True)


def test_context_ontology_is_valid_turtle():
    graph = Graph().parse(ROOT / "fuseki/ontologies/sandarbha.ttl", format="turtle")

    assert len(graph) > 0
