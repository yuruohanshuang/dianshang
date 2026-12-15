"""合并入口的回归测试。仅使用临时数据库、临时配置和模拟模型。"""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient

from app import db
from app.config import settings
from app.kb_loader import initialize_kb
from app.main import app
from app.retriever import get_cached_retriever
from tools import import_kb


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        defaults = {**settings._defaults, "llm_api_key": "", "embed_backend": "lexical"}
        self.enterContext(patch.multiple(
            settings, db_path=self.root / "test.db", local_file=self.root / "prefs.json",
            _defaults=defaults, _stamp=None, **defaults,
        ))
        settings.refresh()

    def test_old_session_schema_is_rejected_unchanged(self):
        with closing(sqlite3.connect(settings.db_path)) as conn:
            conn.execute("CREATE TABLE sessions(session_id TEXT PRIMARY KEY, turn INTEGER)")
            conn.execute("INSERT INTO sessions VALUES ('A',1)")
            conn.commit()
            before = list(conn.iterdump())
            with self.assertRaisesRegex(RuntimeError, "DB_PATH"):
                initialize_kb()
            self.assertEqual(before, list(conn.iterdump()))

    def test_seed_once_and_exclude_samples(self):
        initialize_kb()
        rows = [r for r in db.list_kb_docs() if r["source_type"] == "legacy_faq"]
        samples = {r["doc_id"] for r in rows if r["scope"] == "sample"}
        self.assertTrue(samples)
        self.assertFalse(samples.intersection(r["doc_id"] for r in get_cached_retriever().chunks))
        removed = next(r["doc_id"] for r in rows if r["scope"] == "global")
        db.delete_kb_doc(removed)
        initialize_kb()
        self.assertNotIn(removed, {r["doc_id"] for r in db.list_kb_docs()})

    def test_preferences_do_not_expose_or_transfer_key(self):
        with TestClient(app) as c:
            values = dict(shop_name="本地测试", llm_base_url="https://example.org",
                          llm_model="test", llm_api_key="fake-test-only")
            response = c.post("/api/settings", json=values)
            self.assertTrue(response.json()["key_set"])
            self.assertNotIn("fake-test-only", response.text + c.get("/api/settings").text)
            values.update(llm_base_url="https://example.net", llm_api_key="")
            self.assertEqual(400, c.post("/api/settings", json=values).status_code)
            self.assertEqual("https://example.org", settings.model_config()[0])
            values.update(clear_key=True)
            self.assertFalse(c.post("/api/settings", json=values).json()["key_set"])

    def test_docx_preview_commit_and_scope(self):
        with TestClient(app) as c:
            product = db.list_products()[0]["product_id"]
            document = Document()
            question = "雾蓝立牌如何包装？"
            document.add_paragraph("问：" + question)
            document.add_paragraph("答：采用蜂窝纸夹层包装。")
            buf = BytesIO()
            document.save(buf)
            data = c.post("/api/documents/preview", files={"file": ("test.docx", buf.getvalue())}).json()
            self.assertEqual([dict(title=question, content="采用蜂窝纸夹层包装。")], data["items"])
            def hits(scope):
                result = c.get("/api/search", params={"q": question, "product_id": scope}).json()
                return [r for r in result["items"] if r["title"] == question]
            self.assertFalse(hits(product))
            for _ in range(2):
                self.assertEqual(200, c.post("/api/documents/commit", json={**data, "product_id": product}).status_code)
            self.assertEqual(1, len(hits(product)))
            self.assertFalse(hits(""))

    def test_cli_import_refreshes_existing_index_and_replaces_old_chunks(self):
        initialize_kb()
        initial = get_cached_retriever()
        path = self.root / "立牌使用手册.txt"
        with patch.object(import_kb, "OUT", str(self.root)):
            path.write_text("说明" * 1200 + "保留最后一段旧内容", encoding="utf8")
            with patch("builtins.print"):
                self.assertEqual(3, import_kb.convert(str(path), use_llm=False))
            after = get_cached_retriever()
            self.assertIsNot(initial, after)
            self.assertTrue(any("保留最后一段旧内容" in row["content"] for row in after.chunks))
            path.write_text("立牌清洁请使用干净的软布。", encoding="utf8")
            with patch("builtins.print"):
                self.assertEqual(1, import_kb.convert(str(path), use_llm=False))
            rows = [r for r in get_cached_retriever().chunks if r["title"].startswith(path.stem)]
            self.assertEqual([path.read_text(encoding="utf8")], [r["content"] for r in rows])

    def test_semantic_failure_falls_back_to_lexical(self):
        with TestClient(app) as c:
            url = "/api/search"
            query = {"q": "退货流程"}
            expected = c.get(url, params=query).json()["items"]
            with patch.object(settings, "embed_backend", "ollama"), patch(
                    "app.semantic.OllamaEmbedder.embed", side_effect=TimeoutError):
                actual = c.get(url, params=query).json()
            self.assertTrue(actual["fallback"])
            self.assertEqual(expected, actual["items"])
