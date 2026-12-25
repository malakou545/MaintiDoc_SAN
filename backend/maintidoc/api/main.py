"""API FastAPI MaintiDoc : ingestion PDF, requête agentique LangGraph, MCP."""
from __future__ import annotations

import json
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import graph, metrics, security
from ..config import get_settings
from ..ingest import index_document, parse_pdf
from ..mcp_runtime import call_tool

def _preload_models():
    """Charge les modèles HF une seule fois au démarrage (évite les ~200 s
    de cold start à la première requête). Échec non bloquant."""
    try:
        from .. import images, langchain_layer, retrieval
        langchain_layer.text_embeddings()   # BGE-M3
        images.clip_model()                 # CLIP
        retrieval.reranker()                # cross-encoder multilingue
        print("[maintidoc] modèles HF préchargés")
    except Exception as ex:
        print(f"[maintidoc] préchargement modèles échoué : {ex}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if get_settings().preload_models:
        threading.Thread(target=_preload_models, daemon=True).start()
    yield


app = FastAPI(title="MaintiDoc API", version="2.1.0", lifespan=lifespan)
STATIC = Path(__file__).resolve().parents[2] / "static"


@app.middleware("http")
async def metrics_middleware(request, call_next):
    t = time.time()
    resp = await call_next(request)
    metrics.record_request(request.url.path, resp.status_code,
                           time.time() - t)
    return resp


def get_identity(authorization: str | None = Header(default=None)) -> dict:
    """Authentification Bearer token → {'user','role'}. 401 si invalide."""
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    ident = security.authenticate(token)
    if not ident:
        raise HTTPException(401, "Authentification requise")
    return ident


_IMAGE_MAX_BYTES = 4 * 1024 * 1024


def _validate_image(raw: str) -> str:
    """Valide une image utilisateur (data URL ou base64) -> base64 pur.
    Retourne le base64 sans préfixe data: pour le graphe."""
    import base64
    b64 = raw.split(",", 1)[-1] if raw.startswith("data:") else raw
    try:
        data = base64.b64decode(b64, validate=True)
    except Exception:
        raise HTTPException(400, "image invalide (base64)")
    if len(data) > _IMAGE_MAX_BYTES:
        raise HTTPException(413, "image trop volumineuse (max 4 Mo)")
    # sniffing minimal du type réel (png / jpeg / webp)
    ok = (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff"
          or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"))
    if not ok:
        raise HTTPException(400, "format image non supporté (png/jpeg/webp)")
    return base64.b64encode(data).decode()


class QueryRequest(BaseModel):
    question: str
    visual_query: str | None = None
    document: str | None = None
    user: str = "anonymous"
    image: str | None = None  # data URL ou base64 brut (png/jpeg/webp, <=4 Mo)


class ResumeRequest(BaseModel):
    approved: bool
    thread_id: str | None = None
    approval_id: str | None = None


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...),
                          identity: dict = Depends(get_identity)):
    """Upload un PDF : parse, OCR, embeddings BGE-M3/CLIP, upsert Qdrant.
    Réservé aux rôles admin/tech."""
    if identity["role"] not in ("admin", "tech"):
        security.audit("access_denied", user=identity["user"],
                       detail="upload document")
        raise HTTPException(403, "Rôle insuffisant pour indexer un document")
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Un fichier PDF est requis")
    data = await file.read()
    try:
        result = index_document(data, file.filename)
    except Exception as ex:
        raise HTTPException(500, f"Erreur d'indexation : {type(ex).__name__}: {ex}")
    return result


@app.post("/api/documents/purge")
def purge(document: str = Form(...), revision: str = Form(""),
          identity: dict = Depends(get_identity)):
    """Supprime un document (toutes révisions ou une seule) des collections.
    Réservé aux rôles admin/tech."""
    if identity["role"] not in ("admin", "tech"):
        security.audit("access_denied", user=identity["user"],
                       detail="purge document")
        raise HTTPException(403, "Rôle insuffisant pour purger un document")
    from ..ingest import purge_document
    purge_document(document, revision or None)
    return {"purged": document, "revision": revision or "all"}


@app.post("/api/parse")
async def parse_only(file: UploadFile = File(...),
                     identity: dict = Depends(get_identity)):
    """Parse un PDF sans indexer (aperçu inventaire)."""
    data = await file.read()
    texts, tables, images = parse_pdf(data, file.filename or "upload.pdf")
    return {
        "pages_text": len(texts), "tables": len(tables), "images": len(images),
        "sample": [t["id"] for t in texts[:10]],
    }


@app.post("/api/query")
def query(req: QueryRequest, identity: dict = Depends(get_identity)):
    """Exécute le graphe LangGraph : retrieval 3 branches → RRF → rerank →
    génération Ollama → approbation/ticket MCP → historique.
    L'identité vient du token, jamais du champ `user` du corps."""
    if not req.question.strip():
        raise HTTPException(400, "question requise")
    image_b64 = _validate_image(req.image) if req.image else None
    try:
        return graph.run(req.question, req.visual_query,
                         user=identity["user"], role=identity["role"],
                         document=req.document, image_b64=image_b64)
    except Exception as ex:
        raise HTTPException(500, f"Erreur agent : {type(ex).__name__}: {ex}")


@app.post("/api/query/resume")
def resume_query(req: ResumeRequest, identity: dict = Depends(get_identity)):
    """Reprend un graphe interrompu. Le ticket n'est créé que si approved=true.
    L'approbateur = utilisateur authentifié (admin/tech), jamais le client."""
    if identity["role"] not in security.APPROVER_ROLES:
        security.audit("access_denied", user=identity["user"],
                       detail="resume approval (role viewer)")
        raise HTTPException(403, "Rôle insuffisant pour approuver")
    if not req.thread_id and not req.approval_id:
        raise HTTPException(400, "thread_id ou approval_id requis")
    try:
        return graph.resume(req.approved, req.thread_id, req.approval_id,
                            approver=identity["user"])
    except KeyError as ex:
        raise HTTPException(404, str(ex))
    except Exception as ex:
        raise HTTPException(500, f"Erreur agent : {type(ex).__name__}: {ex}")


@app.get("/api/retrieve")
def retrieve_only(q: str, visual_query: str = "", document: str = "",
                  top_pages: int = 3, identity: dict = Depends(get_identity)):
    """Test du retrieval seul (3 branches + RRF + reranker), sans génération."""
    from .. import retrieval
    try:
        r = retrieval.retrieve(q, visual_query or None,
                               document or None, top_pages,
                               role=identity["role"])
        return {'rrf': r['rrf'], 'pages': r['pages'],
                'branches': {k: v[:3] for k, v in r['branches'].items()}}
    except Exception as ex:
        raise HTTPException(500, f"{type(ex).__name__}: {ex}")


@app.get("/api/stats")
def stats(identity: dict = Depends(get_identity)):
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
def history(user: str = "", limit: int = 20,
            identity: dict = Depends(get_identity)):
    return {"history": call_tool("history", "list_history",
                                 {"user": user, "limit": limit})}


@app.get("/api/tickets")
def tickets(user: str = "", limit: int = 20,
            identity: dict = Depends(get_identity)):
    return {"tickets": call_tool("tickets", "list_tickets",
                                 {"user": user, "limit": limit})}


@app.get("/api/tickets/open")
def open_tickets(equipment_id: str = "", user: str = "", limit: int = 20,
                 identity: dict = Depends(get_identity)):
    return {"tickets": call_tool("tickets", "get_open_tickets",
                                 {"equipment_id": equipment_id,
                                  "user": user, "limit": limit})}


@app.get("/api/equipment")
def equipment(identity: dict = Depends(get_identity)):
    return {"equipment": call_tool("history", "list_equipment", {})}


@app.get("/api/equipment/{equipment_id}/history")
def equipment_history(equipment_id: str,
                      identity: dict = Depends(get_identity)):
    return {"history": call_tool("history", "get_equipment_history",
                                 {"equipment_id": equipment_id})}


@app.get("/api/approvals")
def approvals(limit: int = 20, identity: dict = Depends(get_identity)):
    return {"approvals": call_tool("approval", "list_approvals", {"limit": limit})}


@app.get("/api/me")
def me(identity: dict = Depends(get_identity)):
    """Identité de l'utilisateur authentifié (user + role)."""
    return {'user': identity['user'], 'role': identity['role']}


@app.get("/api/traces")
def traces(trace_id: str = "", limit: int = 200,
           identity: dict = Depends(get_identity)):
    """Trajectoires de décision (audit LLMography) : events.jsonl groupés
    par trace_id. Réservé admin/tech — contient les questions utilisateurs."""
    if identity["role"] not in security.APPROVER_ROLES:
        raise HTTPException(403, "Trajectoires réservées à admin/tech")
    path = get_settings().traces_log_abs
    events = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        lines = []
    for line in reversed(lines[-20000:]):
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if trace_id and ev.get("trace_id") != trace_id:
            continue
        events.append(ev)
        if len(events) >= limit:
            break
    events.reverse()
    return {"events": events}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/metrics")
def get_metrics(identity: dict = Depends(get_identity)):
    """Métriques runtime : latence, erreurs, refus (admin uniquement)."""
    if identity["role"] != "admin":
        raise HTTPException(403, "Métriques réservées à l'admin")
    return metrics.snapshot()


app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
