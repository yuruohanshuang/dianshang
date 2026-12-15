"""Shared local model preferences, file import preview and retrieval sandbox."""
import hashlib
import tempfile
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from csagent.docparse import MAX_SIZE, ParseError, parse_file
from csagent.faq import EXTRACT_PROMPT, parse_qa
from csagent.kb import Doc, chunk_doc
from . import db
from .config import settings
from .retriever import get_cached_retriever

router = APIRouter(prefix="/api")


class Preferences(BaseModel):
    shop_name: str = Field(min_length=1, max_length=100)
    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    clear_key: bool = False
    embed_backend: Literal["lexical", "ollama"] = "lexical"
    ollama_model: str = Field(default="bge-m3", min_length=1)
    handoff_threshold: float = Field(default=0.45, ge=0, le=1)


@router.get("/settings")
def preferences():
    url, key, model = settings.model_config()
    return dict(shop_name=settings.shop_name, llm_base_url=url, llm_model=model,
                key_set=bool(key), embed_backend=settings.embed_backend,
                ollama_model=settings.ollama_model, handoff_threshold=settings.handoff_threshold)


@router.post("/settings")
def update(p: Preferences):
    values = p.model_dump(exclude={"clear_key"})
    base = values["llm_base_url"] = p.llm_base_url.strip().rstrip("/")
    parsed = urlsplit(base)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if base and (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                 or not (parsed.scheme == "https" or (local and parsed.scheme == "http"))):
        raise HTTPException(400, "请使用 HTTPS 接口地址或本机 HTTP 地址")
    old, key, _ = settings.model_config()
    if p.clear_key:
        values["llm_api_key"] = ""
    elif not p.llm_api_key.strip():
        if key and urlsplit(old).netloc != parsed.netloc:
            raise HTTPException(400, "更换服务商时请重新填写或清除密钥")
        values.pop("llm_api_key")
    settings.save(values)
    return preferences()


def _complete(prompt: str, limit: int) -> str:
    url, key, model = settings.model_config()
    if not (url and key and model):
        raise HTTPException(400, "请先保存完整的模型设置")
    try:
        resp = httpx.post(url.rstrip("/") + "/chat/completions",
                          headers={"Authorization": f"Bearer {key}"},
                          json={"model": model, "messages": [{"role": "user", "content": prompt}],
                                "max_tokens": limit}, timeout=settings.llm_timeout)
        resp.raise_for_status()
        result = resp.json()["choices"][0]["message"]["content"]
        if not isinstance(result, str) or not result.strip():
            raise ValueError()
        return result
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"模型服务返回 HTTP {exc.response.status_code}") from exc
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
        raise HTTPException(502, "请求失败，请检查网络、模型名称和连接地址") from exc


@router.post("/settings/test")
def test_connection():
    _complete("请只回复 OK", 64)
    return {"ok": True}


class Entry(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1, max_length=20000)


class Batch(BaseModel):
    product_id: str = ""
    items: list[Entry] = Field(min_length=1, max_length=500)


@router.post("/documents/preview")
def preview(file: UploadFile | None = File(None), text: str = Form(""),
            title: str = Form(""), use_llm: bool = Form(False)):
    if file is not None:
        filename = Path(file.filename or "")
        suffix = filename.suffix.lower()
        if suffix not in {".docx", ".pdf", ".md", ".txt"}:
            raise HTTPException(400, "请上传 Word、PDF、Markdown 或 TXT 文档")
        raw = file.file.read(MAX_SIZE + 1)
        if len(raw) > MAX_SIZE:
            raise HTTPException(413, "单个文件请勿超过 20 MB")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ("input" + suffix)
            path.write_bytes(raw)
            try:
                text = parse_file(str(path))
            except ParseError as exc:
                raise HTTPException(400, str(exc)) from exc
        title = title.strip() or filename.stem
    title = title.strip() or "导入资料"
    text = text.strip()
    if not text or len(text) > 400000:
        raise HTTPException(400, "请输入正文，超过 40 万字请分批导入")
    if use_llm:
        if len(text) > 8000:
            raise HTTPException(400, "AI 提取一次最多 8000 字，请分批或改用本地解析")
        pairs = parse_qa(_complete(EXTRACT_PROMPT + text, 3000))
        if not pairs:
            raise HTTPException(422, "模型没有返回有效问答，请使用本地解析")
        items = [{"title": p["q"], "content": p["a"]} for p in pairs]
    else:
        items = []
        for chunk in chunk_doc(Doc("preview", title, text)):
            answer = chunk.text[len(chunk.question):].strip()
            for i in range(0, len(answer), 1200):
                items.append({"title": chunk.question or title, "content": answer[i:i+1200]})
    if not items or len(items) > 500:
        raise HTTPException(400, "未解析出正文或超过 500 条，请检查文档并分批导入")
    return {"items": items}


@router.post("/documents/commit")
def commit(body: Batch):
    if body.product_id and not db.get_product(body.product_id):
        raise HTTPException(400, "未找到该商品，请先在商品库中新增")
    scope = "product:" + body.product_id if body.product_id else "global"
    with db.write_transaction() as conn:
        for entry in body.items:
            identity = "\0".join([scope, entry.title, entry.content])
            doc_id = "upload_" + hashlib.sha256(identity.encode()).hexdigest()[:24]
            db.upsert_kb_doc(dict(doc_id=doc_id, scope=scope, category="qa",
                                  source_type="document", **entry.model_dump()), connection=conn)
    return {"count": len(body.items)}


@router.get("/search")
def search(q: str, product_id: str = ""):
    index = get_cached_retriever()
    hits = index.search(q, product_id or None, top_k=4)
    return {"items": hits, "fallback": settings.embed_backend == "ollama" and bool(index.semantic.error)}
