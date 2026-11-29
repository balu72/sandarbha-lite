"""
Sandarbha Core Configuration
============================

Configuration class for the Sandarbha library.
Independent of web frameworks like Flask.
"""

import os
from dataclasses import dataclass, field
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

@dataclass
class SandarbhaConfig:
    """Configuration for the Sandarbha engine and library."""
    
    # Fuseki Connection
    fuseki_url: str = field(default_factory=lambda: os.getenv('FUSEKI_URL', 'http://localhost:3030'))
    dataset: str = field(default_factory=lambda: os.getenv('FUSEKI_DATASET', 'sandarbha'))
    username: Optional[str] = field(default_factory=lambda: os.getenv('FUSEKI_USER', 'admin'))
    password: Optional[str] = field(default_factory=lambda: os.getenv('FUSEKI_PASSWORD', 'sandarbha_admin'))
    
    # OpenAI Settings
    openai_api_key: Optional[str] = field(default_factory=lambda: os.getenv('OPENAI_API_KEY', ''))
    embedding_model: str = field(default_factory=lambda: os.getenv('OPENAI_EMBEDDING_MODEL', 'text-embedding-ada-002'))
    chat_model: str = field(default_factory=lambda: os.getenv('OPENAI_CHAT_MODEL', 'gpt-4o'))
    
    # Ontology Prefixes
    ontology_prefix: str = "http://sandarbha.io/ontology#"
    entity_prefix: str = "http://sandarbha.io/entity/"
    relationship_prefix: str = "http://sandarbha.io/relationship/"
    graph_prefix: str = "http://sandarbha.io/graph/"
    tenant_prefix: str = "http://sandarbha.io/tenants/"
    
    @property
    def query_endpoint(self) -> str:
        return f"{self.fuseki_url}/{self.dataset}/query"
    
    @property
    def update_endpoint(self) -> str:
        return f"{self.fuseki_url}/{self.dataset}/update"
    
    @property
    def data_endpoint(self) -> str:
        return f"{self.fuseki_url}/{self.dataset}/data"

    @classmethod
    def from_env(cls):
        """Helper to create config from environment variables."""
        return cls()
