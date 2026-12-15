from __future__ import annotations

import os
import json
from threading import RLock
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    def __init__(self) -> None:
        self.base_dir = BASE_DIR
        self.data_dir = BASE_DIR / "data"
        self.kb_dir = self.data_dir / "catalog"
        self.local_file = Path(os.environ.get("CSAGENT_SETTINGS") or self.data_dir / "settings.local.json")
        self._lock = RLock()
        self._stamp = None
        self.web_dir = BASE_DIR / "web"

        db_env = (os.getenv("DB_PATH") or "").strip()
        self.db_path = Path(db_env) if db_env else self.data_dir / "app.db"

        self.shop_name = (os.getenv("SHOP_NAME") or "小满衣橱").strip()
        self.llm_base_url = (os.getenv("LLM_BASE_URL") or "").strip()
        self.llm_api_key = (os.getenv("LLM_API_KEY") or "").strip()
        self.llm_model = (os.getenv("LLM_MODEL") or "").strip()
        self.llm_timeout = float(os.getenv("LLM_TIMEOUT") or "30")

        self.rag_top_k = int(os.getenv("RAG_TOP_K") or "4")
        self.handoff_threshold = float(os.getenv("HANDOFF_THRESHOLD") or "0.45")
        self.embed_backend = os.getenv("EMBED_BACKEND", "lexical")
        self.ollama_model = os.getenv("OLLAMA_EMBED_MODEL", "bge-m3")
        self._defaults = {name: getattr(self, name) for name in (
            "llm_base_url", "llm_api_key", "llm_model", "embed_backend",
            "ollama_model", "shop_name", "handoff_threshold",
        )}
        self.refresh()

    def refresh(self):
        """Read a complete settings snapshot in either the web or bridge process."""
        with self._lock:
            try:
                stamp = self.local_file.stat().st_mtime_ns
            except FileNotFoundError:
                stamp = 0
            if self._stamp == stamp:
                return
            values = json.loads(self.local_file.read_text(encoding="utf-8-sig")) if stamp else {}
            for name, fallback in self._defaults.items():
                setattr(self, name, values.get(name, fallback))
            self._stamp = stamp

    def save(self, patch: dict):
        with self._lock:
            self.refresh()
            path = self.local_file
            current = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
            current.update({k: v for k, v in patch.items() if k in self._defaults})
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(path)
            self._stamp = None
            self.refresh()

    def model_config(self):
        with self._lock:
            self.refresh()
            return self.llm_base_url, self.llm_api_key, self.llm_model

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key and self.llm_base_url and self.llm_model)


settings = Settings()
