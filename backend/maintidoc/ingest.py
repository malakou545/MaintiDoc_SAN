"""Ingestion PDF : extraction texte/tableaux/images, OCR optionnel, indexation Qdrant."""
from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

from .config import get_settings
from .images import index_images
from .langchain_layer import doc_to_langchain, qdrant_client, text_vector_store


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ocr_image(img: Image.Image) -> str:
    """OCR d'une image extraite si tesseract est disponible, sinon chaîne vide."""
    try:
        import shutil
        import pytesseract
        tessdata = Path(__file__).resolve().parent.parent / "data" / "tessdata"
        if (tessdata / "fra.traineddata").exists():
            import os
            os.environ.setdefault("TESSDATA_PREFIX", str(tessdata))
        if not shutil.which("tesseract"):
            default = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
            if not default.exists():
                return ""
            pytesseract.pytesseract.tesseract_cmd = str(default)
        return pytesseract.image_to_string(img, lang="fra+eng").strip()
    except Exception:
        return ""


def _save_image(img_bytes: bytes, digest: str, element_id: str) -> str:
    """Persiste une image extraite sous data/images/<sha>/<id>.png."""
    from .config import BACKEND_DIR
    out_dir = BACKEND_DIR / 'data' / 'images' / digest[:12]
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f'{element_id}.png'
    path.write_bytes(img_bytes)
    return str(path)


def parse_pdf(data: bytes, source: str):
    """Extrait textes, tableaux, images (+ OCR) d'un PDF. Retourne (texts, tables, images)."""
    doc = pymupdf.open(stream=data, filetype='pdf')
    digest = sha256(data)
    revision = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    texts, tables, images = [], [], []
    for page_index, page in enumerate(doc):
        p = page_index + 1
        text = page.get_text('text', sort=True).strip()
        if text:
            texts.append({'id': f'P{p:02d}-TEXT', 'page': p, 'type': 'texte', 'text': text,
                          'document': source, 'revision': revision, 'sha256': digest})
        try:
            for j, table in enumerate(page.find_tables().tables, 1):
                rows = table.extract()
                clean = [[str(v or '').strip() for v in row] for row in rows]
                if clean:
                    tables.append({'id': f'P{p:02d}-TAB{j:02d}', 'page': p, 'type': 'tableau',
                                   'text': '\n'.join(' | '.join(r) for r in clean), 'rows': clean,
                                   'document': source, 'revision': revision, 'sha256': digest})
        except Exception:
            pass
        seen = set()
        for j, info in enumerate(page.get_images(full=True), 1):
            xref = info[0]
            if xref in seen:
                continue
            seen.add(xref)
            try:
                item = doc.extract_image(xref)
                im = Image.open(io.BytesIO(item['image'])).convert('RGB')
                if im.width < 120 or im.height < 85:
                    continue
                buffer = io.BytesIO()
                im.save(buffer, format='PNG')
                img_bytes = buffer.getvalue()
                ocr = ocr_image(im)
                caption = f"Image page {p} ({im.width}x{im.height})"
                if ocr:
                    caption += f" — OCR : {ocr[:400]}"
                img_path = _save_image(img_bytes, digest, f'P{p:02d}-IMG{j:02d}')
                images.append({'id': f'P{p:02d}-IMG{j:02d}', 'page': p, 'type': 'image',
                               'bytes': img_bytes, 'width': im.width, 'height': im.height,
                               'text': caption, 'document': source, 'image_path': img_path,
                               'revision': revision, 'sha256': digest})
            except Exception:
                continue
    doc.close()
    return texts, tables, images


def chunk_text(record: dict, size: int) -> list[dict]:
    """Découpe un enregistrement texte/tableau en chunks avec chevauchement léger."""
    s = get_settings()
    words = re.split(r'(?<=[.!?\n])\s+', record['text'])
    chunks, cur, cur_len = [], [], 0
    for w in words:
        if cur_len + len(w) > s.chunk_size and cur:
            chunks.append(' '.join(cur))
            cur, cur_len = cur[-3:], sum(len(x) for x in cur[-3:])
        cur.append(w)
        cur_len += len(w)
    if cur:
        chunks.append(' '.join(cur))
    out = []
    for i, c in enumerate(chunks):
        out.append({**record, 'id': f"{record['id']}-C{i:02d}", 'text': c})
    return out or [record]


def index_document(pdf_bytes: bytes, filename: str) -> dict:
    """Pipeline complet : parse → chunk → embed → upsert Qdrant (texte + images)."""
    texts, tables, images = parse_pdf(pdf_bytes, filename)
    store = text_vector_store()
    docs = []
    for rec in [*texts, *tables]:
        for ch in chunk_text(rec, get_settings().chunk_size):
            docs.append(doc_to_langchain(ch))
    store.add_documents(docs)

    # Images : encodage CLIP des pixels (collection dédiée)
    index_images(images)

    return {
        'document': filename,
        'sha256': sha256(pdf_bytes),
        'revision': texts[0]['revision'] if texts else images[0]['revision'] if images else '',
        'pages_text': len(texts), 'tables': len(tables), 'images': len(images),
        'chunks': len(docs),
    }


def purge_document(document: str, revision: str | None = None):
    """Supprime les points Qdrant d'un document (toutes révisions ou une seule)."""
    from qdrant_client.http.models import Filter, FieldCondition, MatchValue
    s = get_settings()
    client = qdrant_client()
    # Collection texte : métadonnées imbriquées sous 'metadata' (langchain-qdrant)
    # Collection images : payload à plat (upsert manuel)
    specs = [
        (s.qdrant_text_collection, 'metadata.document', 'metadata.revision'),
        (s.qdrant_image_collection, 'document', 'revision'),
    ]
    for coll, doc_key, rev_key in specs:
        must = [FieldCondition(key=doc_key, match=MatchValue(value=document))]
        if revision:
            must.append(FieldCondition(key=rev_key, match=MatchValue(value=revision)))
        try:
            client.delete(collection_name=coll,
                          points_selector=Filter(must=must))
        except Exception:
            pass
