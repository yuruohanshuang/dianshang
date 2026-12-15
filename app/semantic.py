"""可选的本地语义检索。买家文本不进入磁盘缓存。"""
import hashlib
import logging
import time
from threading import Lock

from csagent.ollama_embed import OllamaEmbedder
from .config import settings


class SemanticIndex:
    def __init__(self, chunks):
        self.chunks = chunks
        self.lock = Lock()
        self.retry_at = 0
        self.model = None
        self.error = ""
        self.vectors = None

    def score(self, text, indices):
        settings.refresh()
        if settings.embed_backend != "ollama":
            return {}
        with self.lock:
            model = settings.ollama_model
            if model != self.model:
                self.model, self.retry_at, self.vectors = model, 0, None
                name = hashlib.sha256(model.encode()).hexdigest()[:16]
                self.encoder = OllamaEmbedder(model=model, timeout=8,
                    cache_path=str(settings.data_dir / f"embed_cache_{name}.json"))
            if time.monotonic() < self.retry_at:
                return {}
            try:
                q = self.encoder.embed(text, cache=False)
                if self.vectors is None:
                    self.vectors = self.encoder.embed_batch(
                        [f"{c['title']} {c['content']}" for c in self.chunks])
                if any(len(self.vectors[i]) != len(q) for i in indices):
                    raise ValueError("向量维度与模型不一致")
                self.error = ""
                return {i: max(0., sum(a*b for a, b in zip(q, self.vectors[i])))
                        for i in indices}
            except Exception as exc:
                self.retry_at = time.monotonic() + 60
                self.error = type(exc).__name__
                logging.getLogger(__name__).warning("语义检索不可用，回退到词法检索：%s", self.error)
                return {}
