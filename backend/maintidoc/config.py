from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # Modèles
    embed_text_model: str = "BAAI/bge-m3"
    embed_image_model: str = "sentence-transformers/clip-ViT-B-32"
    reranker_model: str = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"

    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.8:27b"
    # Durée de maintien du modèle en mémoire Ollama (évite le rechargement à chaque appel)
    ollama_keep_alive: str = "30m"
    # Préchargement des modèles HF (BGE-M3, CLIP, reranker) au démarrage de l'API
    preload_models: bool = True

    # Qdrant en mode local (fichiers, sans serveur)
    qdrant_path: str = "./data/qdrant"
    qdrant_text_collection: str = "maintidoc_text"
    qdrant_image_collection: str = "maintidoc_images"

    # Serveurs MCP (historique, tickets, approbation humaine)
    mcp_data_dir: str = "./data/mcp"
    history_port: int = 8765
    tickets_port: int = 8766
    approval_port: int = 8767

    max_images_vlm: int = 1
    top_pages: int = 3
    chunk_size: int = 900

    # Sécurité : AUTH_USERS = JSON {"<token>": {"user": "...", "role": "admin|tech|viewer"}}
    # DOC_ACL = JSON {"<glob document>": ["admin","tech","viewer"]} (défaut : tout le monde)
    auth_users: str = ""
    doc_acl: str = "{}"
    security_log: str = "./data/logs/security.log"
    traces_log: str = "./data/logs/traces.jsonl"

    @property
    def qdrant_abs_path(self) -> Path:
        p = Path(self.qdrant_path)
        return p if p.is_absolute() else BACKEND_DIR / p

    @property
    def mcp_data_abs(self) -> Path:
        p = Path(self.mcp_data_dir)
        return p if p.is_absolute() else BACKEND_DIR / p

    @property
    def security_log_abs(self) -> Path:
        p = Path(self.security_log)
        return p if p.is_absolute() else BACKEND_DIR / p

    @property
    def traces_log_abs(self) -> Path:
        p = Path(self.traces_log)
        return p if p.is_absolute() else BACKEND_DIR / p


@lru_cache
def get_settings() -> Settings:
    return Settings()
