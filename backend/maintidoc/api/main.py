"""API FastAPI MaintiDoc : ingestion PDF, requête agentique LangGraph, MCP."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import graph
from ..config import get_settings
from ..ingest import index_document, parse_pdf
from ..mcp_runtime import call_tool

app = FastAPI(title="MaintiDoc API", version="2.0.0")
STATIC = Path(__file__).resolve().parents[2] / "static"


class QueryRequest(BaseModel):
    question: str
    visual_query: str | None = None
    document: str | None = None
    user: str = "anonymous"


class ResumeRequest(BaseModel):
    approved: bool
    thread_id: str | None = None
    approval_id: str | None = None


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)):
    """Upload un PDF : parse, OCR, embeddings BGE-M3/CLIP, upsert Qdrant."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Un fichier PDF est requis")
    data = await file.read()
    try:
        result = index_document(data, file.filename)
    except Exception as ex:
        raise HTTPException(500, f"Erreur d'indexation : {type(ex).__name__}: {ex}")
    return result


@app.post("/api/documents/purge")
def purge(document: str = Form(...), revision: str = Form("")):
    """Supprime un document (toutes révisions ou une seule) des collections."""
    from ..ingest import purge_document
    purge_document(document, revision or None)
    return {"purged": document, "revision": revision or "all"}


@app.post("/api/parse")
async def parse_only(file: UploadFile = File(...)):
    """Parse un PDF sans indexer (aperçu inventaire)."""
    data = await file.read()
    texts, tables, images = parse_pdf(data, file.filename or "upload.pdf")
    return {
        "pages_text": len(texts), "tables": len(tables), "images": len(images),
        "sample": [t["id"] for t in texts[:10]],
    }


@app.post("/api/query")
def query(req: QueryRequest):
    """Exécute le graphe LangGraph : retrieval 3 branches → RRF → rerank →
    génération Ollama → approbation/ticket MCP → historique."""
    if not req.question.strip():
        raise HTTPException(400, "question requise")
    try:
        return graph.run(req.question, req.visual_query, req.user, req.document)
    except Exception as ex:
        raise HTTPException(500, f"Erreur agent : {type(ex).__name__}: {ex}")


@app.post("/api/query/resume")
def resume_query(req: ResumeRequest):
    """Reprend un graphe interrompu (approbation humaine). Le ticket n'est
    créé que si approved=true — décision contrôlée côté backend."""
    if not req.thread_id and not req.approval_id:
        raise HTTPException(400, "thread_id ou approval_id requis")
    try:
        return graph.resume(req.approved, req.thread_id, req.approval_id)
    except KeyError as ex:
        raise HTTPException(404, str(ex))
    except Exception as ex:
        raise HTTPException(500, f"Erreur agent : {type(ex).__name__}: {ex}")


@app.get("/api/retrieve")
def retrieve_only(q: str, visual_query: str = "", document: str = "",
                  top_pages: int = 3):
    """Test du retrieval seul (3 branches + RRF + reranker), sans génération."""
    from .. import retrieval
    try:
        r = retrieval.retrieve(q, visual_query or None,
                               document or None, top_pages)
        return {'rrf': r['rrf'], 'pages': r['pages'],
                'branches': {k: v[:3] for k, v in r['branches'].items()}}
    except Exception as ex:
        raise HTTPException(500, f"{type(ex).__name__}: {ex}")


@app.get("/api/stats")
def stats():
    """Inventaire des collections Qdrant."""
    try:
        from ..langchain_layer import qdrant_client
        s = get_settings()
        client = qdrant_client()
        out = {}
        for coll in (s.qdrant_text_collection, s.qdrant_image_collection):
            try:
                out[coll] = client.count(collection_name=coll, exact=True).count
            except Exception:
                out[coll] = 0
        return out
    except Exception as ex:
        return {"error": str(ex)}


@app.get("/api/history")
def history(user: str = "", limit: int = 20):
    return {"history": call_tool("history", "list_history",
                                 {"user": user, "limit": limit})}


@app.get("/api/tickets")
def tickets(user: str = "", limit: int = 20):
    return {"tickets": call_tool("tickets", "list_tickets",
                                 {"user": user, "limit": limit})}


@app.get("/api/tickets/open")
def open_tickets(equipment_id: str = "", user: str = "", limit: int = 20):
    return {"tickets": call_tool("tickets", "get_open_tickets",
                                 {"equipment_id": equipment_id,
                                  "user": user, "limit": limit})}


@app.get("/api/equipment")
def equipment():
    return {"equipment": call_tool("history", "list_equipment", {})}


@app.get("/api/equipment/{equipment_id}/history")
def equipment_history(equipment_id: str):
    return {"history": call_tool("history", "get_equipment_history",
                                 {"equipment_id": equipment_id})}


@app.get("/api/approvals")
def approvals(limit: int = 20):
    return {"approvals": call_tool("approval", "list_approvals", {"limit": limit})}


@app.get("/api/health")
def health():
    return {"status": "ok"}


app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
