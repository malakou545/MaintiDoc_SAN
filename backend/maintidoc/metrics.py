"""Métriques runtime MaintiDoc : compteurs en mémoire, endpoint /api/metrics.

Pas de dépendance externe — snapshot JSON à la demande. Compteurs :
requêtes HTTP (total, par statut, latence moyenne/max), erreurs 5xx,
refus (401/403 + événements security.audit : injection_blocked,
access_denied, auth_fail, ticket_denied).
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict

_lock = threading.Lock()
_started = time.time()
_requests = {"total": 0, "errors_5xx": 0, "client_errors_4xx": 0,
             "latency_sum": 0.0, "latency_max": 0.0, "by_path": defaultdict(int)}
_events = defaultdict(int)


def record_request(path: str, status: int, latency_s: float) -> None:
    with _lock:
        _requests["total"] += 1
        _requests["latency_sum"] += latency_s
        _requests["latency_max"] = max(_requests["latency_max"], latency_s)
        _requests["by_path"][path] += 1
        if status >= 500:
            _requests["errors_5xx"] += 1
        elif status >= 400:
            _requests["client_errors_4xx"] += 1


def record_event(event: str) -> None:
    with _lock:
        _events[event] += 1


def snapshot() -> dict:
    with _lock:
        n = _requests["total"]
        return {
            "uptime_s": round(time.time() - _started, 1),
            "requests": {
                "total": n,
                "errors_5xx": _requests["errors_5xx"],
                "client_errors_4xx": _requests["client_errors_4xx"],
                "latency_mean_s": round(_requests["latency_sum"] / n, 3) if n else 0,
                "latency_max_s": round(_requests["latency_max"], 3),
                "by_path": dict(_requests["by_path"]),
            },
            "security_events": dict(_events),
            "refusals": sum(v for k, v in _events.items()
                            if k in ("auth_fail", "access_denied",
                                     "injection_blocked", "ticket_denied")),
        }
