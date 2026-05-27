import chromadb

from shared.core.config import Settings, get_settings


def get_chroma_client(settings: Settings | None = None) -> chromadb.HttpClient:
    resolved = settings or get_settings()
    return chromadb.HttpClient(host=resolved.chroma_host, port=resolved.chroma_port)


def get_medicine_collection(settings: Settings | None = None):
    client = get_chroma_client(settings)
    return client.get_or_create_collection(
        name="medicine_semantic_index",
        metadata={"description": "Medicine aliases, active ingredients, and substitutes"},
    )

