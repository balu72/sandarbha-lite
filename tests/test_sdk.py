from src import Sandarbha, SandarbhaConfig


def test_sdk_wires_graph_services_without_connecting():
    sb = Sandarbha(
        config=SandarbhaConfig(
            fuseki_url="http://example.test:3030",
            dataset="test",
            username=None,
            password=None,
        ),
        tenant_id="tenant-123",
    )

    assert sb.client.config.dataset == "test"
    assert sb.client.graph_uri == "http://sandarbha.io/tenants/tenant-123"
    assert sb.entities.client is sb.client
    assert sb.relationships.client is sb.client
    assert sb.communities.client is sb.client
    assert sb.graphs.client is sb.client
    assert sb.query.client is sb.client
    assert sb.reasoning.client is sb.client
    assert sb.explainability.client is sb.client
    assert sb.intent.client is sb.client
    assert sb.provenance.client is sb.client


def test_sdk_accepts_connection_overrides():
    sb = Sandarbha(fuseki_url="http://example.test:3030", dataset="test")

    assert sb.config.fuseki_url == "http://example.test:3030"
    assert sb.config.dataset == "test"
