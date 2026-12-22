"""Index et recherche d'images avec CLIP (sentence-transformers) + Qdrant brut.

Contrairement au texte, les images sont encodées à partir de leurs pixels ;
les requêtes visuelles utilisent l'encodeur texte de CLIP.
"""
from __future__ import annotations

import io
import uuid
from functools import lru_cache

import numpy as np
from PIL import Image
from qdrant_client.http.models import PointStruct

from .config import get_settings
from .langchain_layer import qdrant_client


@lru_cache
def clip_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(get_settings().embed_image_model, device='cpu')


def _image_collection_ready():
    s = get_settings()
    client = qdrant_client()
    names = {c.name for c in client.get_collections().collections}
    if s.qdrant_image_collection not in names:
        from qdrant_client.http.models import Distance, VectorParams
        client.create_collection(
            collection_name=s.qdrant_image_collection,
            vectors_config=VectorParams(size=512, distance=Distance.COSINE),
        )


def index_images(images: list[dict]):
    """Encode les pixels de chaque image et upsert dans la collection image."""
    if not images:
        return
    _image_collection_ready()
    model = clip_model()
    ims = [Image.open(io.BytesIO(im['bytes'])).convert('RGB') for im in images]
    vecs = model.encode(ims, normalize_embeddings=True, show_progress_bar=False)
    s = get_settings()
    points = [
        PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, im['id'] + im['sha256'])),
            vector=v.tolist(),
            payload={
                'evidence_id': im['id'], 'page': im['page'], 'type': 'image',
                'document': im.get('document', ''), 'revision': im.get('revision', ''),
                'sha256': im.get('sha256', ''), 'width': im['width'], 'height': im['height'],
                'caption': im.get('text', ''), 'image_path': im.get('image_path', ''),
            },
        )
        for im, v in zip(images, vecs)
    ]
    qdrant_client().upsert(collection_name=s.qdrant_image_collection, points=points)


def search_images(query: str, top_k: int = 6) -> list[dict]:
    """Recherche visuelle : la requête texte est encodée par le bras texte de CLIP."""
    s = get_settings()
    try:
        client = qdrant_client()
        names = {c.name for c in client.get_collections().collections}
        if s.qdrant_image_collection not in names:
            return []
        qvec = clip_model().encode([query], normalize_embeddings=True)[0]
        hits = client.query_points(
            collection_name=s.qdrant_image_collection,
            query=qvec.tolist(), limit=top_k,
        ).points
        return [{
            'id': h.payload.get('evidence_id'), 'page': int(h.payload.get('page', 0)),
            'rank': r, 'score': float(h.score), 'type': 'image',
            'document': h.payload.get('document', ''),
            'revision': h.payload.get('revision', ''),
            'image_path': h.payload.get('image_path', ''),
        } for r, h in enumerate(hits, 1)]
    except Exception:
        return []
