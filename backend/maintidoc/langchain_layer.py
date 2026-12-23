"""Couche LangChain : embeddings, vector store Qdrant, LLM Ollama."""
from functools import lru_cache

from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_ollama import ChatOllama
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams

from .config import get_settings


@lru_cache
def text_embeddings():
    s = get_settings()
    return HuggingFaceEmbeddings(model_name=s.embed_text_model)


@lru_cache
def image_embeddings():
    # CLIP via sentence-transformers, exposé comme embeddings LangChain
    from langchain_huggingface import HuggingFaceEmbeddings
    s = get_settings()
    return HuggingFaceEmbeddings(model_name=s.embed_image_model)


@lru_cache
def ollama_llm() -> ChatOllama:
    s = get_settings()
    return ChatOllama(model=s.ollama_model, base_url=s.ollama_host,
                      temperature=0, num_ctx=4096, num_predict=600)


@lru_cache
def qdrant_client() -> QdrantClient:
    s = get_settings()
    s.qdrant_abs_path.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(s.qdrant_abs_path))


def _ensure_collection(client: QdrantClient, name: str, size: int):
    existing = {c.name for c in client.get_collections().collections}
    if name not in existing:
        client.create_collection(
            collection_name=name,
            vectors_config=VectorParams(size=size, distance=Distance.COSINE),
        )


def text_vector_store() -> QdrantVectorStore:
    s = get_settings()
    client = qdrant_client()
    _ensure_collection(client, s.qdrant_text_collection, 1024)  # BGE-M3
    return QdrantVectorStore(
        client=client,
        collection_name=s.qdrant_text_collection,
        embedding=text_embeddings(),
    )


def image_vector_store() -> QdrantVectorStore:
    s = get_settings()
    client = qdrant_client()
    _ensure_collection(client, s.qdrant_image_collection, 512)  # CLIP ViT-B/32
    return QdrantVectorStore(
        client=client,
        collection_name=s.qdrant_image_collection,
        embedding=image_embeddings(),
    )


def doc_to_langchain(d: dict) -> Document:
    """Convertit un enregistrement extrait en Document LangChain avec métadonnées."""
    meta = {
        "evidence_id": d["id"],
        "page": d["page"],
        "type": d["type"],
        "document": d.get("document", ""),
        "revision": d.get("revision", ""),
        "sha256": d.get("sha256", ""),
    }
    if d["type"] == "image":
        # CLIP encode texte seul : on indexe une description textuelle de l'image
        meta["image"] = True
    return Document(page_content=d["text"], metadata=meta)
