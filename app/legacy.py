"""只在首次建库时加载旧版 Markdown。后续启动保留用户修改。"""
from csagent.kb import load_docs, chunk_doc
from . import db
from .config import settings


def seed_faq(conn):
    for folder in ("kb", "kb_imported"):
        path = settings.data_dir / folder
        if not path.is_dir():
            continue
        for doc in load_docs(str(path)):
            import_faq(conn, doc, folder)


def import_faq(conn, doc, folder="kb_imported"):
    """将一个文档的问答整体替换，避免缩短文档时遗留旧答案。"""
    sample = folder == "kb" and doc.category in {"promotion", "product"}
    prefix = f"legacy_{folder}_{doc.doc_id.replace('#', '_')}_"
    if folder == "kb_imported":
        conn.execute(
            """DELETE FROM kb_docs WHERE source_type='legacy_faq'
               AND substr(doc_id, 1, length(?))=?
               AND substr(doc_id, length(?)+1) NOT GLOB '*[^0-9]*'""",
            (prefix, prefix, prefix),
        )
    for i, chunk in enumerate(chunk_doc(doc)):
        db.upsert_kb_doc({
            "doc_id": prefix + str(i),
            "scope": "sample" if sample else "global",
            "category": doc.category,
            "title": chunk.question or doc.title,
            "content": chunk.text[len(chunk.question):].strip(),
            "source_type": "legacy_faq",
        }, connection=conn)
