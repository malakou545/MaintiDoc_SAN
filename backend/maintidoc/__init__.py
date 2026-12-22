"""Correctif CA local : Avast Web Shield intercepte le TLS et son certificat
racine n'est pas dans le bundle certifi utilisé par httpx/huggingface_hub.
On exporte les ACs du magasin de confiance système dans un bundle PEM et on
patch certifi.where() avant tout import de client HTTP."""
import base64
import os
import ssl
from pathlib import Path

# Avast définit SSLKEYLOGFILE vers un canal proxy inaccessible → PermissionError
# dans ssl.create_default_context. On le neutralise avant tout contexte TLS.
os.environ.pop("SSLKEYLOGFILE", None)

_CA_BUNDLE = Path(__file__).resolve().parents[1] / "data" / "cacert_system.pem"


def _ensure_ca_bundle() -> Path | None:
    try:
        if _CA_BUNDLE.exists():
            return _CA_BUNDLE
        _CA_BUNDLE.parent.mkdir(parents=True, exist_ok=True)
        ctx = ssl.create_default_context()
        certs = ctx.get_ca_certs(binary_form=True)
        if not certs:
            return None
        with _CA_BUNDLE.open("w") as f:
            for der in certs:
                f.write("-----BEGIN CERTIFICATE-----\n")
                f.write(base64.encodebytes(der).decode())
                f.write("-----END CERTIFICATE-----\n")
        return _CA_BUNDLE
    except Exception:
        return None


_bundle = _ensure_ca_bundle()
if _bundle is not None:
    try:
        import certifi
        certifi.where = lambda: str(_bundle)  # noqa: E731
    except Exception:
        pass

__version__ = "2.0.0"
