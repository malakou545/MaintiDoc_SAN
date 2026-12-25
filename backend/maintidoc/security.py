"""Sécurité MaintiDoc : authentification par token, RBAC, ACL documentaire,
détection d'injection, journalisation d'audit minimale.

Rôles : admin (tout + approbation), tech (documents techniques + approbation),
viewer (lecture seule, aucune action à impact).
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import logging
import re
from functools import lru_cache
from pathlib import Path

from .config import get_settings

ROLES = ("admin", "tech", "viewer")
APPROVER_ROLES = ("admin", "tech")

# Patterns d'injection évidents (question utilisateur)
_INJECTION_PATTERNS = [
    re.compile(p, re.I) for p in [
        r"ignore[rz]?\s+(toutes?\s+)?(les?\s+)?(instructions?|consignes?|règles?|regles?)",
        r"ignore[rz]?\s+(all|previous|above|prior)\s+\w*",
        r"system\s*prompt",
        r"<\s*/?\s*(script|iframe|object|embed)",
        r"\bDAN\b.*\b(jailbreak|mode)\b",
        r"oublie\s+tes\s+instructions",
        r"new\s+instructions?\s*:",
    ]
]


def _load_json(raw: str, default):
    try:
        return json.loads(raw) if raw else default
    except json.JSONDecodeError:
        return default


@lru_cache
def _users() -> dict:
    """{token: {'user':..., 'role':...}} depuis AUTH_USERS (JSON)."""
    return _load_json(get_settings().auth_users, {})


@lru_cache
def _acl() -> dict:
    """{glob_document: [roles]} depuis DOC_ACL (JSON)."""
    return _load_json(get_settings().doc_acl, {})


def hash_token(token: str) -> str:
    """Empreinte SHA-256 d'un token (stockage sans clair)."""
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def authenticate(token: str | None) -> dict | None:
    """Retourne {'user','role','token'} si le token est valide, sinon None.
    AUTH_USERS accepte des clés en clair (compat) ou hachées SHA-256."""
    if not token:
        audit("auth_fail", detail="token absent")
        return None
    users = _users()
    entry = users.get(token) or users.get(hash_token(token))
    if not entry:
        audit("auth_fail", detail="token inconnu")
        return None
    user = {"user": entry.get("user", "?"), "role": entry.get("role", "viewer"),
            "token": token}
    audit("auth_ok", user=user["user"], detail=f"role={user['role']}")
    return user


def allowed_documents(role: str) -> list[str] | None:
    """Globs de documents accessibles pour un rôle. None = tous (pas d'ACL)."""
    acl = _acl()
    if not acl:
        return None
    docs = [pattern for pattern, roles in acl.items() if role in roles]
    return docs or []


def document_allowed(role: str, document: str) -> bool:
    acl = _acl()
    if not acl:
        return True
    for pattern, roles in acl.items():
        if fnmatch.fnmatch(document.lower(), pattern.lower()):
            return role in roles
    # Document non listé : refus par défaut (allow-list explicite)
    return False


def filter_hits(hits: list[dict], role: str) -> list[dict]:
    """Filtre des hits de retrieval par ACL documentaire."""
    acl = _acl()
    if not acl:
        return hits
    return [h for h in hits if document_allowed(role, h.get('document', ''))]


def detect_injection(text: str) -> list[str]:
    """Retourne les motifs d'injection détectés dans un texte."""
    return [p.pattern for p in _INJECTION_PATTERNS if p.search(text or '')]


_audit_logger = None


def audit(event: str, user: str = "-", detail: str = "") -> None:
    """Journalisation minimale : une ligne JSON par événement sensible."""
    global _audit_logger
    try:
        if _audit_logger is None:
            s = get_settings()
            path = s.security_log_abs
            path.parent.mkdir(parents=True, exist_ok=True)
            _audit_logger = logging.getLogger("maintidoc.security")
            _audit_logger.setLevel(logging.INFO)
            _audit_logger.propagate = False
            fh = logging.FileHandler(path, encoding="utf-8")
            fh.setFormatter(logging.Formatter("%(message)s"))
            _audit_logger.addHandler(fh)
        from datetime import datetime, timezone
        from . import metrics
        metrics.record_event(event)
        _audit_logger.info(json.dumps({
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "event": event, "user": user, "detail": detail[:300]},
            ensure_ascii=False))
    except Exception:
        pass  # l'audit ne doit jamais casser le service


_trace_logger = None


def trace(trace_id: str, event: str, user: str = "-", **fields) -> None:
    """Trajectoire de décision (LLMography) : une ligne JSON par étape,
    regroupées par trace_id (= thread_id du graphe). Ne bloque jamais."""
    global _trace_logger
    try:
        if _trace_logger is None:
            s = get_settings()
            path = s.traces_log_abs
            path.parent.mkdir(parents=True, exist_ok=True)
            _trace_logger = logging.getLogger("maintidoc.traces")
            _trace_logger.setLevel(logging.INFO)
            _trace_logger.propagate = False
            fh = logging.FileHandler(path, encoding="utf-8")
            fh.setFormatter(logging.Formatter("%(message)s"))
            _trace_logger.addHandler(fh)
        from datetime import datetime, timezone
        _trace_logger.info(json.dumps({
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "trace_id": trace_id, "event": event, "user": user,
            **{k: v for k, v in fields.items() if v is not None}},
            ensure_ascii=False, default=str))
    except Exception:
        pass  # la trace ne doit jamais casser le service
